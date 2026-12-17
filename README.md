# CrashMatrix

**A refund passes every single-crash test. Crash recovery itself and the customer gets paid twice.**

CrashMatrix kills a Python worker at named checkpoints, restarts it on the same
files, and checks what actually committed. It explores recovery paths, saves a
failing schedule and removes unnecessary crashes. Linux, Python 3.10+, SQLite
for the examples. No runtime dependencies outside the standard library.

## Reproduce the bug

From a fresh source checkout, use a local virtual environment. Only run trusted
scenarios with disposable state. Workers have your permissions and network access.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
crashmatrix test recovery.py
crashmatrix test recovery.py --depth 3     # expected exit 1
crashmatrix minimize .crashmatrix/failure-002.json
crashmatrix replay minimized.json         # expected exit 1
crashmatrix report minimized.json
crashmatrix test examples/fixed.py --depth 3
```

Open `report.html` locally and expand a worker to inspect its state.
Outputs are created exclusively. Choose a new `--out` directory for subsequent
explorations and `-o` for new reports or minimized artifacts.

| Measured on [recovery.py](recovery.py) | Result including control |
| --- | --- |
| Depth 1 | 3 passed |
| Depth 2 | 1 failure in 6 schedules |
| Depth 3 | 4 failures in 11 schedules, one signature |
| [Fixed workflow](examples/fixed.py), depth 3 | 10 passed |

The [original](evidence/failure-002.json) kills workers at dispatch, credit
and reconciliation. The [reduced trace](evidence/minimized.json) needs only
the last two. After credit, the worker dies with a pending receipt. Recovery
deletes that receipt, then dies before saving completion. Worker three sees
no pending receipt and pays R17 again. SQLite records **1,000 cents instead
of 500**. The fix keeps the receipt through completion and enforces a unique
request key in the provider transaction. The changed recovery path removes
one reachable schedule. Unmarked instructions remain untested.

## Test your own workflow

Save this intentionally unsafe job as `scenario.py`. Run `crashmatrix test
--out my-run`. A second send after restart violates the check.

```python
from crashmatrix import Invariant, checkpoint


def run(state):
    if (state / "done").exists():
        return
    with (state / "ledger").open("a") as ledger:
        ledger.write("sent\n")
    checkpoint("sent")
    (state / "done").touch()


def check(state):
    sends = (state / "ledger").read_text().splitlines()
    return [Invariant("SendCount", "1", str(len(sends)))]
```

Turn a saved schedule into a pytest regression test. Exact replay checks
the source hash. The adapter deliberately runs revised code and requires the
old fault sites and structured invariant expectations to remain available.

```python
from pathlib import Path

from crashmatrix import assert_fixed


def test_recovery() -> None:
    assert_fixed(Path("evidence/minimized.json"), Path("examples/fixed.py"))
```

## More experiments

```sh
crashmatrix test refunds.py --variant late --out late
crashmatrix test refunds.py --variant early --out early
crashmatrix test refunds.py --variant payload --out payload
crashmatrix test refunds.py --variant intent --out intent
crashmatrix test examples/lost_reply.py --depth 0 --out lost
crashmatrix replay lost/failure.json --scenario examples/lost_reply.py
python demo.py > payments.html
python benchmark.py
```

The first three policies and lost reply intentionally fail. Two identical
$5 requests represent separate intents. Late completion duplicates a payment
in 2 of 10 crash schedules. Early completion loses one in 4 of 10.
Deduplication by payload loses B even in the control. A stable request key
passes the control and ten crashes. The lost-reply example commits a ticket,
raises a simulated timeout and retries in one live worker. It creates two
tickets without a process crash. All effects are local.

## Where it fits

[Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html)
generates action sequences. [Toxiproxy](https://github.com/Shopify/toxiproxy)
perturbs TCP connections. [Temporal](https://docs.temporal.io/develop/python/testing-suite)
replays workflow histories. CrashMatrix targets a narrower question.
Which sequence of process deaths breaks my durable business invariant?
It controls fault placement, with no deterministic scheduler or external
system replay. See the [research notes](docs/research.md).

[API and CLI](docs/api.md) · [Architecture and limits](docs/architecture.md) ·
[Measured results](docs/results.md) · [Contributing](CONTRIBUTING.md) ·
[Security](SECURITY.md) · [Apache 2.0](LICENSE)
