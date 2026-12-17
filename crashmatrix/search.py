"""Explore a tree whose children are points on the final recovery attempt."""

import random
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .engine import execute
from .model import Config, Divergence, Fault, Summary, Trial, Unreachable


def explore(
    script: Path, config: Config, on_failure: Callable[[Trial], None] | None = None
) -> Summary:
    rng = random.Random(config.seed)
    summary = Summary(config)
    queue: deque[tuple[list[Fault], Trial | None]] = deque([([], None)])
    while queue and len(summary.trials) + len(summary.skipped) < config.budget:
        if config.strategy == "random":
            i = rng.randrange(len(queue))
            queue[i], queue[0] = queue[0], queue[i]
        faults, parent = queue.popleft()
        try:
            trial = execute(script, faults, config)
        except Unreachable:
            summary.skipped.append(faults)
            continue
        if parent:
            for i, attempt in enumerate(trial.history[:-1]):
                expected = parent.history[i].events
                if expected[: len(attempt.events)] != attempt.events:
                    raise Divergence(f"worker {i} diverged from parent at {faults}")
        summary.trials.append(trial)
        if trial.signature:
            if on_failure:
                on_failure(trial)
            if not faults:
                break
        points = trial.history[-1].points()
        if not faults and not points and config.depth:
            raise ValueError("no checkpoints observed")
        if len(faults) < config.depth:
            for point in points:
                if not config.occurrence or point.occurrence == config.occurrence:
                    queue.append(([*faults, point], trial))
    if (
        config.depth
        and config.occurrence
        and len(summary.trials) == 1
        and not summary.skipped
        and not queue
        and not summary.trials[0].signature
    ):
        raise ValueError("no matching checkpoint occurrence")
    summary.pending = len(queue)
    return summary


def sweep(script: Path) -> list[dict[str, Any]]:
    """v0.1 API, including the legacy error-string format."""
    result = explore(script, Config(budget=10001))
    if result.skipped:
        raise Divergence("checkpoint trace diverged")
    return [
        {
            "target": i,
            "trace": [p.name for p in t.history[0].points()],
            "recovery": [p.name for p in t.history[-1].points()] if i else [],
            "errors": [
                c.observed if c.name == "legacy check" else str(c)
                for c in t.checks
                if c.failed
            ],
        }
        for i, t in enumerate(result.trials)
    ]
