import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

from crashmatrix import Config, Fault, assert_fixed, explore
from crashmatrix.artifacts import capture, load, save
from crashmatrix.engine import execute
from crashmatrix.model import Divergence, Unreachable
from crashmatrix.replay import minimize, replay
from crashmatrix.report import render

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / "evidence/minimized.json"
SCENARIO = ROOT / "recovery.py"


def example(tmp_path: Path, body: str) -> Path:
    script = tmp_path / "job.py"
    script.write_text("from crashmatrix import checkpoint, Invariant\n" + body)
    return script


def test_multicrash() -> None:
    result = explore(SCENARIO, Config(depth=2))
    assert not result.pending and not result.skipped
    assert len(result.trials) == 6
    assert [t.faults for t in result.trials if t.signature] == [
        [Fault("credited"), Fault("reconciled")]
    ]
    assert result.trials[-1].signature == load(SAVED).signature
    assert (
        result.trials[-1].history[2].events[0].detail
        == "payments=1, pending=False, done=False"
    )


def test_shrink(tmp_path: Path) -> None:
    original = load(ROOT / "evidence/failure-002.json")
    reduced = minimize(original, SCENARIO)
    assert reduced.reduction and reduced.reduction.one_minimal
    assert reduced.reduction.unreachable == 2
    assert reduced.trial.faults == load(SAVED).trial.faults
    assert reduced.signature == original.signature
    path = tmp_path / "failure.json"
    save(path, reduced)
    assert replay(load(path), SCENARIO).signature == original.signature
    with pytest.raises(FileExistsError):
        save(path, reduced)
    assert len(list(tmp_path.iterdir())) == 1
    limited = minimize(original, SCENARIO, budget=2)
    assert limited.reduction and not limited.reduction.one_minimal
    assert limited.reduction.executions == 2
    with pytest.raises(ValueError):
        minimize(original, SCENARIO, budget=1)


def test_fixed() -> None:
    with pytest.raises(AssertionError, match="RefundCount"):
        assert_fixed(SAVED, SCENARIO)
    assert_fixed(SAVED, ROOT / "examples/fixed.py")


def test_seed_occurrence_and_budget(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """def setup(state,seed):
    (state/"seed").write_text(str(seed))
def run(state):
    for _ in range(4): checkpoint("send")
def recover(state):
    checkpoint("resume")
def check(state):
    return [Invariant("seed","42",(state/"seed").read_text())]
""",
    )
    config = Config(depth=3, strategy="random", seed=42, budget=4)
    a, b = explore(script, config), explore(script, config)
    assert a.pending and a.data()["budget_exhausted"]
    assert [t.faults for t in a.trials] == [t.faults for t in b.trials]
    assert len({tuple(t.faults) for t in a.trials}) == 4
    assert not any(t.signature for t in a.trials)
    run = explore(script, Config(seed=42, occurrence=3))
    assert run.trials[-1].faults == [Fault("send", 3)]
    with pytest.raises(ValueError, match="no matching"):
        explore(script, Config(seed=42, occurrence=5))
    with pytest.raises(Unreachable):
        execute(script, [Fault("absent")], config)


def test_lost_reply() -> None:
    trial = explore(ROOT / "examples/lost_reply.py", Config(depth=0)).trials[0]
    assert trial.signature and trial.checks[0].observed == "2"
    assert not trial.faults and len(trial.history) == 1
    assert [e.kind for e in trial.history[0].events] == [
        "commit",
        "transport",
        "commit",
    ]


def test_flaky_and_distinct_signatures(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """def run(state):
    (state/"restarted").touch() if (state/"seen").exists() else (state/"seen").touch()
    checkpoint("x")
def check(state):
    if (state/"restarted").exists(): return ["duplicate"]
    return ["lost"]
""",
    )
    config = Config()
    original = capture(script, config, execute(script, [Fault("x")], config))
    assert minimize(original, script).trial.faults == [Fault("x")]
    script.write_text(
        script.read_text().replace('return ["lost"]', "return [str(state)]")
    )
    fresh = capture(script, config, execute(script, [Fault("x")], config))
    with pytest.raises(Divergence, match="inconsistent"):
        minimize(fresh, script)
    with pytest.raises(Divergence, match="source"):
        replay(original, script)
    flaky = capture(script, config, execute(script, [], config))
    with pytest.raises(Divergence, match="events or checks"):
        replay(flaky, script)


def test_corruption_and_html(tmp_path: Path) -> None:
    failure = load(SAVED)
    path = tmp_path / "bad.json"
    for data in (
        "{",
        "[]",
        "null",
        json.dumps({**asdict(failure), "signature": "bad"}),
        json.dumps({**asdict(failure), "schema": 2}),
    ):
        path.write_text(data)
        with pytest.raises(ValueError, match="invalid artifact"):
            load(path)
    script = example(
        tmp_path,
        """def run(state): checkpoint("<img>")
def check(state): return ["<script>alert(1)</script>"]
""",
    )
    html = render(
        capture(script, Config(), execute(script, [], Config())), Path("<bad>")
    )
    assert (
        "<script>" not in html
        and "&lt;script&gt;" in html
        and "&lt;img&gt;" in html
        and "&lt;bad&gt;" in html
    )


def test_timeout_and_cleanup(tmp_path: Path) -> None:
    marker = tmp_path / "pid"
    script = example(
        tmp_path,
        f"""import os,time
from pathlib import Path
def run(state):
    Path({str(marker)!r}).write_text(str(os.getpid())+" "+str(state))
    while True: time.sleep(1)
""",
    )
    with pytest.raises(RuntimeError, match="timed out"):
        execute(script, [], Config(timeout=2))
    pid, path = marker.read_text().split(" ", 1)
    assert not Path(path).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid), 0)


def test_restart_limit(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """def run(state): checkpoint("retry")
def check(state): return []
""",
    )
    c = Config(depth=2, restarts=2)
    assert len(explore(script, c).trials) == 3
    with pytest.raises(ValueError):
        execute(script, [Fault("retry")] * 3, c)
    for code in (
        "raise ImportError('missing')",
        "def run(state): raise SystemExit(0)",
        "def run(state): __import__('os')._exit(7)",
    ):
        with pytest.raises(RuntimeError, match="exited"):
            execute(example(tmp_path, code), [], c)


def test_cli(tmp_path: Path) -> None:
    def cli(expected: int, *args: object) -> dict[str, object]:
        p = subprocess.run(
            [sys.executable, "-m", "crashmatrix", *map(str, args), "--json"],
            text=True,
            capture_output=True,
        )
        assert p.returncode == expected, (p.stderr, p.stdout)
        data: dict[str, object] = json.loads(p.stdout)
        assert data["exit"] == expected
        return data

    cli(2, "test", SCENARIO, "--depth", "-1")
    cli(2, "test", SCENARIO, "--timeout", "nan")
    cli(2, "test", SCENARIO, "--restarts", 0)
    cli(3, "test", example(tmp_path, "raise RuntimeError('oops')"))
    assert cli(4, "test", SCENARIO, "--budget", 1)["pending"] == 2
    cli(0, "test", SCENARIO, "--strategy", "single")
    cli(1, "test", ROOT / "examples/lost_reply.py", "--out", tmp_path)
    cli(
        1,
        "replay",
        tmp_path / "failure.json",
        "--scenario",
        ROOT / "examples/lost_reply.py",
    )
    cli(5, "replay", SAVED, "--scenario", ROOT / "examples/fixed.py")
    cli(4, "minimize", SAVED, "--budget", 2, "-o", tmp_path / "reduced.json")
    cli(0, "report", SAVED, "-o", tmp_path / "trace.html")
    assert "SIGKILL" in (tmp_path / "trace.html").read_text()


def test_unreachable_replay_and_skipped(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """from pathlib import Path
def run(state):
    flag=Path(__file__).with_suffix(".flag")
    if not flag.exists():
        flag.touch()
        checkpoint("rare")
def check(state): return ["failure"]
""",
    )
    config = Config()
    f = capture(script, config, execute(script, [Fault("rare")], config))
    with pytest.raises(Divergence, match="did not reach"):
        replay(f, script)
    script.with_suffix(".flag").unlink()
    script.write_text(script.read_text().replace('["failure"]', "[]"))
    summary = explore(script, config)
    assert summary.skipped == [[Fault("rare")]]
    assert summary.data()["executed"] == 2


def test_repeated_fault_cache(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """def run(state):
    with (state/"n").open("a") as f: f.write("x")
    checkpoint("retry")
def check(state):
    return ["retries exhausted"] if len((state/"n").read_text())>=4 else []
""",
    )
    config = Config(depth=3)
    trial = execute(script, [Fault("retry")] * 3, config)
    reduced = minimize(capture(script, config, trial), script)
    assert reduced.reduction and reduced.reduction.cache_hits >= 2
    assert reduced.reduction.one_minimal and reduced.trial.faults == trial.faults


def test_invalid_history(tmp_path: Path) -> None:
    bad = tmp_path / "tampered.json"
    for before, after in [
        ('"killed": true', '"killed": false'),
        ('"occurrence": 1', '"occurrence": 0'),
        ('"scenario": "recovery.py"', '"scenario": "../recovery.py"'),
        ('"one_minimal": true', '"one_minimal": 1'),
        ('"schema": 1', '"schema": 1, "schema": 1'),
        ('"kind": "state"', '"kind": []'),
        ('"setup":', '"unknown":'),
    ]:
        bad.write_text(SAVED.read_text().replace(before, after, 1))
        with pytest.raises(ValueError):
            load(bad)


def test_verifier_cannot_disappear(tmp_path: Path) -> None:
    script = example(
        tmp_path,
        """def run(state):
    checkpoint("credited")
    checkpoint("reconciled")
def check(state): return []
""",
    )
    with pytest.raises(AssertionError, match="missing or changed"):
        assert_fixed(SAVED, script)
