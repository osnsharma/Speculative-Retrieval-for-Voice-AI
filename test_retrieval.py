import asyncio
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from baseline import DEFAULT_FIXTURE, create_index, load_events, replay
from benchmark import FIXTURES, case_events, load_cases
from experiment import open_index, run_replay


class ReplayTests(unittest.TestCase):
    def test_baseline_replays_in_timestamp_order_and_searches_only_on_final(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "shuffled.json"
            fixture = json.loads(DEFAULT_FIXTURE.read_text())
            fixture["events"].reverse()
            path.write_text(json.dumps(fixture))
            events = load_events(path)
        self.assertEqual([event["at_ms"] for event in events], [0, 260, 500, 880])
        output = io.StringIO()
        with closing(sqlite3.connect(":memory:")) as connection, redirect_stdout(output):
            create_index(connection)
            replay(events, connection)
        lines = output.getvalue().splitlines()
        for offset, article in [(0, "wifi-password"), (5, "firmware-recovery")]:
            for line, marker in zip(lines[offset:offset + 5],
                                    ["partial received", "final received", "search started",
                                     "search ended", f"selected | {article}"]):
                self.assertIn(marker, line)
        self.assertEqual(len(lines), 10)


class SpeculativeTests(unittest.IsolatedAsyncioTestCase):
    async def run_case(self, case_id, expected_decision, searches, delay=0):
        case = next(case for case in load_cases(FIXTURES / "demo_cases.json")
                    if case["id"] == case_id)
        with open_index() as database:
            result = await run_replay(list(reversed(case_events(case))), database,
                                      speculative=True, delay_ms=delay)
        turn = result["turns"][case_id]
        self.assertEqual(turn["decision"], expected_decision)
        self.assertEqual(turn["article"], case["expected_article"])
        self.assertEqual(result["searches"], searches)
        self.assertEqual(sum(row["kind"] == "selected" for row in result["trace"]), 1)
        return result["trace"]

    async def test_reuses_unchanged_query(self):
        await self.run_case("reuse", "reuse: query unchanged", 1)

    async def test_late_detail_invalidates_early_match(self):
        trace = await self.run_case("late-detail", "fallback: query changed", 2)
        early = next(row for row in trace if row.get("source") == "early"
                     and row["kind"] == "search ended")
        self.assertEqual(early["article"], "red-light")

    async def test_matching_search_in_flight_falls_back(self):
        await self.run_case("in-flight", "fallback: early search in flight", 2, delay=150)

    async def test_superseded_search_finishing_last_cannot_replace_selection(self):
        case = load_cases(FIXTURES / "demo_cases.json")[1]
        case["final_ms"] = 10
        early_running = asyncio.Event()
        release_early = asyncio.Event()

        async def controlled_search(function, database, query):
            if "firmware" not in query:
                early_running.set()
                await release_early.wait()
            else:
                await early_running.wait()
                asyncio.get_running_loop().call_later(0.05, release_early.set)
            return function(database, query)

        with open_index() as database, patch("experiment.asyncio.to_thread", controlled_search):
            result = await run_replay(case_events(case), database, speculative=True)
        self.assertEqual(result["turns"][case["id"]]["article"], "firmware-recovery")
        self.assertEqual(result["trace"][-1]["source"], "early")
        self.assertEqual(result["trace"][-1]["article"], "red-light")
        self.assertEqual(sum(row["kind"] == "selected" for row in result["trace"]), 1)


if __name__ == "__main__":
    unittest.main()
