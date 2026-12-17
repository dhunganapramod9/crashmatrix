# Can a restarted client know whether to retry?

**The same client transcript can lead to zero or two credits.** A worker sends
a keyed request, receives no reply, saves an unknown outcome and dies. We give
its replacement two kinds of reads, the choice to retry once or accept the
original result, and a deadline measured in reads. Can one decision rule
finish with exactly one credit for every provider history we allow?

## Reproduce from a trusted checkout

Run on Linux with Python 3.10+ and local TCP enabled. No external service,
payment account or API key is involved. Run from the repository root.

```sh
# Check the saved results without opening sockets or running scenarios.
python examples/verify_ambiguity.py evidence/ambiguity.json

# Generate fresh measurements using a new output path.
python -m examples.ambiguity fresh.json
python examples/verify_ambiguity.py fresh.json
cmp evidence/ambiguity.json fresh.json
```

The [experiment](../examples/ambiguity.py) runs a local HTTP provider on a
supervisor thread in a different process from the disposable client. An
ephemeral loopback port and separate SQLite file are allocated per trial.
The provider stays alive across SIGKILL and the replacement client's calls.
Each trial starts three interpreters for the initial POST, recovery and
a verifier-only audit. The verifier reads the effect count after the decision.

The first POST always closes before response headers. The client receives
RemoteDisconnected, writes `R17 unknown` and reaches the same kill site.
The provider either closes without writing, or atomically commits an effect
and a key-to-effect receipt. Expiry deletes just the receipt in another
transaction. The client's retry always carries the original key. This
provider treats an absent key as new. One request is outstanding at a time.

## What the client can see

A world is a fixed provider behavior. Each row adds one possible history
to the rows above it. The right column gives the smallest worst-case read
budget for a policy satisfying all histories so far.

| World | First POST | Key on restart | Status reads before first hit | Minimum reads |
| --- | --- | --- | --- | ---: |
| aborted | no effect | absent | never hits | — |
| retained | committed | present | two misses | 0 |
| visible | committed | expired | zero misses | 1 |
| one_miss | committed | expired | one miss | 2 |
| two_misses | committed | expired | two misses | 3 |

A status query reads a lagging view of the effect. A receipt query returns
whether the provider still holds the key. Only status queries advance this
model's lag counter. Both return found or missing. The policy observes its
own query and the reply. It cannot branch on wall time, provider internals,
the ephemeral port or verifier output. The fixture enforces that contract by
executing a restricted decision tree. It does not sandbox arbitrary Python.

## A concrete contradiction

Within two reads, every possible sequence of these queries produces only
misses in **aborted** and **two_misses**. Their durable client record is
identical. A deterministic client therefore makes the same terminal choice.

| Final action | Credits in aborted | Credits in two_misses |
| --- | ---: | ---: |
| Accept without sending | 0 | 1 |
| Retry with the same key | 1 | 2 |

Each history is individually solvable. Together they defeat every available
two-read policy. This is a minimum-cardinality conflict for this table.
The third status read separates them. The synthesized policy accepts on the
first hit and retries after three misses. We ran the four policies found
at their first feasible budgets in all their corresponding worlds, for
14 fresh executions beyond the 150 measurement trials.

### Try to break the result

The held-out provider keeps a committed effect invisible for three reads
and expires the key. Recovery sees the same replies as in the aborted world.
The synthesized policy retries and creates a second credit. This extra trial
is excluded from policy selection. See `holdout` in the [raw data](../evidence/ambiguity.json).

Under the stated semantics the counterexample generalizes. For any finite
read budget h, compare an aborted operation with an expired committed one
whose first h status reads miss. Receipt lookups miss in both. Induction
on the reply prefix shows every allowed deterministic policy observes the
same responses until its deadline. Neither terminal action succeeds in
both. Randomization cannot guarantee success with probability one in both.
Changing the contract changes the conclusion. A durable key, an authoritative
lookup with a visibility bound or permission to leave the outcome pending
can each change the problem. Three polls are unsafe as general production advice.

## How the analysis works

The [solver](../crashmatrix/decision.py) consumes a complete rectangular
table. An observation records a hidden world, ordered query names, ordered
replies, a terminal action and a pass bit. At horizon h there must be one
consistent verdict per world, action and query word of length zero through
h. Repeated measurements must agree. A prefix cannot change its answer
based on a later request. Conflicting evidence invalidates the model.

At a node, keep the possible worlds B and the executed query prefix p.
If one terminal action passes for every world in B, the cost is zero.
Otherwise each candidate read partitions B by its next observed reply.
Charge one plus the largest child cost. Choose the cheapest read for which
all children have solutions. At the horizon, an unresolved node costs
infinity. Memoize by both B and p because repeated reads can change state
even when they reveal no new information.

Induction on the remaining horizon proves optimality for this finite input.
Every deterministic root is either an action or one of the available queries.
A terminal root must work in all remaining worlds. A query must work in
every reachable reply branch, and each branch has a smaller remaining
budget. Combining its optimal children attains the lower bound. If no tree
works, search subsets by increasing cardinality until the first losing set.
This is exact within the supplied table. It is distinct from deleting faults
from a single failing schedule.

The study uses 5 × 2 × (1 + 2 + 4 + 8) = 150 fixed plans. The independent
[checker](../examples/verify_ambiguity.py) imports no solver code. It builds
all syntactic binary-response trees, evaluates each against the measured
table and checks all 16 bounded decisions, minimal conflicts, policy depths
and live transcripts. Tree counts obey T(0) = 2 and T(h+1) = 2 + 2 T(h)²,
giving 2, 10, 202 and 81,610. The trees are evaluated offline. Only the
measurement, validation and held-out runs contact the fixture.

## Limits and prior work

This experiment is small by design. The table grows exponentially with the
query bound. Finding a smallest conflict can enumerate every subset of
worlds. Exhaustive tree checking grows doubly exponentially. Use only small,
trusted inputs. The evidence format here is experimental and separate from
v0.2 replay artifacts. The checker validates consistency against recorded
data. It cannot authenticate measurements. Regenerate them to check provenance.

The client is real, response loss occurs over TCP and the ledger uses SQLite.
Expiry and replication delay are scripted. No external database, SDK,
concurrent client, real lease clock or universal visibility bound is tested.
All terminal retries succeed at the transport level. Exactly one effect
does not establish receipt delivery, linearizability or progress outside the
deadline. The horizons deliberately exclude escalation and indefinite waits.

* [Birrell and Nelson, Implementing Remote Procedure Calls, §3](https://www.cs.cmu.edu/~dga/15-712/F07/papers/birrell842.pdf)
  describes the zero-or-one ambiguity after a failed call.
* [Lee et al., RIFL](https://web.stanford.edu/~ouster/cgi-bin/papers/rifl.pdf)
  explains how expiry of completion records can enable double execution.
  RIFL rejects obsolete leases. Our provider explicitly permits key reuse.
  [Stripe's idempotency documentation](https://docs.stripe.com/api/idempotent_requests)
  describes key reuse after removal. The lookup semantics here are invented
  for the experiment and make no claim about Stripe's read consistency.
* [Clarkson and Schneider, Hyperproperties](https://www.cs.cornell.edu/fbs/publications/Hyperproperties.pdf)
  motivates checking relations between histories. [Chatterjee and Doyen](https://arxiv.org/abs/1107.2141)
  formalize strategies that must agree on indistinguishable observations.
  Our finite deterministic model is considerably narrower.
* [Alvaro et al., Lineage-driven Fault Injection](https://people.ucsc.edu/~palvaro/molly.pdf)
  uses data provenance to guide fault exploration. Here the researcher
  enumerates a small explicit world set and the tool searches over recovery
  policies. Independent verification becomes affordable at these bounds.

The engineering contribution is the executable connection between crash
experiments, recovery decisions and independently checkable counterexamples.
This review does not establish research priority.
