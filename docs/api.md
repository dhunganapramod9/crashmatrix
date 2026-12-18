# Scenario and command reference

## Python

A trusted Python file is executed as module `scenario` in each child.
Import checkpoint, record and Invariant from crashmatrix.

| Callable | Contract |
| --- | --- |
| `setup(state, seed)` | Optional. Initialize an empty pathlib.Path once per trial before instrumentation. Use only the supplied seed and pinned inputs. |
| `run(state)` | Process one workload. It must return normally if no fault fires. Old `run(state, mark)` receives checkpoint as its second argument. |
| `recover(state)` | Optional replacement for run on every restart. Accepts the same arguments. |
| `checkpoint(name)` | Synchronous crash site. A nonempty string identifies a point. The occurrence starts at 1 per name per attempt. |
| `record(kind, name, detail="")` | Record strings during run or recovery, e.g. a state read or confirmed commit. The checkpoint kind is reserved. Instrumentation outside the worker is inert. |
| `check(state)` | Required, fresh interpreter. Return a list of Invariant(name, expected, observed) with string fields. Equality passes. Legacy lists of error strings still work. |
| `explore(path, Config(...), on_failure=None)` | Return a Summary. Use .data() for JSON-ready results. A callback receives each failing Trial. The CLI supplies the artifact writer. |
| `assert_fixed(artifact, script)` | Re-execute a saved schedule on a revision. Reject failures, missing structured checks or changed expectations. Use Path arguments. |

The worker seeds Python random on each start. Use stable identifiers and order
for events and checks. Use a unique name per check and operation. Read
external effects from a disposable ledger. An empty list passes, so prefer
positive structured assertions over checks that only report failures.

## CLI

`crashmatrix test [scenario.py]` uses the current directory. Options follow.

| Flag | Default | Meaning |
| --- | --- | --- |
| --strategy | exhaustive | breadth-first enumeration, single (depth 1) or random frontier sampling without replacement |
| --depth | 1 | Maximum number of injected kills. Zero runs just the control. |
| --restarts | 8 | Safety ceiling. Require depth <= restarts <= 100. |
| --budget | 100 | Total schedules including control and unreachable attempts. |
| --seed | 0 | Nonnegative exploration and scenario seed. |
| --occurrence | 0 | All occurrences, or a positive per-name occurrence filter on every worker. |
| --timeout | 10 | Seconds per process including startup, up to 86400. |
| --variant | empty | Non-secret scenario input in CRASHMATRIX_VARIANT, embedded in artifacts. |
| --out | .crashmatrix | Directory for failure.json, failure-002.json and subsequent failures. |

`crashmatrix replay [artifact]` and `crashmatrix minimize [artifact]` look
for the scenario basename in the current directory. Supply `--scenario PATH`
when it is elsewhere. Both verify SHA-256 before execution. Minimize accepts
`--budget` (default 100, minimum 2) and `-o minimized.json`.
`crashmatrix report [artifact] -o report.html` only reads the trace.
The default artifact for each is `.crashmatrix/failure.json`.

All four commands support `--json` on stdout. Test returns trial histories,
skipped schedules, pending frontier size, signatures, output paths, bounds,
and observed coverage tuples (zero-based worker, checkpoint, occurrence).
The frontier size excludes unknown descendants. A failed control stops
exploration and sets control_failed. A partial run can contain violations.
Check both exit and signatures in CI. Use pytest's `--junitxml=results.xml`
for regression checks. The v0.1 positional command `crashmatrix job.py
--json fresh.json` retains its file output and single-fault behavior.

| Exit | Meaning |
| --- | --- |
| 0 | Passed within bounds, or successful report/minimization |
| 1 | Invariant violated, including a successfully reproduced failure |
| 2 | Invalid input, configuration, missing file or output collision |
| 3 | Infrastructure or worker failure, including timeout |
| 4 | Exploration incomplete or minimization budget limited. Overrides 1. |
| 5 | Replay, prefix or repeated observation divergence |

### Contract diagnosis

`crashmatrix diagnose STUDY [--reads N] [--budget N] [--json]` reads a
[contract study](contracts.md), a separate input from a failure artifact.
Exit 0 means the baseline has a policy. Exit 1 means it has none within the
read bound, even if a measured change succeeds. Invalid data exits 2 and an
exhausted search exits 4 without recommendations.

## Artifact schema 1

Read [a complete instance](../evidence/minimized.json). The scenario version is
its source SHA-256. The framework version must match exactly. Config records
the search bounds, seed and variant. Setup always starts from an empty
directory. Trial contains an ordered fault per killed worker, one more history
entry than faults, then all checks. Elapsed milliseconds include process
startup and supervisor wait time. Signature is SHA-256 of Python's default
JSON encoding of sorted failed (name, expected, observed) triples. Reduction
records the input sequence, execution and cache counts, unreachable executions
and single-deletion status. These fields are evidence, not authenticated
provenance. Keep trusted scenario source and dependency locks with artifacts.
