# Retrieval benchmark

Run from the project root.

```sh
python3 -B benchmark.py
python3 -B benchmark.py --delay-ms 100
```

Add `--json` for case-level latency, decisions, labels, and search counts.
The fixture has 24 simulated requests, with six each for stable requests,
vague partials, late details, and corrections. Each case runs in both modes
against the same FTS5 index and ranking function. The order of the two modes
alternates by case. One stable case has a 60 ms partial-to-final interval to
exercise the in-flight path when the injected delay is 100 ms.

The measured interval starts when the replay coroutine receives the final
event and ends when its chosen result is accepted. It uses the asyncio
event loop's monotonic clock. For a final search it includes query normalization,
decision and task scheduling, any injected delay, worker scheduling, opening a
read-only SQLite connection, and retrieval. For reuse it includes the final
decision and acceptance. Index setup, time before the final event, and any
superseded work finishing after acceptance are outside the interval. Searches
per turn count all starts, including superseded work. The p95 is the nearest
rank, the 23rd sorted value out of 24.

## Local SQLite

Measured on macOS arm64 with Python 3.9.6 and SQLite 3.51.0.

| Mode | Median | p95 | Top-1 accuracy | Searches per turn |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 1.825 ms | 2.365 ms | 24/24 (100%) | 1.00 |
| Speculative | 1.629 ms | 2.226 ms | 24/24 (100%) | 1.50 |

The overall median difference was 0.196 ms in this run. That is too small to
claim a meaningful local speedup from this experiment. Across the six paired
cases that reused a result, the median was 1.337 ms for baseline and 0.098 ms
for speculative.

## Injected delay

Each search awaited 100 ms in the event loop before dispatch to the worker.
This models a fixed retrieval wait using the same local SQLite backend.

| Mode | Median | p95 | Top-1 accuracy | Searches per turn |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 103.082 ms | 103.658 ms | 24/24 (100%) | 1.00 |
| Speculative | 102.705 ms | 103.490 ms | 24/24 (100%) | 1.54 |

Across the five paired cases that reused a result, the median was 102.992 ms for
baseline and 0.182 ms for speculative. The other stable case reached its final
event while the early search was running and started a final search. With reuse
on five of 24 cases, the overall median and p95 stayed near the baseline and
the speculative mode used more searches. These figures come from one run per
setting on a small, curated fixture.
