"""Serial wall-clock benchmark. Run from the project root."""

import json
import platform
import sqlite3
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from crashmatrix import Config, explore
from crashmatrix.artifacts import capture
from crashmatrix.replay import minimize, replay


def measure() -> dict[str, float]:
    script = Path("recovery.py")
    start = perf_counter()
    for _ in range(5):
        subprocess.run([sys.executable, "-c", "import crashmatrix.worker"], check=True)
    result = {"process_import_ms": (perf_counter() - start) * 200}
    for depth in (1, 3):
        start = perf_counter()
        run = explore(script, Config(depth=depth))
        elapsed = perf_counter() - start
        result[f"depth{depth}_s"] = elapsed
        result[f"depth{depth}_trials_per_s"] = len(run.trials) / elapsed
        result[f"depth{depth}_trials"] = len(run.trials)
    trial = next(t for t in run.trials if t.signature and len(t.faults) == 3)
    failure = capture(script, run.config, trial)
    start = perf_counter()
    for _ in range(3):
        replay(failure)
    result["replay_s"] = (perf_counter() - start) / 3
    result["successful_replays"] = 3
    start = perf_counter()
    reduced = minimize(failure)
    result["minimize_s"] = perf_counter() - start
    assert reduced.reduction and reduced.reduction.one_minimal
    result.update(
        original=len(trial.faults),
        reduced=len(reduced.trial.faults),
        executions=reduced.reduction.executions,
    )
    return result


if __name__ == "__main__":
    runs = [measure() for _ in range(3)]
    print(
        json.dumps(
            {
                "platform": platform.platform(),
                "python": sys.version,
                "sqlite": sqlite3.sqlite_version,
                "runs": runs,
                "median": {k: statistics.median(r[k] for r in runs) for k in runs[0]},
            },
            indent=2,
        )
    )
