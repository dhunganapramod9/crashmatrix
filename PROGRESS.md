# Maintainer handoff

The published v0.2 baseline is commit a7396bf. See docs/results.md
for the verification record, docs/architecture.md for the fault boundary and
evidence/ for intentionally failing fixtures. Do not publish from this tree
without owner review. Re-run hosted CI for each new branch.

## Contract diagnosis

The [matched HTTP study](docs/contracts.md) tests key retention and bounded
status visibility. Both interventions use scripted provider behavior.
The [in-flight study](docs/inflight.md) reproduces a late duplicate. Next
test delayed admission, where a status barrier may miss the original.

## Next decisions

1. **v0.3** The local HTTP example now covers a post-commit disconnect,
   stale first read and keyed retry. Next isolate the provider process and
   test PostgreSQL transactions. Consider Redis expiry if a fixture needs it.
2. **v0.4** Validate one pinned MCP client/server pair offline. Use observed
   tool effects to drive OpenAI Agents SDK and LangGraph adapters. Preserve
   the distinction between retries by application, SDK and transport.
3. **v0.5** Define scheduling and trace semantics for two cooperating workers
   before claiming race coverage. A random seed alone is insufficient.
4. **v1.0** Consider distributed orchestration only after external users
   validate the local workflow. Require artifact migration tests, durable
   isolation boundaries, retention controls and maintained CI matrices.

Open adoption risks include scenario instrumentation effort, imported code
outside the digest, no process sandbox, schema lockstep, and startup cost.
Get feedback from independent maintainers using disposable scenarios.

Verification completed locally on Linux Python 3.12.14. The fresh-wheel
lifecycle and 19-test suite passed. See docs/results.md for measured
limitations. The [published baseline CI](https://github.com/dhunganapramod9/crashmatrix/actions/runs/50037256185) passed on Python 3.10, 3.12 and 3.14. Browser accessibility remains unverified.


## Bounded recovery experiment

The [study](docs/ambiguity.md) runs a provider outside the client process,
tests recovery against key expiry and stale observations, then checks
synthesized decisions by independent enumeration. The original HTTP example
remains the simpler single-process baseline. Keep the solver experimental.
Before connecting to PostgreSQL, define which contract enforces a visibility
bound or rejects retries after receipt expiry. Include provider restart and
concurrent in-flight requests as separate changes.
