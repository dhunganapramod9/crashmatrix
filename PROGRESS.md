# Maintainer handoff

Local v0.2 candidate. No upstream Git history was present. See docs/results.md
for the verification record, docs/architecture.md for the fault boundary and
evidence/ for intentionally failing fixtures. Do not publish from this tree
without owner review. First re-run clean installation and hosted CI.

## Next decisions

1. **v0.3** Start with a local HTTP service that commits then closes before
   sending a response. Compare real transport evidence with the synthetic
   example. Add a reconciliation case with a stale first read. Prioritize
   PostgreSQL transactions next, then Redis expiry if a fixture needs it.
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
limitations. Next run CI on 3.10 and 3.14, verify browser accessibility,
then start the local HTTP fixture.
