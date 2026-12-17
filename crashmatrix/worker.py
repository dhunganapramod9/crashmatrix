"""One short-lived interpreter per attempt or verification."""

import inspect
import json
import os
import random
import signal
import sys
from dataclasses import asdict
from pathlib import Path
from types import ModuleType

from .api import _sink, checkpoint
from .model import Event, Fault, Invariant


def main(
    script: Path, state: Path, index: int, seed: int, target: Fault | None
) -> None:
    random.seed(seed)
    sys.path.insert(0, str(script.parent))
    module = ModuleType("scenario")
    module.__file__ = str(script)
    sys.modules["scenario"] = module
    exec(compile(script.read_bytes(), str(script), "exec"), module.__dict__)
    output = state.parent / "result"
    if index < 0:
        results = module.check(state)
        if not isinstance(results, list):
            raise TypeError(
                "check(state) must return a list of Invariant or error strings"
            )
        checks = []
        for item in results:
            if isinstance(item, str):
                item = Invariant("legacy check", "", item or "unspecified error")
            if (
                not isinstance(item, Invariant)
                or not item.name
                or not all(
                    isinstance(x, str)
                    for x in (item.name, item.expected, item.observed)
                )
            ):
                raise TypeError(
                    "expected Invariant(name, expected, observed) with string fields"
                )
            checks.append(asdict(item))
        output.write_text(json.dumps(checks))
        return

    events: list[Event] = []
    hits = 0

    def finish(killed: bool) -> None:
        output.write_text(
            json.dumps({"killed": killed, "events": [asdict(e) for e in events]})
        )

    def observe(e: Event) -> None:
        nonlocal hits
        if len(events) >= 10000:
            raise RuntimeError("attempt exceeded 10000 events")
        events.append(e)
        if target and e.kind == "checkpoint" and e.name == target.name:
            hits += 1
            if hits == target.occurrence:
                finish(True)
                os.kill(os.getpid(), signal.SIGKILL)

    if index == 0 and hasattr(module, "setup"):
        module.setup(state, seed)
    fn = module.recover if index and hasattr(module, "recover") else module.run
    token = _sink.set(observe)
    try:
        if len(inspect.signature(fn).parameters) == 2:
            fn(state, checkpoint)
        else:
            fn(state)
    finally:
        _sink.reset(token)
    finish(False)


if __name__ == "__main__":
    script, state, index, seed, target = sys.argv[1:]
    main(
        Path(script),
        Path(state),
        int(index),
        int(seed),
        Fault(**json.loads(target)) if target else None,
    )
