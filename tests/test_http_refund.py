from pathlib import Path

from crashmatrix import Config, Fault, explore
from crashmatrix.artifacts import capture
from crashmatrix.replay import minimize, replay

SCRIPT = Path(__file__).resolve().parents[1] / "examples/http_refund.py"


def test_disconnect_and_restart() -> None:
    result = explore(SCRIPT, Config(depth=2, variant="lost"))
    assert len(result.trials) == 7 and not result.pending and not result.skipped
    control = result.trials[0].history[0]
    assert [e.detail for e in control.events if e.kind == "lookup"] == ["404", "200"]
    failures = [t for t in result.trials if t.signature]
    assert [t.faults for t in failures] == [
        [Fault("pending")],
        [Fault("dispatch"), Fault("pending")],
    ]
    first, recovery = failures[0].history
    assert first.killed and not recovery.killed
    assert [e.kind for e in first.events] == [
        "checkpoint",
        "commit",
        "transport",
        "client",
        "checkpoint",
    ]
    assert first.events[3].name == "RemoteDisconnected"
    assert [
        (e.kind, e.detail) for e in recovery.events if e.kind in {"lookup", "retry"}
    ] == [("lookup", "404"), ("retry", "First lookup missed")]
    assert [c.observed for c in failures[0].checks] == ["confirmed", "2", "1000"]
    reduced = minimize(capture(SCRIPT, result.config, failures[1]), SCRIPT)
    assert reduced.trial.faults == failures[0].faults
    assert replay(reduced, SCRIPT).signature == failures[0].signature


def test_provider_deduplicates_the_retry() -> None:
    result = explore(SCRIPT, Config(depth=2, variant="keyed"))
    assert len(result.trials) == 7 and not result.skipped and not result.pending
    assert all(not t.signature for t in result.trials)
    retry = next(t for t in result.trials if t.faults == [Fault("pending")])
    assert [e.kind for e in retry.history[-1].events] == [
        "recovery",
        "lookup",
        "retry",
        "dedup",
        "commit",
    ]


def test_clean_reply() -> None:
    result = explore(SCRIPT, Config(depth=2, variant="clean"))
    assert len(result.trials) == 3 and not result.skipped
    for t in result.trials:
        assert not t.signature
        assert [e.kind for e in t.history[-1].events] == [
            "checkpoint",
            "commit",
            "commit",
        ]
