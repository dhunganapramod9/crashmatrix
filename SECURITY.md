# Security

CrashMatrix executes trusted Python repeatedly with inherited permissions,
environment variables, working directory and network access. Treat a scenario
and replay bundle like an executable. Review both before running them. A hash
only checks consistency. Work in a disposable environment with credentials
removed, network denied and no production mounts. Keep writes under state.

Do not include secrets in variants, checkpoints, stderr, observations, paths
or checks. Inspect files before sharing. The HTML report escapes text, has
no scripts and uses no external resources. Resource consumption is bounded
only partially. Avoid large or untrusted inputs.

For a suspected security issue use the repository's private vulnerability
reporting channel when enabled. If unavailable, request private contact
without disclosing details publicly. Maintainers should enable a private
channel before distribution. This prototype has no security support SLA.
