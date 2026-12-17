"""Independent exhaustive checker for the recovery experiment's finite policy space."""

import json
import sys
from collections.abc import Iterator
from itertools import combinations, product
from pathlib import Path
from typing import Any

# Deliberately independent of decision.py, including generation and evaluation.
WORLDS = ("aborted", "retained", "visible", "one_miss", "two_misses")
READS = ("status", "receipt")
ENDS = ("accept", "retry")
ANSWERS = ("found", "missing")


def trees(limit: int) -> Iterator[dict[str, Any]]:
    for action in ENDS:
        yield {"choice": action, "branches": {}}
    if limit:
        for query in READS:
            for children in product(trees(limit - 1), repeat=2):
                yield {
                    "choice": query,
                    "branches": dict(zip(ANSWERS, children, strict=True)),
                }


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def verify(data: dict[str, Any]) -> None:
    """Reject incomplete grids and check every positive and negative result."""
    replies: dict[tuple[str, tuple[str, ...]], str] = {}
    safe = {}
    for row in data["observations"]:
        w = row["world"]
        path = tuple(row["queries"])
        key = (w, path, row["action"])
        require(
            key not in safe and type(row["passed"]) is bool,
            "invalid or repeated outcome",
        )
        require(
            type(row["credits"]) is int
            and row["credits"] >= 0
            and row["passed"] == (row["credits"] == 1),
            "wrong credit verdict",
        )
        safe[key] = row["passed"]
        require(len(path) == len(row["replies"]), "reply count")
        for i, answer in enumerate(row["replies"], 1):
            require(
                answer in ANSWERS
                and replies.setdefault((w, path[:i]), answer) == answer,
                "inconsistent reply",
            )
    required = {
        (w, path, a)
        for n in range(4)
        for path in product(READS, repeat=n)
        for w, a in product(WORLDS, ENDS)
    }
    require(set(safe) == required, "incomplete experiment grid")

    def succeeds(tree: dict[str, Any], world: str, limit: int) -> tuple[bool, int]:
        path: tuple[str, ...] = ()
        while tree["choice"] in READS:
            require(len(path) < limit, "horizon exceeded")
            path += (tree["choice"],)
            tree = tree["branches"][replies[world, path]]
        require(tree["choice"] in ENDS and not tree["branches"], "invalid leaf")
        return safe[world, path, tree["choice"]], len(path)

    # Enumerate complete trees before considering any required set of worlds.
    masks = []
    for depth in range(4):
        masks.append(
            {
                frozenset(w for w in WORLDS if succeeds(t, w, depth)[0])
                for t in trees(depth)
            }
        )
    remaining = {(n, WORLDS[:size]) for size in range(2, 6) for n in range(4)}
    live = {(r["horizon"], r["world"]): r for r in data["executions"]}
    require(len(live) == len(data["executions"]), "repeated live run")
    full_policy = None
    for result in data["decisions"]:
        worlds = tuple(result["worlds"])
        horizon = result["horizon"]
        require((horizon, worlds) in remaining, "unexpected decision")
        remaining.remove((horizon, worlds))

        def wins(subset: tuple[str, ...], depth: int) -> bool:
            return any(set(subset) <= mask for mask in masks[depth])

        if horizon == 3 and worlds == WORLDS:
            full_policy = result["policy"]
        if result["policy"] is not None:
            outcomes = [succeeds(result["policy"], w, horizon) for w in worlds]
            require(
                not result["conflict"] and all(ok for ok, _ in outcomes),
                "unsafe policy",
            )
            used = max(n for _, n in outcomes)
            require(not used or not wins(worlds, used - 1), "suboptimal policy")
            if used == horizon:
                for w in worlds:
                    require((used, w) in live, "missing live run")
                    run = live.pop((used, w))
                    node = result["policy"]
                    prefix: tuple[str, ...] = ()
                    events = [{"kind": "client", "name": "R17 unknown", "detail": ""}]
                    while node["choice"] in READS:
                        prefix += (node["choice"],)
                        reply = replies[w, prefix]
                        events.append(
                            {"kind": "read", "name": node["choice"], "detail": reply}
                        )
                        node = node["branches"][reply]
                    events.append(
                        {"kind": "action", "name": node["choice"], "detail": ""}
                    )
                    require(
                        run["events"] == events and run["credits"] == 1,
                        "live trace mismatch",
                    )
        else:
            conflict = tuple(result["conflict"])
            require(
                set(conflict) <= set(worlds) and not wins(conflict, horizon),
                "invalid conflict",
            )
            for n in range(1, len(conflict)):
                require(
                    all(wins(group, horizon) for group in combinations(worlds, n)),
                    "smaller conflict exists",
                )
    require(not remaining and not live, "missing decision or extra run")
    challenge = data["holdout"]
    require(
        challenge["provider"] == {"committed": True, "expired": True, "misses": 3},
        "holdout changed",
    )
    require(
        full_policy is not None and challenge["policy"] == full_policy,
        "holdout policy mismatch",
    )
    # Three misses follow the same recovery path as the never-committed POST.
    absent = next(
        run
        for run in data["executions"]
        if run["world"] == "aborted" and run["horizon"] == 3
    )
    require(
        challenge["events"] == absent["events"] and challenge["credits"] == 2,
        "holdout trace mismatch",
    )


if __name__ == "__main__":
    verify(json.loads(Path(sys.argv[1]).read_text()))
    print(
        "Verified 16 decisions against all 81,610 binary-response trees through depth three."
    )
