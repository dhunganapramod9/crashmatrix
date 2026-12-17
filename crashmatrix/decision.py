"""Exact finite-horizon recovery decisions from a complete experiment table."""

from dataclasses import dataclass, field
from functools import cache
from itertools import combinations, product


@dataclass(frozen=True)
class Observation:
    world: str
    queries: tuple[str, ...]
    replies: tuple[str, ...]
    action: str
    passed: bool


@dataclass(frozen=True)
class Policy:
    """A leaf chooses a terminal action. An internal node requests a reading."""

    choice: str
    branches: dict[str, "Policy"] = field(default_factory=dict)

    @property
    def depth(self) -> int:
        return 1 + max((p.depth for p in self.branches.values()), default=-1)


@dataclass(frozen=True)
class Decision:
    policy: Policy | None
    conflict: tuple[str, ...] = ()


def solve(
    observations: list[Observation],
    *,
    worlds: tuple[str, ...],
    queries: tuple[str, ...],
    actions: tuple[str, ...],
    horizon: int,
) -> Decision:
    """Minimize worst-case reads, or find a smallest losing subset of worlds.

    Each world fixes the response to every query prefix. Future queries and
    the terminal action cannot affect earlier observations. Missing evidence
    or inconsistent replays invalidate the analysis.
    """
    if type(horizon) is not int or horizon < 0:
        raise ValueError("horizon must be a nonnegative integer")
    for names in (worlds, queries, actions):
        if (
            not names
            or len(set(names)) != len(names)
            or not all(isinstance(n, str) and n for n in names)
        ):
            raise ValueError("expected nonempty, unique names")
    if set(queries) & set(actions):
        raise ValueError("query and terminal action names overlap")
    replies: dict[tuple[str, tuple[str, ...]], str] = {}
    outcomes: dict[tuple[str, tuple[str, ...], str], bool] = {}
    for row in observations:
        if (
            row.world not in worlds
            or row.action not in actions
            or any(q not in queries for q in row.queries)
            or len(row.queries) != len(row.replies)
            or type(row.passed) is not bool
        ):
            raise ValueError("invalid observation")
        if len(row.queries) > horizon:
            continue
        for i, reply in enumerate(row.replies, 1):
            if not isinstance(reply, str):
                raise ValueError("expected a string reply")
            if replies.setdefault((row.world, row.queries[:i]), reply) != reply:
                raise ValueError("inconsistent response to a query prefix")
        if (
            outcomes.setdefault((row.world, row.queries, row.action), row.passed)
            != row.passed
        ):
            raise ValueError("inconsistent action outcome")
    for length in range(horizon + 1):
        for prefix in product(queries, repeat=length):
            for world, action in product(worlds, actions):
                if (world, prefix, action) not in outcomes:
                    raise ValueError(
                        f"missing evidence for {world}, {prefix}, {action}"
                    )

    @cache
    def search(possible: tuple[str, ...], prefix: tuple[str, ...]) -> Policy | None:
        for action in actions:
            if all(outcomes[w, prefix, action] for w in possible):
                return Policy(action)
        if len(prefix) == horizon:
            return None
        best = None
        for query in queries:
            path = (*prefix, query)
            partition: dict[str, list[str]] = {}
            for w in possible:
                partition.setdefault(replies[w, path], []).append(w)
            branches = {}
            for answer, group in partition.items():
                child = search(tuple(group), path)
                if child is None:
                    break
                branches[answer] = child
            else:
                policy = Policy(query, branches)
                if best is None or policy.depth < best.depth:
                    best = policy
        return best

    winner = search(worlds, ())
    if winner:
        return Decision(winner)
    for size in range(1, len(worlds) + 1):
        for subset in combinations(worlds, size):
            if search(subset, ()) is None:
                return Decision(None, subset)
    raise AssertionError("full set was already found infeasible")
