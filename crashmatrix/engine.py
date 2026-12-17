"""Real process supervision and fresh-state schedule execution."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .model import Attempt, Config, Event, Fault, Invariant, Trial, Unreachable


def _invoke(
    script: Path, state: Path, index: int, config: Config, target: Fault | None
) -> tuple[Any, float]:
    root = state.parent
    result = root / "result"
    result.unlink(missing_ok=True)
    env = dict(os.environ, PYTHONHASHSEED=str(config.seed % 2**32))
    # Match the supervisor's package even when invoked outside a source checkout.
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(Path(__file__).resolve().parents[1]), env.get("PYTHONPATH")))
    )
    env["CRASHMATRIX_VARIANT"] = config.variant
    cmd = [
        sys.executable,
        "-m",
        "crashmatrix.worker",
        str(script),
        str(state),
        str(index),
        str(config.seed),
        json.dumps(asdict(target)) if target else "",
    ]
    start = time.monotonic()
    with (
        (root / "stderr").open("w+b") as log,
        subprocess.Popen(
            cmd,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=log,
        ) as proc,
    ):
        try:
            code = proc.wait(timeout=config.timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(
                f"worker {index} timed out after {config.timeout}s"
            ) from exc
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if code not in (0, -signal.SIGKILL) or not result.exists():
            log.seek(max(0, log.tell() - 3000))
            raise RuntimeError(
                f"worker {index} exited {code} without valid result: {log.read().decode(errors='replace')}"
            )
    data = json.loads(result.read_text())
    killed = index >= 0 and data["killed"]
    if (code == -signal.SIGKILL) != killed or (killed and target is None):
        raise RuntimeError(f"worker {index} unexpected termination")
    return data, round((time.monotonic() - start) * 1000, 3)


def execute(script: Path, faults: list[Fault], config: Config) -> Trial:
    if len(faults) > min(config.depth, config.restarts):
        raise ValueError("schedule exceeds depth or restart limit")
    script = script.resolve(strict=True)
    if script.suffix != ".py" or not script.is_file():
        raise ValueError("scenario must be a Python file")
    with tempfile.TemporaryDirectory(prefix="crashmatrix-") as tmp:
        state = Path(tmp) / "state"
        state.mkdir()
        history = []
        for index, target in enumerate([*faults, None]):
            data, elapsed = _invoke(script, state, index, config, target)
            attempt = Attempt(
                [Event(**e) for e in data["events"]], data["killed"], elapsed
            )
            if target and not attempt.killed:
                raise Unreachable(f"worker {index} did not reach {target}")
            history.append(attempt)
        checks, _ = _invoke(script, state, -1, config, None)
        return Trial(faults, history, [Invariant(**c) for c in checks])
