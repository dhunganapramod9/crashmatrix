"""Strict, versioned JSON. Scenario code is never embedded or imported here."""

import hashlib
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .model import (
    SCHEMA,
    VERSION,
    Attempt,
    Config,
    Divergence,
    Event,
    Failure,
    Fault,
    Invariant,
    Reduction,
    Trial,
)


def digest(script: Path) -> str:
    return hashlib.sha256(script.read_bytes()).hexdigest()


def capture(script: Path, config: Config, trial: Trial) -> Failure:
    return Failure(script.name, digest(script), config, trial, trial.signature)


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=path.parent, delete=False, mode="w", encoding="utf8"
    ) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(content)
            tmp.close()
            os.link(name, path)
        finally:
            name.unlink(missing_ok=True)


def save(path: Path, failure: Failure) -> None:
    write(path, json.dumps(asdict(failure), indent=2) + "\n")


def _strings(*values: object) -> None:
    if not all(isinstance(v, str) for v in values):
        raise ValueError("expected string fields")


def _faults(items: list[dict[str, Any]]) -> list[Fault]:
    return [Fault(**item) for item in items]


def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def load(path: Path) -> Failure:
    try:
        raw = json.loads(path.read_bytes(), object_pairs_hook=_object)
        if (
            type(raw["schema"]) is not int
            or raw["schema"] != SCHEMA
            or raw["framework"] != VERSION
        ):
            raise ValueError("unsupported schema or framework")
        config = Config(**raw["config"])
        data = raw["trial"]
        history = []
        for entry in data["history"]:
            events = [Event(**e) for e in entry["events"]]
            for e in events:
                _strings(e.name, e.detail, e.kind)
                if not e.name or not e.kind:
                    raise ValueError("empty event")
            ms = entry["elapsed_ms"]
            if (
                type(ms) is not float
                or not 0 <= ms < float("inf")
                or type(entry["killed"]) is not bool
            ):
                raise ValueError("invalid attempt")
            history.append(Attempt(events, entry["killed"], ms))
        checks = [Invariant(**c) for c in data["checks"]]
        for check in checks:
            _strings(check.name, check.expected, check.observed)
            if not check.name:
                raise ValueError("empty invariant name")
        trial = Trial(_faults(data["faults"]), history, checks)
        if (
            len(trial.faults) > config.depth
            or len(history) != len(trial.faults) + 1
            or history[-1].killed
        ):
            raise ValueError("invalid history length or termination")
        for fault, a in zip(trial.faults, history[:-1], strict=True):
            if (
                not a.killed
                or not a.events
                or a.events[-1].kind != "checkpoint"
                or a.points()[-1] != fault
            ):
                raise ValueError("fault and history disagree")
        if not trial.signature or trial.signature != raw["signature"]:
            raise ValueError("failure signature mismatch")
        _strings(raw["scenario"], raw["sha256"])
        if (
            Path(raw["scenario"]).name != raw["scenario"]
            or not raw["scenario"].endswith(".py")
            or "\0" in raw["scenario"]
            or len(raw["sha256"]) != 64
            or len(bytes.fromhex(raw["sha256"])) != 32
        ):
            raise ValueError("invalid scenario identifier")
        r = raw["reduction"]
        reduction = None
        if r is not None:
            reduction = Reduction(**{**r, "original": _faults(r["original"])})
            if type(reduction.one_minimal) is not bool or any(
                type(x) is not int or x < 0
                for x in (
                    reduction.executions,
                    reduction.cache_hits,
                    reduction.unreachable,
                )
            ):
                raise ValueError("invalid reduction")
            original = iter(reduction.original)
            if len(reduction.original) > config.depth or any(
                f not in original for f in trial.faults
            ):
                raise ValueError("reduced faults must be a subsequence")
        result = Failure(
            raw["scenario"], raw["sha256"], config, trial, trial.signature, reduction
        )
        if asdict(result) != raw:
            raise ValueError("unexpected fields or missing metadata")
        return result
    except (
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
        ValueError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise ValueError(f"invalid artifact {path}: {exc}") from exc


def resolve(failure: Failure, script: Path | None) -> Path:
    path = script or Path(failure.scenario)
    if digest(path) != failure.sha256:
        raise Divergence("scenario source changed. Use assert_fixed to test a revision")
    return path
