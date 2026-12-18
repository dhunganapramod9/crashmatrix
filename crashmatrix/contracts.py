"""Compare measured provider configurations without dropping difficult histories."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .artifacts import _object
from .decision import Observation, Policy, Refutation, _solve


class BudgetExceeded(RuntimeError):
    """No completeness claim can be made for this search."""


@dataclass(frozen=True)
class Blocker:
    worlds: tuple[str, ...]
    # For each action, name one world where it violates the goal and the actual result.
    failures: dict[str, tuple[str, str]]
    replies: dict[str, tuple[str, "Blocker"]]


@dataclass(frozen=True)
class Assessment:
    enabled: tuple[str, ...]
    policy: Policy | None
    blocker: Blocker | None


@dataclass(frozen=True)
class Diagnosis:
    invariant: str
    expected: str
    horizon: int
    contracts: dict[str, str]
    assessments: list[Assessment]
    minimal: list[tuple[str, ...]]
    states: int

    @property
    def feasible(self) -> bool:
        return self.assessments[0].policy is not None


def _names(value: Any) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not all(isinstance(v, str) and v.strip() for v in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError("expected a list of unique nonempty names")
    return tuple(value)


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a nonempty string")
    return value


def _fields(obj: Any, keys: str) -> None:
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise ValueError(f"expected fields {keys}")


def _rows(
    raw: Any, limit: int, expected: str
) -> tuple[list[Observation], dict[tuple[str, tuple[str, ...], str], str]]:
    if not isinstance(raw, list):
        raise ValueError("expected observations array")
    rows = []
    values = {}
    for row in raw:
        _fields(row, "world queries replies action observed")
        world = _text(row["world"])
        action = _text(row["action"])
        if not isinstance(row["queries"], list) or not isinstance(row["replies"], list):
            raise ValueError("queries and replies must be arrays")
        path = tuple(_text(v) for v in row["queries"])
        replies = tuple(_text(v) for v in row["replies"])
        if len(path) > limit:
            raise ValueError("observation exceeds study horizon")
        key = (world, path, action)
        if key in values:
            raise ValueError(f"repeated observation {key}")
        values[key] = _text(row["observed"])
        rows.append(Observation(world, path, replies, action, values[key] == expected))
    return rows, values


def _blocker(
    proof: Refutation,
    values: dict[tuple[str, tuple[str, ...], str], str],
    path: tuple[str, ...] = (),
) -> Blocker:
    return Blocker(
        proof.worlds,
        {a: (w, values[w, path, a]) for a, w in proof.failures.items()},
        {
            q: (reply, _blocker(child, values, (*path, q)))
            for q, (reply, child) in proof.replies.items()
        },
    )


def diagnose(
    path: Path, *, budget: int = 100000, reads: int | None = None
) -> Diagnosis:
    """Find every inclusion-minimal measured change that permits safe recovery."""
    try:
        data = json.loads(path.read_bytes(), object_pairs_hook=_object)
    except RecursionError as exc:
        raise ValueError("study nested too deeply") from exc
    _fields(
        data,
        "schema invariant expected worlds queries actions horizon contracts variants",
    )
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("unsupported contract study schema")
    invariant, expected = _text(data["invariant"]), _text(data["expected"])
    worlds, queries, actions = (
        _names(data[k]) for k in ("worlds", "queries", "actions")
    )
    limit = data["horizon"]
    if type(limit) is not int or not 0 <= limit <= 12:
        raise ValueError("study horizon must be between 0 and 12")
    if reads is None:
        reads = limit
    if type(reads) is not int or not 0 <= reads <= limit:
        raise ValueError("reads outside measured horizon")
    if type(budget) is not int or budget < 1:
        raise ValueError("budget must be a positive number of search states")
    contracts = data["contracts"]
    if not isinstance(contracts, dict) or not isinstance(data["variants"], list):
        raise ValueError("expected contract descriptions and a variants array")
    for name, description in contracts.items():
        _text(name)
        _text(description)
    variants = {}
    for variant in data["variants"]:
        _fields(variant, "enabled observations")
        enabled = tuple(sorted(_names(variant["enabled"])))
        if enabled in variants or not set(enabled) <= contracts.keys():
            raise ValueError(f"duplicate or unknown contract combination {enabled}")
        variants[enabled] = variant["observations"]
    if len(variants) != 2 ** len(contracts):
        raise ValueError(
            "missing contract combinations, including baseline or joint trials"
        )

    states = 0

    def spend() -> None:
        nonlocal states
        if states >= budget:
            raise BudgetExceeded(f"search incomplete after {budget} states")
        states += 1

    assessments = []
    minimal: list[tuple[str, ...]] = []
    for enabled in sorted(variants, key=lambda v: (len(v), v)):
        rows, values = _rows(variants[enabled], limit, expected)
        decision, proof = _solve(
            rows,
            worlds,
            queries,
            actions,
            reads,
            on_state=spend,
            explain_loss=True,
            evidence_horizon=limit,
        )
        assessments.append(
            Assessment(
                enabled, decision.policy, _blocker(proof, values) if proof else None
            )
        )
        if decision.policy and not any(set(other) <= set(enabled) for other in minimal):
            minimal.append(enabled)
    return Diagnosis(
        invariant, expected, reads, contracts, assessments, minimal, states
    )


def _rule(policy: Policy) -> str:
    if not policy.branches:
        return policy.choice
    return (
        policy.choice
        + " {"
        + ", ".join(f"{r} → {_rule(p)}" for r, p in policy.branches.items())
        + "}"
    )


def describe(report: Diagnosis) -> str:
    lines = [
        f"{report.invariant} · expected {report.expected} · at most {report.horizon} reads"
    ]
    baseline = report.assessments[0]
    if baseline.policy:
        lines.append("Baseline succeeds · " + _rule(baseline.policy))
    else:
        assert baseline.blocker
        proof = baseline.blocker
        lines.append(
            "No baseline policy · minimum conflicting histories · "
            + ", ".join(proof.worlds)
        )
        for action, (world, observed) in proof.failures.items():
            lines.append(f"  {action} fails in {world} · observed {observed}")
        for query, (reply, child) in proof.replies.items():
            lines.append(
                f"  {query} can return {reply} · still unresolved in {', '.join(child.worlds)}"
            )
        if proof.replies:
            lines.append("  Use --json for the full tree of blocking replies.")
        if not report.minimal:
            lines.append("No tested combination suffices within this bound.")
        for result in report.assessments:
            if result.enabled in report.minimal and result.policy:
                lines.append("Minimal change · " + " + ".join(result.enabled))
                lines.extend("  " + report.contracts[k] for k in result.enabled)
                lines.append(
                    f"  {result.policy.depth} worst-case reads · {_rule(result.policy)}"
                )
    lines.append(
        f"{len(report.assessments)} configurations · {report.states} search states · measured histories only"
    )
    return "\n".join(lines)
