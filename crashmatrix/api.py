from collections.abc import Callable
from contextvars import ContextVar

from .model import Event

_sink: ContextVar[Callable[[Event], None]] = ContextVar("crashmatrix_sink")


def record(kind: str, name: str, detail: str = "") -> None:
    """Record an observation. Only checkpoint() creates a fault site."""
    if kind == "checkpoint":
        raise ValueError("use checkpoint() for fault sites")
    _emit(Event(kind, name, detail))


def _emit(event: Event) -> None:
    if (
        not all(isinstance(s, str) for s in (event.kind, event.name, event.detail))
        or not event.kind
        or not event.name
    ):
        raise ValueError("event requires a kind, name and string detail")
    callback = _sink.get(None)
    if callback is not None:
        callback(event)


def checkpoint(name: str) -> None:
    _emit(Event("checkpoint", name))
