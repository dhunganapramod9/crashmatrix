import json
from dataclasses import asdict
from itertools import product
from pathlib import Path

import pytest

from crashmatrix.artifacts import digest
from crashmatrix.decision import Observation, solve
from examples.ambiguity import ACTIONS, QUERIES, SCRIPT, WORLDS, experiment, fixed
from examples.verify_ambiguity import verify

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence/ambiguity.json"


def test_three_way_conflict_requires_more_than_pairs() -> None:
    # Every pair has an action in common. All three together have none.
    names = ("a", "b", "c")
    rows = [Observation(w, (), (), a, w != a) for w, a in product(names, repeat=2)]
    result = solve(rows, worlds=names, queries=("lookup",), actions=names, horizon=0)
    assert result.policy is None and result.conflict == names


def test_adaptive_reads_beat_every_fixed_pair() -> None:
    # The non-authoritative east replica defaults to 0 and west to 1.
    # Reading both replicas cannot distinguish east0 from west1.
    worlds = ("east0", "east1", "west0", "west1")
    queries = ("region", "east", "west")
    rows = []
    for w in worlds:
        answers = {"region": w[:-1], "east": "0", "west": "1"}
        answers[w[:-1]] = w[-1]
        for n in range(3):
            for path in product(queries, repeat=n):
                for action in ACTIONS:
                    rows.append(
                        Observation(
                            w,
                            path,
                            tuple(answers[q] for q in path),
                            action,
                            (action == "accept") == w.endswith("1"),
                        )
                    )
    for pair in product(queries, repeat=2):
        answers_by_action = [
            {
                r.replies
                for r in rows
                if r.queries == pair and r.action == a and r.passed
            }
            for a in ACTIONS
        ]
        assert answers_by_action[0] & answers_by_action[1]
    policy = solve(
        rows, worlds=worlds, queries=queries, actions=ACTIONS, horizon=2
    ).policy
    assert policy and policy.depth == 2 and policy.choice == "region"
    assert policy.branches["east"].choice == "east"
    assert policy.branches["west"].choice == "west"


def test_queries_can_change_outcome_without_changing_information() -> None:
    rows = [
        Observation("w", ("poll",) * n, ("unknown",) * n, a, n == 2 and a == "retry")
        for a, n in product(ACTIONS, range(3))
    ]
    best = solve(
        rows, worlds=("w",), queries=("poll",), actions=ACTIONS, horizon=2
    ).policy
    assert best and best.depth == 2
    with pytest.raises(ValueError, match="missing evidence"):
        solve(rows[1:], worlds=("w",), queries=("poll",), actions=ACTIONS, horizon=2)
    for extra, reason in [
        (Observation("w", ("poll",), ("found",), "accept", False), "response"),
        (Observation("w", (), (), "accept", True), "outcome"),
    ]:
        with pytest.raises(ValueError, match=reason):
            solve(
                rows + [extra],
                worlds=("w",),
                queries=("poll",),
                actions=ACTIONS,
                horizon=2,
            )


def test_two_indistinguishable_histories() -> None:
    # Recovery sees identical messages before the terminal decision.
    for action, credits in [("accept", ["0", "1"]), ("retry", ["1", "2"])]:
        trials = [
            experiment(WORLDS[w], fixed(("status", "status"), action))
            for w in ("aborted", "two_misses")
        ]
        assert trials[0].history[0].killed
        assert [a.events for a in trials[0].history] == [
            a.events for a in trials[1].history
        ]
        assert [t.checks[0].observed for t in trials] == credits


def test_checked_in_study() -> None:
    data = json.loads(EVIDENCE.read_text())
    assert data["source"] == digest(SCRIPT)
    verify(data)
    for decision in data["decisions"]:
        worlds = tuple(decision["worlds"])
        rows = [
            Observation(
                r["world"],
                tuple(r["queries"]),
                tuple(r["replies"]),
                r["action"],
                r["passed"],
            )
            for r in data["observations"]
            if r["world"] in worlds
        ]
        result = solve(
            rows,
            worlds=worlds,
            queries=QUERIES,
            actions=ACTIONS,
            horizon=decision["horizon"],
        )
        assert result.conflict == tuple(decision["conflict"])
        assert (asdict(result.policy) if result.policy else None) == decision["policy"]
    data["decisions"][-1]["policy"] = {"choice": "retry", "branches": {}}
    with pytest.raises(ValueError, match="unsafe"):
        verify(data)
