import json
from pathlib import Path

from crashmatrix.contracts import diagnose
from examples.inflight import WORLDS, observe

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
STUDY = EVIDENCE / "inflight.json"


def test_previous_policy_can_pass_a_premature_audit() -> None:
    previous = diagnose(EVIDENCE / "contracts.json")
    policy = next(
        a.policy for a in previous.assessments if a.enabled == ("bounded-status",)
    )
    assert policy
    aborted = observe("aborted", (), policy)
    late = observe("after-recovery", (), policy)
    assert aborted.replies == late.replies == ("missing", "missing")
    assert aborted.action == late.action == "retry"
    assert aborted.settled == aborted.at_return == late.at_return == ("retry",)
    assert late.settled == ("retry", "original")
    # Each one-sided check loses in the opposite serialization order.
    assert observe("after-recovery", ("retry-check",), policy).settled == (
        "retry",
        "original",
    )
    assert observe("before-retry", ("original-check",), policy).settled == (
        "original",
        "retry",
    )


def test_minimal_contracts_on_fresh_provider() -> None:
    result = diagnose(STUDY)
    assert not result.feasible
    keys = ("original-check", "retry-check")
    assert result.minimal == [("join",), keys]
    assert diagnose(STUDY, reads=0).minimal == [keys]
    assert diagnose(STUDY, reads=1).minimal == result.minimal
    for assessment in result.assessments:
        enabled = assessment.enabled
        if enabled not in result.minimal:
            continue
        policy = assessment.policy
        assert policy and policy.depth == int(enabled == ("join",))
        for world in WORLDS:
            outcome = observe(world, enabled, policy)
            assert len(outcome.settled) == 1
            if enabled == ("join",):
                assert outcome.action == ("retry" if world == "aborted" else "accept")
            else:
                assert outcome.action == "retry"


def test_measurements_match_serial_order_oracle() -> None:
    # Derive outcomes from the order of the two atomic writes, independently
    # of the HTTP handler, SQLite ledger and solver.
    data = json.loads(STUDY.read_text())
    assert data["worlds"] == list(WORLDS)
    assert data["horizon"] == 2
    assert len(data["variants"]) == 8
    for variant in data["variants"]:
        enabled = variant["enabled"]
        assert len(variant["observations"]) == 30
        for row in variant["observations"]:
            world = row["world"]
            original = world != "aborted"
            depth = len(row["queries"])
            first_visible = (
                1
                if "join" in enabled
                else {"before-read-1": 1, "before-read-2": 2}.get(world, 3)
            )
            assert row["replies"] == [
                "found" if original and i >= first_visible else "missing"
                for i in range(1, depth + 1)
            ]
            if row["action"] == "accept":
                count = int(original)
            elif not original:
                count = 1
            else:
                original_first = world == "before-retry" or depth >= first_visible
                second_check = "retry-check" if original_first else "original-check"
                count = 1 if second_check in enabled else 2
            assert row["observed"] == str(count)
