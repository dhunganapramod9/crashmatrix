import json
import subprocess
import sys
from dataclasses import asdict
from itertools import combinations, product
from pathlib import Path
from typing import Any

import pytest

from crashmatrix.contracts import Blocker, diagnose
from examples.contracts import WORLDS, observe, provider_history
from examples.verify_ambiguity import trees

STUDY = Path(__file__).resolve().parents[1] / "evidence/contracts.json"


def test_matched_provider_trials() -> None:
    result = diagnose(STUDY)
    assert not result.feasible
    assert result.minimal == [("bounded-status",), ("retain-key",)]
    assert diagnose(STUDY, reads=1).minimal == [("retain-key",)]
    assert diagnose(STUDY, reads=0).minimal == [("retain-key",)]
    for config in result.assessments:
        if config.enabled not in result.minimal:
            continue
        assert config.policy
        for world in WORLDS:
            replies, action, count = observe(
                provider_history(world, config.enabled), config.policy
            )
            assert count == "1"
            node = config.policy
            for reply in replies:
                node = node.branches[reply]
            assert node.choice == action and not node.branches


def check_proof(
    node: Blocker,
    path: tuple[str, ...],
    rows: dict[tuple[str, tuple[str, ...], str], dict[str, Any]],
    depth: int,
) -> None:
    assert node.worlds
    assert set(node.failures) == {"retry", "accept"}
    for action, (world, observed) in node.failures.items():
        assert world in node.worlds
        assert rows[world, path, action]["observed"] == observed != "1"
    assert set(node.replies) == ({"receipt", "status"} if depth else set())
    for query, (answer, child) in node.replies.items():
        prefix = (*path, query)
        assert child.worlds == tuple(
            w for w in node.worlds if rows[w, prefix, "accept"]["replies"][-1] == answer
        )
        check_proof(child, prefix, rows, depth - 1)


def winners(
    tree: dict[str, Any],
    study: dict[str, Any],
    rows: dict[tuple[str, tuple[str, ...], str], dict[str, Any]],
) -> set[str]:
    success = set()
    for world in study["worlds"]:
        path: tuple[str, ...] = ()
        node = tree
        while node["branches"]:
            path += (node["choice"],)
            reply = rows[world, path, "accept"]["replies"][-1]
            node = node["branches"][reply]
        if rows[world, path, node["choice"]]["observed"] == study["expected"]:
            success.add(world)
    return success


def test_independent_exhaustive_check() -> None:
    study = json.loads(STUDY.read_text())
    for horizon in range(3):
        result = diagnose(STUDY, reads=horizon)
        for assessment in result.assessments:
            variant = next(
                v
                for v in study["variants"]
                if tuple(sorted(v["enabled"])) == assessment.enabled
            )
            rows = {
                (r["world"], tuple(r["queries"]), r["action"]): r
                for r in variant["observations"]
            }

            masks = [winners(tree, study, rows) for tree in trees(horizon)]
            if assessment.policy:
                assert winners(asdict(assessment.policy), study, rows) == set(
                    study["worlds"]
                )
                if assessment.policy.depth:
                    assert all(
                        winners(t, study, rows) != set(study["worlds"])
                        for t in trees(assessment.policy.depth - 1)
                    )
            else:
                proof = assessment.blocker
                assert proof
                check_proof(proof, (), rows, horizon)
                assert not any(set(proof.worlds) <= m for m in masks)
                for subset in combinations(study["worlds"], len(proof.worlds) - 1):
                    assert any(set(subset) <= m for m in masks)


def test_complementary_and_nonmonotone(tmp_path: Path) -> None:
    # A works alone, B and C must be combined. All three together regress.
    study = json.loads(STUDY.read_text())
    names = ("A", "B", "C")
    study.update(contracts={c: c for c in names}, horizon=0, variants=[])
    for size in range(4):
        for enabled in combinations(names, size):
            wins = enabled in [("A",), ("B", "C")]
            rows = [
                dict(
                    world=w,
                    queries=[],
                    replies=[],
                    action=a,
                    observed="1" if wins else "0",
                )
                for w, a in product(study["worlds"], study["actions"])
            ]
            study["variants"].append(dict(enabled=enabled, observations=rows))
    path = tmp_path / "test.json"
    path.write_text(json.dumps(study))
    result = diagnose(path)
    assert result.minimal == [("A",), ("B", "C")]
    assert not result.assessments[-1].policy
    study["variants"] = [study["variants"][0]]
    study["contracts"] = {}
    path.write_text(json.dumps(study))
    assert diagnose(path).minimal == []
    for row in study["variants"][0]["observations"]:
        row["observed"] = "1"
    path.write_text(json.dumps(study))
    assert diagnose(path).minimal == [()]


def test_guardrails(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    study = json.loads(STUDY.read_text())
    rows = study["variants"][-1]["observations"]
    last = rows.pop()
    path.write_text(json.dumps(study))
    with pytest.raises(ValueError, match="missing evidence"):
        diagnose(path, reads=0)
    rows.extend([last, last])
    path.write_text(json.dumps(study))
    with pytest.raises(ValueError, match="repeated observation"):
        diagnose(path)
    rows.pop()
    last["replies"][0] = "contradiction"
    path.write_text(json.dumps(study))
    with pytest.raises(ValueError, match="inconsistent response"):
        diagnose(path)
    study["variants"].pop()
    path.write_text(json.dumps(study))
    with pytest.raises(ValueError, match="missing contract combinations"):
        diagnose(path)


def test_cli() -> None:
    for extra, status in [([], 1), (["--reads", "3"], 2), (["--budget", "1"], 4)]:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "crashmatrix",
                "diagnose",
                str(STUDY),
                "--json",
                *extra,
            ],
            text=True,
            capture_output=True,
        )
        assert proc.returncode == status, proc.stderr
        data = json.loads(proc.stdout)
        assert data["exit"] == status
        if status == 1:
            assert data["assessments"][0]["blocker"]["failures"] == {
                "accept": ["aborted", "0"],
                "retry": ["lagged", "2"],
            }
        else:
            assert "error" in data and "minimal" not in data


def test_queries_can_have_different_blocking_histories(tmp_path: Path) -> None:
    # Each pair can be handled with one read, but no first read works for all three.
    study = json.loads(STUDY.read_text())
    baseline = study["variants"][0]
    study.update(contracts={}, variants=[baseline], horizon=1)
    rows = [r for r in baseline["observations"] if len(r["queries"]) <= 1]
    baseline["observations"] = rows
    for row in rows:
        if row["queries"] == ["receipt"] and row["world"] == "lagged":
            row["replies"] = ["found"]
    path = tmp_path / "split.json"
    path.write_text(json.dumps(study))
    proof = diagnose(path).assessments[0].blocker
    assert proof and proof.worlds == tuple(study["worlds"])
    assert proof.replies["status"][1].worlds == ("aborted", "lagged")
    assert proof.replies["receipt"][1].worlds == ("aborted", "visible")
    check_proof(
        proof, (), {(r["world"], tuple(r["queries"]), r["action"]): r for r in rows}, 1
    )
