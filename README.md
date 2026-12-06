# Speculative Retrieval for Voice AI

Can a voice support bot reduce the wait after a caller finishes speaking by
starting retrieval during the call? Milestone 1 establishes a baseline that
searches on final transcripts.

## Run the baseline

Use Python 3.9 or later with SQLite FTS5 enabled. The CLI uses the standard
library and builds an in-memory index of four fictional support articles.

```sh
python3 baseline.py
```

The simulated fixture contains a straightforward Wi-Fi password request and a
caller who corrects their initial diagnosis and mentions a firmware update.
Each event contains the transcript available at that point. A final transcript
is the complete request used for search.

Trace timestamps are elapsed wall-clock milliseconds from replay start, read
using a monotonic clock. Scheduled offsets are relative to that same start.
The search markers surround query construction and SQLite retrieval, plus the
cost of writing the search-start trace. Index setup happens before replay.

To replay another fixture, run `python3 baseline.py --fixture path/to/events.json`.
Each entry in the JSON `events` array needs `at_ms`, `turn`, `kind` (either
`partial` or `final`), and `text`. Events with equal timestamps retain file order.

## Compare the retrieval strategies

```sh
python3 experiment.py --delay-ms 150
python3 -m unittest -v
python3 benchmark.py
python3 benchmark.py --delay-ms 100
```

The asynchronous runner shares the baseline's query normalization and FTS5
ranking. Both experiment modes open read-only SQLite connections in worker
threads. A speculative search can start once per turn when a partial mentions a
recognized support topic. At the final event, the runner reuses the result only
if the search has completed and its normalized query exactly matches the final
query. If the query changed or the job is still running, a new search owns the
selection. See [measured results](BENCHMARK.md) for the latency and search-count
tradeoff.

## Open the local browser demo

```sh
python3 demo_server.py
```

Open [the local demo](http://127.0.0.1:8000). With the default 150 ms injected
delay, compare **Router keeps blinking red** with **Blinking red after an update**.
Both start with the same partial transcript. The first reuses its result and
the second runs a fresh final search. **Early search still running** demonstrates the
in-flight fallback. Both timelines use the same scale. Animation is slowed for
readability and labels retain the measured timestamps.

The password and blinking-red cases include synthetic caller recordings with independent audio
controls. Transcript events come from JSON. The demo does not perform live
speech recognition or generate a spoken reply. The timings end at retrieval
selection.
