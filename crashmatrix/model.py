"""Value objects shared by exploration, replay and reporting."""

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field

VERSION = "0.2.0"
SCHEMA = 1


class Divergence(ValueError):
    """A recorded path or result changed."""


class Unreachable(RuntimeError):
    """A worker completed without visiting its target."""


@dataclass(frozen=True)
class Config:
    depth: int = 1
    restarts: int = 8
    timeout: float = 10.0
    budget: int = 100
    seed: int = 0
    strategy: str = "exhaustive"
    occurrence: int = 0
    variant: str = ""

    def __post_init__(self) -> None:
        for key in ("depth", "restarts", "budget", "seed", "occurrence"):
            n = getattr(self, key)
            if type(n) is not int or n < 0:
                raise ValueError(f"{key} must be a nonnegative integer")
        if not self.budget or self.depth > self.restarts or self.restarts > 100:
            raise ValueError("require budget >= 1 and depth <= restarts <= 100")
        if (
            type(self.timeout) not in (int, float)
            or not 0 < self.timeout <= 86400
            or not math.isfinite(self.timeout)
        ):
            raise ValueError("timeout must be in (0, 86400] seconds")
        if self.strategy not in ("single", "random", "exhaustive") or (
            self.strategy == "single" and self.depth != 1
        ):
            raise ValueError(
                "single requires depth 1, otherwise use random or exhaustive"
            )
        if not isinstance(self.variant, str) or "\0" in self.variant:
            raise ValueError("invalid variant")


@dataclass(frozen=True)
class Fault:
    name: str
    occurrence: int = 1

    def __post_init__(self) -> None:
        if (
            not self.name
            or not isinstance(self.name, str)
            or type(self.occurrence) is not int
            or self.occurrence < 1
        ):
            raise ValueError("expected a named checkpoint and positive occurrence")


@dataclass(frozen=True)
class Event:
    kind: str
    name: str
    detail: str = ""


@dataclass(frozen=True)
class Invariant:
    name: str
    expected: str
    observed: str

    @property
    def failed(self) -> bool:
        return self.expected != self.observed

    def __str__(self) -> str:
        return f"{self.name} expected {self.expected}, found {self.observed}"


@dataclass
class Attempt:
    events: list[Event]
    killed: bool
    elapsed_ms: float

    def points(self) -> list[Fault]:
        counts: dict[str, int] = {}
        points = []
        for e in self.events:
            if e.kind == "checkpoint":
                counts[e.name] = counts.get(e.name, 0) + 1
                points.append(Fault(e.name, counts[e.name]))
        return points


@dataclass
class Trial:
    faults: list[Fault]
    history: list[Attempt]
    checks: list[Invariant]

    @property
    def signature(self) -> str:
        failures = sorted(
            (c.name, c.expected, c.observed) for c in self.checks if c.failed
        )
        return (
            hashlib.sha256(json.dumps(failures).encode()).hexdigest()
            if failures
            else ""
        )

    def observations(self) -> tuple[object, ...]:
        return ([(a.events, a.killed) for a in self.history], self.checks)


@dataclass
class Reduction:
    original: list[Fault]
    executions: int
    cache_hits: int
    unreachable: int
    one_minimal: bool


@dataclass
class Failure:
    scenario: str
    sha256: str
    config: Config
    trial: Trial
    signature: str
    reduction: Reduction | None = None
    schema: int = SCHEMA
    framework: str = VERSION
    setup: str = "empty directory + optional setup(state, seed)"


@dataclass
class Summary:
    config: Config
    trials: list[Trial] = field(default_factory=list)
    skipped: list[list[Fault]] = field(default_factory=list)
    pending: int = 0
    artifacts: list[str] = field(default_factory=list)

    def data(self) -> dict[str, object]:
        seen = {
            (i, p.name, p.occurrence)
            for t in self.trials
            for i, a in enumerate(t.history)
            for p in a.points()
        }
        return {
            **asdict(self),
            "control_failed": bool(self.trials and self.trials[0].signature),
            "executed": len(self.trials) + len(self.skipped),
            "reachable": len(self.trials),
            "signatures": sorted({t.signature for t in self.trials if t.signature}),
            "coverage": sorted(seen),
            "budget_exhausted": bool(self.pending),
        }
