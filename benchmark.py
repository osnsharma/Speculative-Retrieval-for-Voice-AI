"""Measure paired final-only and speculative replay on labeled simulated cases."""

import argparse
import asyncio
import json
import math
import statistics
from pathlib import Path

from experiment import open_index, run_replay

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_cases(path):
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def case_events(case):
    return [
        dict(turn=case["id"], at_ms=0, kind="partial", text=case["partial"]),
        dict(turn=case["id"], at_ms=case["final_ms"], kind="final", text=case["final"]),
    ]


async def evaluate(cases, database, delay_ms):
    runs = {"Baseline": [], "Speculative": []}
    for index, case in enumerate(cases):
        modes = list(runs) if index % 2 == 0 else list(reversed(runs))
        for mode in modes:
            replay = await run_replay(case_events(case), database,
                                      speculative=mode == "Speculative", delay_ms=delay_ms)
            turn = replay["turns"][case["id"]]
            runs[mode].append(dict(turn, case=case["id"], searches=replay["searches"],
                                   expected=case["expected_article"],
                                   correct=turn["article"] == case["expected_article"]))
    return runs


def summarize(rows):
    latencies = sorted(row["latency_ms"] for row in rows)
    return dict(median_ms=statistics.median(latencies),
                p95_ms=latencies[math.ceil(0.95 * len(latencies)) - 1],
                correct=sum(row["correct"] for row in rows), total=len(rows),
                searches_per_turn=statistics.mean(row["searches"] for row in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delay-ms", type=int, default=0)
    parser.add_argument("--json", action="store_true", help="Include per-case results and decisions")
    args = parser.parse_args()
    if args.delay_ms < 0:
        parser.error("--delay-ms must be nonnegative")
    cases = load_cases(FIXTURES / "benchmark_cases.json")
    with open_index() as database:
        runs = asyncio.run(evaluate(cases, database, args.delay_ms))
    summaries = {mode: summarize(rows) for mode, rows in runs.items()}
    if args.json:
        print(json.dumps(dict(delay_ms=args.delay_ms, summary=summaries, cases=runs), indent=2))
        return

    print(f"Simulated transcripts | {len(cases)} cases | injected delay: {args.delay_ms} ms/search")
    for mode, result in summaries.items():
        print(f"{mode:12} median {result['median_ms']:8.3f} ms  "
              f"p95 {result['p95_ms']:8.3f} ms  "
              f"accuracy {result['correct']}/{result['total']}  "
              f"searches/turn {result['searches_per_turn']:.2f}")
    for mode, rows in runs.items():
        for row in rows:
            if not row["correct"]:
                print(f"{mode} | {row['case']} | expected {row['expected']} | got {row['article']}")
    reused = {row["case"] for row in runs["Speculative"]
              if row["decision"] == "reuse: query unchanged"}
    if reused:
        paired = [statistics.median(row["latency_ms"] for row in rows if row["case"] in reused)
                  for rows in runs.values()]
        print(f"Reuse subset ({len(reused)} paired cases) median: "
              f"{paired[0]:.3f} ms baseline, {paired[1]:.3f} ms speculative")


if __name__ == "__main__":
    main()
