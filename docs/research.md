# Why target recovery paths?

## Evidence from maintainers and users

Status reflects the GitHub snapshot reviewed during v0.2 development. These
reports motivate the local fixtures. No live SDK or service was exercised.

* [OpenAI Agents SDK #6366](https://github.com/openai/openai-agents-python/issues/6366)
  is closed. The report and follow-up tests showed repeat calls after
  ambiguous transport failures with retries enabled. The thread discusses
  read-only and idempotency hints. Maintainers recommend keeping the default
  zero retries for unsafe tools and checking service state before repeating
  an action. [Merged #6404](https://github.com/openai/openai-agents-python/pull/6404)
  updated documentation and an example. Retry semantics stayed in place.
* [LangGraph #9622](https://github.com/langchain-ai/langgraph/issues/9622)
  was open. The reproduction uses a ToolNode with retry policy and a service
  that commits before losing a reply. Discussion covers retry classification,
  idempotency, destination reconciliation and the risk of treating a stale
  read as evidence that nothing committed. The issue references
  [#8802](https://github.com/langchain-ai/langgraph/issues/8802). A search for
  PRs referencing 9622 found no confirmed resolution.
* [MCP #3394](https://github.com/modelcontextprotocol/modelcontextprotocol/issues/3394)
  was open. This is a clarification request about application retries with
  fresh RPC IDs. The reporter explicitly distinguishes this from an automatic
  SDK retry. [SEP-3182](https://github.com/modelcontextprotocol/modelcontextprotocol/pull/3182)
  proposed request keys and was closed without merging. Discussion led to
  independent evidence and a [lost-response contract](https://github.com/zambodotdev/lost-response-test-contract)
  separating protection from recovery of an outcome. Counting effects alone
  cannot establish that the caller got a correct receipt.

These reports motivate distinct experiments for transport loss and process
death. They do not establish how common these failures are or predict demand.

## Prior art and design consequences

| Approach | Capability studied | Decision here |
| --- | --- | --- |
| [FoundationDB](https://apple.github.io/foundationdb/testing.html) | Simulates a cluster and injects faults under deterministic control | Use explicit sites within ordinary Python code and report the weaker control boundary |
| [Antithesis](https://antithesis.com/docs/introduction/) | Autonomous exploration in deterministic simulation | Keep a local schedule and verify observations on replay |
| [Jepsen](https://github.com/jepsen-io/jepsen) | Histories, nemeses and checkers for distributed systems | Separate fault placement from the user's durable-state oracle |
| [Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html) | Generates and shrinks sequences of stateful actions | Explore the observed recovery frontier and shrink ordered schedules |
| [Delta debugging](https://www.st.cs.uni-saarland.de/dd/) | Reduces failure-inducing inputs by retesting subsets | Delete contiguous partitions, finish with individual deletions |
| [Chaos Mesh](https://chaos-mesh.org/docs/simulate-network-chaos-on-kubernetes/) | NetworkChaos experiments over Kubernetes workloads | Keep initial deployment local and single-worker |
| [Toxiproxy](https://github.com/Shopify/toxiproxy) | TCP connection faults | A synthetic timeout after commit has a narrower scope than a real proxy |
| [Temporal](https://docs.temporal.io/develop/python/testing-suite) | Checks workflow code against saved event history | Rerun the effects against new local storage and compare results |
| [CrossTrace](https://github.com/mac146/crosstrace) | Records agent traffic and injects replay faults | Focus on recovery after actual worker death, including repeated deaths |
| [DeepEval](https://github.com/confident-ai/deepeval) | Agent trajectories and tool-use evaluation | Require explicit business assertions against persisted state |

The useful combination is small, local and inspectable. Developers supply
checkpoints, deterministic setup and a verifier. This labor, the need for a
disposable provider and subprocess startup cost are significant adoption costs.
No claim of exclusive functionality or superiority follows from this review.
