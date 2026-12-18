"""Measure a full factorial of provider contracts on the same HTTP failures."""

import argparse
import json
from itertools import combinations, product
from pathlib import Path

from crashmatrix.artifacts import write
from crashmatrix.decision import Policy
from examples.ambiguity import ACTIONS, QUERIES, World, experiment, fixed

CONTRACTS = {
    "retain-key": "Keep the atomic operation receipt through the entire retry window.",
    "bounded-status": "A committed operation is visible by the second status read.",
}
WORLDS = {
    "aborted": World(False),
    "visible": World(True, expired=True),
    "lagged": World(True, expired=True, misses=3),
}
HORIZON = 2


def provider_history(name: str, enabled: tuple[str, ...]) -> World:
    original = WORLDS[name]
    return World(
        original.committed,
        original.expired and "retain-key" not in enabled,
        min(1, original.misses) if "bounded-status" in enabled else original.misses,
    )


def observe(world: World, policy: Policy) -> tuple[list[str], str, str]:
    trial = experiment(world, policy)
    if (
        len(trial.checks) != 1
        or trial.checks[0].name != "R17 credits"
        or trial.checks[0].expected != "1"
    ):
        raise RuntimeError("missing or changed provider audit")
    events = trial.history[-1].events
    return (
        [e.detail for e in events if e.kind == "read"],
        events[-1].name,
        trial.checks[0].observed,
    )


def measure() -> dict[str, object]:
    variants = []
    for size in range(len(CONTRACTS) + 1):
        for enabled in combinations(CONTRACTS, size):
            rows = []
            for depth in range(HORIZON + 1):
                for path in product(QUERIES, repeat=depth):
                    for name, action in product(WORLDS, ACTIONS):
                        replies, actual, credits = observe(
                            provider_history(name, enabled), fixed(path, action)
                        )
                        if actual != action:
                            raise RuntimeError("unexpected terminal action")
                        rows.append(
                            dict(
                                world=name,
                                queries=path,
                                replies=replies,
                                action=action,
                                observed=credits,
                            )
                        )
            variants.append(dict(enabled=enabled, observations=rows))
    return dict(
        schema=1,
        invariant="R17 credits",
        expected="1",
        worlds=list(WORLDS),
        queries=QUERIES,
        actions=ACTIONS,
        horizon=HORIZON,
        contracts=CONTRACTS,
        variants=variants,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, json.dumps(measure(), indent=2) + "\n")
