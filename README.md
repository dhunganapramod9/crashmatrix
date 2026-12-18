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

## Can any recovery rule work?

Two clients restart with the same unknown outcome. One payment never reached
the ledger. The other committed before the provider discarded its idempotency
key. With two stale reads the clients see identical replies, but they need
opposite actions.

The [recovery experiment](docs/ambiguity.md) searches for a decision tree
that works in every supplied history or returns a smallest conflicting set.
A separate checker evaluates all 81,610 candidate trees through three reads.
The study includes a held-out case that breaks the learned rule.

```sh
python examples/verify_ambiguity.py evidence/ambiguity.json
python -m examples.ambiguity fresh.json
```

## Which provider guarantee would make recovery possible?

```sh
python -m crashmatrix diagnose evidence/contracts.json
python -m crashmatrix diagnose evidence/contracts.json --reads 1
```

Both commands exit 1 because the original provider fails. After a lost reply,
an aborted request and a committed credit with an expired receipt can look
identical. Accepting risks zero credits. Retrying risks two.

Across 168 [matched trials](docs/contracts.md), keeping the idempotency key
through the retry window makes immediate retry safe. Guaranteed visibility by
the second status read also works with two reads. Only retention works with
one. These conclusions cover the supplied histories and candidate changes.
Use `--json` for the evidence behind each decision.

### What if the original is still running?

A retry can leave exactly one credit when recovery exits and two when the
original finally commits. The [in-flight study](docs/inflight.md) tests the
previous policy against that schedule and compares both audit times.
Try `python -m crashmatrix diagnose evidence/inflight.json` to see why a
check on the retry alone can fail.

## When a lost HTTP reply meets a crash

[The HTTP example](examples/http_refund.py) sends a real POST to an ephemeral
loopback server. The provider commits 500 cents in SQLite and closes the socket
without sending headers. The client records an unknown result. Without a crash,
it checks twice and sees a stale 404 followed by 200. Kill it at `pending` and
the recovery path immediately repeats the POST after the first 404.

Run these commands from the project root after installation.

```sh
cd examples
crashmatrix test http_refund.py --variant clean --depth 2
crashmatrix test http_refund.py --variant lost --depth 2 --out lost-http  # exit 1
crashmatrix minimize lost-http/failure-002.json -o lost-http/minimized.json
crashmatrix replay lost-http/minimized.json  # exit 1
crashmatrix report lost-http/minimized.json -o lost-http/report.html
crashmatrix test http_refund.py --variant keyed --depth 2
cd ..
```

| Variant | Through depth two | Provider behavior |
| --- | --- | --- |
| clean | 3 passed | Returns a normal reply |
| lost | 2 failures in 7 trials | Credits R17 twice after a restart at pending |
| keyed | 7 passed | A unique request key suppresses the second credit |

The minimizer removes the earlier dispatch crash. Response loss and the stale
first lookup are fixed scenario inputs. Only process deaths are explored and
reduced. The synchronous server shares the worker process and reopens the
same ledger on restart. This fixture models a stale read explicitly and uses
no external service. It requires permission to bind a local TCP port.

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
