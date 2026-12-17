"""Reproduction, regression checks and budgeted deletion-based shrinking."""

from pathlib import Path

from .artifacts import capture, load, resolve
from .engine import execute
from .model import Divergence, Failure, Fault, Reduction, Trial, Unreachable


def replay(failure: Failure, script: Path | None = None) -> Trial:
    script = resolve(failure, script)
    try:
        trial = execute(script, failure.trial.faults, failure.config)
    except Unreachable as exc:
        raise Divergence(str(exc)) from exc
    if trial.observations() != failure.trial.observations():
        raise Divergence(
            f"events or checks changed, observed signature {trial.signature or 'PASS'}"
        )
    return trial


def assert_fixed(artifact: Path, script: Path) -> None:
    """pytest adapter. Allow source changes but require the schedule and checks."""
    original = load(artifact)
    trial = execute(script, original.trial.faults, original.config)
    if trial.signature:
        raise AssertionError([str(c) for c in trial.checks if c.failed])
    for c in original.trial.checks:
        if c.name != "legacy check" and not any(
            (r.name, r.expected) == (c.name, c.expected) for r in trial.checks
        ):
            raise AssertionError(f"missing or changed invariant {c.name}")


def minimize(
    failure: Failure, script: Path | None = None, budget: int = 100
) -> Failure:
    if budget < 2:
        raise ValueError(
            "need at least two executions for replay and independent verification"
        )
    script = resolve(failure, script)
    best = replay(failure, script)
    stats = Reduction(best.faults, 1, 0, 0, False)
    cache: dict[tuple[Fault, ...], Trial | None] = {}

    def probe(faults: list[Fault]) -> Trial | None:
        stats.executions += 1
        try:
            return execute(script, faults, failure.config)
        except Unreachable:
            stats.unreachable += 1
            return None

    def candidate(faults: list[Fault]) -> Trial | None:
        key = tuple(faults)
        if key in cache:
            stats.cache_hits += 1
            return cache[key]
        # Keep one execution in reserve for independent verification.
        if stats.executions + 2 >= budget:
            raise StopIteration
        a, b = probe(faults), probe(faults)
        if (a is None) != (b is None) or (
            a and b and a.observations() != b.observations()
        ):
            raise Divergence(f"inconsistent candidate {faults}")
        cache[key] = a if a and a.signature == failure.signature else None
        return cache[key]

    granularity = 2
    try:
        while best.faults:
            seq = best.faults
            partitions = min(granularity, len(seq))
            for i in range(partitions):
                lo = i * len(seq) // partitions
                hi = (i + 1) * len(seq) // partitions
                smaller = candidate(seq[:lo] + seq[hi:])
                if smaller:
                    best = smaller
                    granularity = max(2, partitions - 1)
                    break
            else:
                if partitions == len(seq):
                    break
                granularity = min(len(seq), partitions * 2)
        stats.one_minimal = True
    except StopIteration:
        pass
    verified = probe(best.faults)
    if not verified or verified.observations() != best.observations():
        raise Divergence("independent verification failed")
    result = capture(script, failure.config, verified)
    result.reduction = stats
    return result
