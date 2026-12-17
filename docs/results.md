# Local validation record

## Before expanding the prototype

The workspace contained a source tree and matching project archive with no
Git metadata. The five original unittest methods passed in 11.657 s.
The four-policy report took 12.026 s wall time, with 2/11, 4/11, 1/1 and
0/11 failures for late, early, payload and intent. The payload control failed
before injection. Original Python files passed Ruff lint and strict mypy.
Repository-wide Ruff formatting flagged a blank line in the README snippet.

## Reproduction

From the source root with the environment in CONTRIBUTING.md, run
`python benchmark.py`. The benchmark runs the local recovery.py example
serially in three batches. Each includes five interpreter launches importing
the worker, depth-one and depth-three sweeps, three exact replays of the
first failing three-fault trial and one reduction of that trial. The replay
loop aborts on divergence. perf_counter measures wall time. No warmup
exclusion or cache reset. Each schedule has its own directory. The search
rate includes controls, process starts, state initialization, checks and
cleanup. This measures in-process API calls without CLI serialization.

[Raw timings](benchmark.json) were collected on Linux x86-64, Python 3.12.14,
SQLite 3.53.1, Intel Xeon Platinum 8573C, a two-CPU cgroup quota. This shared
environment was also running validation work, so scheduling noise is material.
These numbers are a local baseline. Three batches cannot support a general
throughput claim or a comparison against the old payment workload.

| Measurement | Median | Min–max |
| --- | ---: | ---: |
| Process start, import and exit, mean per batch | 104 ms | 80–142 ms |
| Depth 1, 3 trials | 1.20 s | 1.10–1.72 s |
| Depth 1 trials/s | 2.50 | 1.74–2.73 |
| Depth 3, 11 trials | 9.46 s | 7.36–9.54 s |
| Depth 3 trials/s | 1.16 | 1.15–1.49 |
| Replay, mean per batch | 1.09 s | 0.79–1.58 s |
| Minimize | 4.90 s | 3.95–5.16 s |

Nine of nine replays reproduced the violation. Each minimization took eight
schedule executions and reduced three kills to two. Two executions targeted
an unreachable site. Dropping credit left no recovery checkpoint. Dropping
reconciliation let recovery finish. The independently verified reduced
schedule reproduced the original failed amount and count. This is a
single-deletion guarantee on these observations.

## Interpreting the results

The fixed example passed ten schedules through depth three. Its extra
provider uniqueness constraint is defense in depth. The original two-kill
regression exercises retention of the receipt. Passing this regression
does not establish atomicity across the two stores. The no-crash lost-reply
example intentionally fails, demonstrating why fault models must stay
distinct. See [the precise scope](architecture.md).

## Verification of the release candidate

* Ruff lint and formatting passed. Strict mypy passed for the package,
  examples, benchmark, demo and tests. The compatibility launcher shares the
  package name and was excluded from that invocation.
* Coverage run on Linux Python 3.12.14 passed 19 tests and four payment
  subtests in 129.13 s. Statement coverage was 94% (543 of 577 statements).
  [Per-module report](coverage.txt). Worker SIGKILL bypasses coverage flush.
  The parent checks the signal and the persisted effect. Remaining gaps
  include defensive validation, legacy CLI paths, event overflow and a
  failure during independent final verification.
* Built an sdist and wheel, installed the wheel with --no-index in an empty
  virtual environment, ran from outside the source tree and verified the
  import location. The original and minimized failures both replayed with
  exit 1. The fixed example passed depth three. The README custom job
  reproduced a duplicate send. Its separate pytest example against the
  revised recovery scenario passed in the installed environment.
* Repeated the four-policy demo after implementation. The original
  2/11, 4/11, 1/1 and 0/11 outcomes were unchanged.
* Hosted Actions and the full Python matrix have not run. Report structure
  and escaping were checked programmatically. Browser rendering and screen
  reader behavior still need human review. All services are simulated.
