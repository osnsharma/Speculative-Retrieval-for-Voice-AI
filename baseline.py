"""Replay simulated transcripts against a fictional router support knowledge base."""

import argparse
import json
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path


ARTICLES = [
    ("red-light", "Blinking red status light",
     "For a blinking red light, check the power adapter and internet cable. "
     "Restart the router once and wait for the status light to settle."),
    ("firmware-recovery", "Firmware update recovery",
     "If the router shows a blinking red light after a firmware update, "
     "leave it powered on for five minutes, then follow the recovery screen."),
    ("wifi-password", "Change the Wi-Fi password",
     "Open the router settings, select Wi-Fi, and enter a new password. "
     "Reconnect your devices with the new password."),
    ("slow-wifi", "Slow Wi-Fi speeds",
     "Move the router into the open and test speeds near it before changing channels."),
]
DEFAULT_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "simulated_transcripts.json"


def create_index(connection):
    connection.execute("CREATE VIRTUAL TABLE articles USING fts5(id UNINDEXED, title, body)")
    connection.executemany("INSERT INTO articles VALUES (?, ?, ?)", ARTICLES)
    connection.commit()


def load_events(path):
    events = json.loads(path.read_text(encoding="utf-8"))["events"]
    return sorted(events, key=lambda event: event["at_ms"])


def normalize_query(transcript):
    # Construct the MATCH expression from words so punctuation in speech is literal.
    words = dict.fromkeys(re.findall(r"[^\W_]+", transcript.lower()))
    return " OR ".join(f'"{word}"' for word in words)


def search_query(connection, query):
    if not query:
        return None
    return connection.execute(
        """
        SELECT id, title FROM articles
        WHERE articles MATCH ?
        ORDER BY bm25(articles, 0.0, 3.0, 1.0), id
        LIMIT 1
        """,
        (query,),
    ).fetchone()


def search(connection, transcript):
    return search_query(connection, normalize_query(transcript))


def replay(events, connection):
    origin = time.perf_counter()

    def trace(turn, message):
        elapsed_ms = (time.perf_counter() - origin) * 1000
        print(f"{elapsed_ms:8.2f} ms  {turn:<16}  {message}", flush=True)

    for event in events:
        # Wait until the scheduled offset from replay start, avoiding drift
        # from processing and printing earlier events.
        remaining = origin + event["at_ms"] / 1000 - time.perf_counter()
        if remaining > 0:
            time.sleep(remaining)

        turn = event["turn"]
        kind = event["kind"]
        transcript = event["text"]
        trace(turn, f"{kind} received (scheduled +{event['at_ms']} ms) | {transcript}")
        if kind == "final":
            trace(turn, "search started")
            article = search(connection, transcript)
            trace(turn, "search ended")
            selection = f"{article[0]} | {article[1]}" if article else "no match"
            trace(turn, f"selected | {selection}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE,
                        help="Path to a simulated transcript JSON fixture")
    args = parser.parse_args()
    events = load_events(args.fixture)

    with closing(sqlite3.connect(":memory:")) as connection:
        create_index(connection)
        print("Baseline replay | simulated transcripts | fictional support articles", flush=True)
        replay(events, connection)


if __name__ == "__main__":
    main()
