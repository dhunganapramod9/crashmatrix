# When recovery returns before the original commits

Does the choice of audit time change which infrastructure contract appears
sufficient? This [experiment](../examples/inflight.py) measures the same
execution twice. The first audit sees the ledger when the recovery process
exits. The second waits for the original operation to finish. Only the
second audit checks the intended invariant of exactly one settled credit.

## Reproduce

From a Linux checkout, inspect the [settled evidence](../evidence/inflight.json)
offline or collect a paired study in two new files.

```sh
python -m crashmatrix diagnose evidence/inflight.json
python -m examples.inflight settled.json --at-return early.json
python -m crashmatrix diagnose early.json
python -m crashmatrix diagnose settled.json
python -m crashmatrix diagnose settled.json --reads 0 --json
```

The diagnoses exit 1 because the baseline fails. The collector should exit
0. Both outputs use the [contract study format](contracts.md). The two
snapshots share every query, reply, action and schedule. Collecting them
takes 240 trials, with three short-lived Python processes per trial.

## A counterexample to the earlier policy

Feed the policy learned for `bounded-status` in the earlier study to the
new fixture. Status is immediately accurate for committed effects here.

| Step | Aborted request | Original still running |
| --- | --- | --- |
| Client sees a disconnect and dies | No credit | No credit |
| Two status queries | missing, missing | missing, missing |
| Recovery retries with R17 | Retry credits once | Retry credits once |
| Recovery exits | 1 | 1 |
| Provider finishes outstanding work | 1 | **2** |

The two status responses were accurate. Neither promised that the original
could no longer commit. Even replacing two with any finite number of plain
reads leaves the same counterexample if the provider can postpone the
original until after the last read. On an all-missing transcript, accepting
loses the aborted operation and retrying risks a duplicate. This argument
assumes the client must terminate with one of those two actions and the
original can be delayed arbitrarily. The measured search itself stops at
two reads.

## Why the order of the writes matters

Both writers always use the same key. Each can independently check for an
existing R17 credit inside its SQLite write transaction. If the key exists,
the checked writer skips its insert. All receipts last for the experiment.
The three candidate interventions can be combined freely.

| Intervention | What it prevents | Remaining risk |
| --- | --- | --- |
| `retry-check` | Retry inserts after original | Original inserts after retry |
| `original-check` | Original inserts after retry | Retry inserts after original |
| Both checks | Whichever writes second skips its effect | Requires atomicity and retention on both paths |
| `join` | Status waits for a definitive outcome before reading | May wait indefinitely if settlement stalls |

Of the 240 paired observations, 18 passed at return but failed at settlement
when a second credit appeared. Another 52 failed at return but passed after
the original supplied the missing credit. These counts include deliberately
bad fixed plans and give no estimate of production frequency.

An audit at return can recommend `retry-check` alone. Once outstanding work
settles, the zero-read policy needs **both** checks. With one or two reads,
`join` is another minimal solution. Read once, accept on found, retry on
missing. A join requires the provider to know about all outstanding attempts
and exclude future arrival of an unregistered original. A strongly consistent
read of the current ledger alone cannot supply this guarantee.

## Reproducible ordering

The existing HTTP client sends a POST to a loopback server. The provider
either aborts or starts a separate thread for the original and drops the
response. A checkpoint kills the client with SIGKILL. A new process recovers.
Only the server knows the release schedule. There are no timing sleeps.

* `aborted` creates no pending write.
* `before-read-1` and `before-read-2` release the original immediately
  before the corresponding status snapshot.
* `before-retry` releases it before the retry transaction.
* `after-recovery` releases it only after the first audit.

If the requested boundary never occurs, the verifier releases the original
after the first audit. A joining status overrides any later release.
The ordering enumerates both serialization orders around retry and every
position relative to up to two status reads. It does not explore arbitrary
thread interleavings. The final audit joins the writer and propagates errors.

Eight configurations × five schedules × three read counts × two actions
give 240 measurements. [Tests](../tests/test_inflight.py) derive each settled
result independently from the order of writes, execute the earlier policy
against the new schedule and run the new policies on fresh provider state.

## Research scope

Ambiguous RPC outcomes are classical
([Birrell and Nelson](https://www.cs.cmu.edu/~dga/15-712/F07/papers/birrell842.pdf)).
[RIFL](https://web.stanford.edu/~ouster/cgi-bin/papers/rifl.pdf) already
addresses retry identity and durable completion records. The testable
question here is whether changing **only the audit boundary** changes
the minimal sufficient contract inferred from matched crash experiments.

This fixture assumes one registered original, a reliable retry, atomic
writes, no receipt expiry and eventual settlement. It counts effects,
without checking truthful completion at return. The provider survives in
the supervisor process. There is no measured latency bound, provider crash,
real network partition or claim of scientific priority. An independent
provider implementation and tests of delayed admission would help establish
how far the result transfers.
