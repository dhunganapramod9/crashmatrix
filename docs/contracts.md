# Diagnosing a recovery conflict

A worker loses the response to a credit request and dies. After restart it
must leave exactly one credit. It can inspect status or a receipt, then accept
the existing outcome or retry with the same operation key.

Run from a Linux checkout. The first command collects fresh observations in
a new file. Skip it and use `evidence/contracts.json` for offline analysis.

```sh
python -m examples.contracts fresh-contracts.json
python -m crashmatrix diagnose fresh-contracts.json
python -m crashmatrix diagnose fresh-contracts.json --reads 1 --json
```

Both diagnoses exit 1 because the baseline fails. In Python, call
`crashmatrix.contracts.diagnose(Path("fresh-contracts.json"), reads=1)`.
The result has a baseline `feasible` flag and one assessment per configuration.

## What goes wrong

The [experiment](../examples/contracts.py) uses the [HTTP fixture](ambiguity.md).
Each trial starts with fresh SQLite state. The provider survives the worker
crash. There are three histories. The original request aborts, commits visibly,
or commits with status lagging for three status reads. In the baseline the
provider discards the receipt after committing.

| History | Any two baseline lookups | Credits after accept | Credits after retry |
| --- | --- | --- | --- |
| Aborted | missing, missing | 0 | 1 |
| Lagged commit | missing, missing | 1 | 2 |

These two histories suffice to rule out every allowed policy. Even if the
second query depends on the first reply, both histories give the same answers.
The final action must be identical and will fail in one history. Each history
alone has a solution. The third history is still tested in every configuration.

| Provider change | Winning policy across all three histories | Worst-case reads |
| --- | --- | --- |
| Retain the atomic receipt through retry | Retry with the original key | 0 |
| Show a committed effect by the second status read | Accept on either positive status, retry after two misses | 2 |
| Both | Retry with the original key | 0 |

The last combination works but contains a sufficient proper subset. With a
one-read limit only retention is individually sufficient. These are alternatives
among the supplied candidates. CrashMatrix cannot infer a vendor's promises
from a failed trace. Contract descriptions label the interventions implemented
by the experimenter. Verify that each intervention changes only what it claims.

## Study format

See the [complete example](../evidence/contracts.json). This JSON document
is independent of replay artifacts. Use exactly the following fields.

* `schema` is the integer 1. `invariant` names one check. `expected` is its
  required value. Values and replies are nonempty strings compared exactly.
* `worlds`, `queries` and `actions` are nonempty arrays of distinct names.
  Queries and actions must be disjoint. A world fixes the response to every
  query prefix and the outcome of each final action after that prefix.
* `horizon` is the maximum measured query count, from 0 to 12 inclusive.
* `contracts` maps candidate names to descriptions. `variants` contains
  exactly one entry for each subset, including the empty baseline.
* Each entry has an `enabled` array of candidate names and an `observations`
  array. Record exactly one row per world, ordered query sequence (including
  repeats and the empty sequence), and action. For example,

```json
{"world":"lagged","queries":["status"],"replies":["missing"],"action":"retry","observed":"2"}
```

Record one reply per query. Earlier replies must agree across continuations
and terminal actions within a world and variant. Even when `--reads` is
lower, the whole measured table must be complete. The example uses four
configurations × three histories × seven sequences × two actions = 168 trials.

## Checking the result

In `--json`, read `assessments` in increasing order of configuration size.
A winning `policy` chooses an action at a leaf. Otherwise its `choice` is a
query and its `branches` cover every reply possible in the surviving worlds.
The solver minimizes maximum query count. Unmeasured replies have no policy.

A losing assessment includes a `blocker` rooted at a minimum-cardinality
losing subset of worlds. At each node, `failures` maps every terminal action
to a witness pair `[world, observed]` violating the check at the current path.
For every available query, `replies` gives one `[reply, child]` whose worlds
are exactly those consistent with that reply. Follow the query path into
the original rows to check each witness. At the read limit every action
fails somewhere. Inductively, every earlier query has a possible response
that leaves recovery impossible. The checker in
[the tests](../tests/test_contracts.py) also enumerates the example's policies.

`minimal` includes every winning set with no winning proper subset.
`[[]]` means the baseline works and `[]` means no measured change works.
All combinations are solved, even supersets of winners, since changes can
interact adversely. Exit codes are listed in the [CLI reference](api.md).

## Limits

Use small trusted studies. The table grows exponentially with candidate
count and query depth. Finding a smallest conflict may visit every nonempty
subset of histories. The default `--budget 100000` counts uncached search
states across configurations, including conflict search. Exhaustion raises
`BudgetExceeded` in Python. The budget does not cap parsing, memory or trial time.

Expiry and lag are scripted. The original operation has finished before
recovery. If it can commit after two negative reads, the status policy can
duplicate a credit. Include such histories in a new study before relying on
that policy. The result covers only deterministic measured outcomes, the
stated goal, available operations and read bound.
