# Failure model and architecture

The supervisor in engine.py creates one temporary directory per schedule.
Every worker gets the same state subdirectory within that schedule. The
supervisor starts a separate session per worker, disconnects stdin and
stdout, and stores stderr separately for diagnosis. A context-local callback
records observations in memory. Immediately before SIGKILL the worker writes
a trace outside the scenario state. The supervisor requires both a matching
exit signal and a result. A clean exit without a result, worker exception
or timeout is an infrastructure failure. Cleanup signals the process group,
reaps the worker and removes the temporary directory. Setup and verification
are outside the injectable region.

Search begins with a clean control. After each reachable schedule, append
each eligible checkpoint from its final attempt. A child has one parent, so
no visited set is necessary. Earlier worker observations must agree with the
parent through each kill. A target missed on normal completion is skipped and
makes the result incomplete. Empty controls without sites are rejected for
positive depths unless the control already failed.

For at most b sites per attempt and d kills, there can be up to
1 + b + ... + b^d trials. A k-kill trial starts k + 2 processes including
the verifier. The queue and completed traces live in memory. Limit budgets
and event sizes. There is a 10,000-event limit per attempt. Exhausting
the queue says nothing about other seeds, possible interleavings, unmarked
instructions or checkpoints beyond the selected bounds.

## Replay and shrinking

Replay requires equal ordered event streams and invariant evaluations.
Timings and process IDs are excluded. Fresh directories isolate trials.
The source hash covers the scenario file only. Pinned imports, environment,
clock inputs and external services remain the developer's responsibility.

Minimization first replays the input. It tries dropping contiguous partitions,
increases granularity after a stalled pass and restarts after a successful
deletion. Each new candidate runs twice. Inconsistent reachability, events
or checks abort reduction. Two misses reject a candidate. An in-memory cache
keys exact schedules for this one reduction. Only the same complete failed
triple multiset is accepted. The final execution is always fresh and must
match the best observations. A budget-limited result is still verified.
Single-deletion minimal means no tested deletion of one remaining fault
reproduced the signature. Removing several together, changing occurrences or
choosing a different schedule could yield a shorter result. Repetition can
expose instability but cannot prove its absence.

## Limits

* Linux SIGKILL tests process death. Kernel buffers, other machines, torn
  writes, fsync guarantees, power loss and machine reboot are outside scope.
* One synchronous worker per attempt. Avoid concurrent callbacks, daemon
  processes, detached sessions or untrusted code. A parent killed externally
  cannot guarantee cleanup. No scheduler, container or network sandbox.
* State events are scenario observations. The framework cannot infer
  transactional boundaries. The example has no checkpoint between provider
  commit and saving the pending receipt. Instrument that gap separately when
  testing a real implementation.
* The lost-response example simulates a timeout. No packet loss or framework
  SDK behavior is inferred. Provider keys assume immutable operations,
  atomic deduplication and adequate retention.
* Failure output uses an exclusive hard link from a temporary file on the
  same filesystem. Use local storage with hard-link support. No claim of
  power-loss durability. Do not reuse paths or interpret stale outputs as a
  new run. JSON contains potentially sensitive scenario data.
