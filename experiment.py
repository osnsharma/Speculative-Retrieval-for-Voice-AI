"""Compare final-only and speculative retrieval over simulated transcript streams."""

import argparse
import asyncio
import json
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from baseline import DEFAULT_FIXTURE, create_index, load_events, normalize_query, search_query


@contextmanager
def open_index():
    with tempfile.TemporaryDirectory(prefix="voice-retrieval-") as directory:
        path = Path(directory) / "support.sqlite"
        with closing(sqlite3.connect(path)) as connection:
            create_index(connection)
        yield path.as_uri() + "?mode=ro"


def read_only_search(database, query):
    with closing(sqlite3.connect(database, uri=True)) as connection:
        return search_query(connection, query)


def is_specific(query):
    """Require one recognizable support topic in the current query."""
    terms = set(query.replace('"', '').split(" OR "))
    return any(topic <= terms for topic in (
        {"firmware"}, {"password"}, {"red", "blinking"}, {"slow", "wi", "fi"},
    ))


async def run_replay(events, database, *, speculative=False, delay_ms=0):
    loop = asyncio.get_running_loop()
    origin = loop.time()
    traces = []
    turns = {}
    early_jobs = {}
    final_jobs = {}
    search_jobs = []

    def record(turn, kind, detail, **fields):
        row = dict(at_ms=(loop.time() - origin) * 1000, turn=turn,
                   kind=kind, detail=detail, **fields)
        traces.append(row)
        return row["at_ms"]

    async def retrieve(turn, source, query):
        record(turn, "search started", source, source=source, query=query)
        if delay_ms:
            await asyncio.sleep(delay_ms / 1000)
        article = await asyncio.to_thread(read_only_search, database, query)
        record(turn, "search ended", source, source=source,
               article=article[0] if article else None)
        return article

    def start_search(turn, source, query):
        job = asyncio.create_task(retrieve(turn, source, query))
        search_jobs.append(job)
        return job

    async def accept(turn, arrived, decision, job):
        article = await job
        selected = record(turn, "selected", " | ".join(article) if article else "no match")
        turns[turn] = dict(article=article[0] if article else None,
                           latency_ms=selected - arrived, decision=decision)

    try:
        for event in sorted(events, key=lambda event: event["at_ms"]):
            remaining = origin + event["at_ms"] / 1000 - loop.time()
            if remaining > 0:
                await asyncio.sleep(remaining)

            turn, kind, transcript = event["turn"], event["kind"], event["text"]
            if turn in final_jobs:
                raise ValueError(f"Event received after the final transcript for {turn}")
            arrived = record(turn, f"{kind} received", transcript,
                             scheduled_ms=event["at_ms"])
            query = normalize_query(transcript)

            if kind == "partial":
                if speculative and turn not in early_jobs and is_specific(query):
                    early_jobs[turn] = query, start_search(turn, "early", query)
                continue
            if kind != "final":
                raise ValueError(f"Unknown transcript event kind: {kind}")

            early = early_jobs.get(turn)
            if early is None:
                decision = "final only" if speculative else "baseline"
            elif early[0] != query:
                decision = "fallback: query changed"
            elif not early[1].done():
                decision = "fallback: early search in flight"
            else:
                decision = "reuse: query unchanged"
            if speculative:
                record(turn, "decision", decision, query=query)
            job = early[1] if decision.startswith("reuse") else start_search(turn, "final", query)
            final_jobs[turn] = asyncio.create_task(accept(turn, arrived, decision, job))
    finally:
        # Drain superseded work before the caller can remove the temporary database.
        completed = await asyncio.gather(*search_jobs, *final_jobs.values(),
                                         return_exceptions=True)

    for result in completed:
        if isinstance(result, BaseException):
            raise result

    return dict(trace=traces, turns=turns,
                searches=sum(row["kind"] == "search started" for row in traces))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--delay-ms", type=int, default=0)
    args = parser.parse_args()
    if args.delay_ms < 0:
        parser.error("--delay-ms must be nonnegative")
    with open_index() as database:
        results = asyncio.run(run_replay(load_events(args.fixture), database,
                                         speculative=True, delay_ms=args.delay_ms))
    print("Speculative replay | simulated transcripts | fictional support articles")
    for row in results["trace"]:
        print(f'{row["at_ms"]:8.2f} ms  {row["turn"]:<16}  {row["kind"]} | {row["detail"]}')
    print(json.dumps(results["turns"], indent=2))


if __name__ == "__main__":
    main()
