"""Two independent requests with identical payment details."""

import os
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from crashmatrix import Invariant, record

REQUESTS = ("A", "B")
POLICY = os.getenv("CRASHMATRIX_VARIANT") or os.getenv("POLICY", "late")


def run(state: Path, mark: Callable[[str], None]) -> None:
    if POLICY not in {"late", "early", "payload", "intent"}:
        raise ValueError("unknown POLICY")
    with (
        closing(sqlite3.connect(state / "local.db")) as local,
        closing(sqlite3.connect(state / "provider.db")) as provider,
    ):
        local.execute("CREATE TABLE IF NOT EXISTS done (request TEXT PRIMARY KEY)")
        provider.execute(
            "CREATE TABLE IF NOT EXISTS refunds (request TEXT, cents INTEGER, token TEXT UNIQUE)"
        )
        for request in REQUESTS:
            if local.execute(
                "SELECT 1 FROM done WHERE request=?", (request,)
            ).fetchone():
                continue
            mark(f"{request} · accepted")
            if POLICY == "early":
                with local:
                    local.execute("INSERT INTO done VALUES (?)", (request,))
            mark(f"{request} · before provider")
            # SQLite permits repeated NULLs in a unique column (unkeyed calls).
            token = {"intent": request, "payload": "account-1/500"}.get(POLICY)
            with provider:
                provider.execute(
                    "INSERT INTO refunds VALUES (?, 500, ?) ON CONFLICT(token) DO NOTHING",
                    (request, token),
                )
                mark(f"{request} · inside transaction")
            record(
                "commit",
                f"Provider {request}",
                f"refund count={provider.execute('SELECT count(*) FROM refunds').fetchone()[0]}",
            )
            mark(f"{request} · provider committed")
            if POLICY != "early":
                with local:
                    local.execute("INSERT INTO done VALUES (?)", (request,))
            mark(f"{request} · local record present")


def check(state: Path) -> list[Invariant]:
    with closing(sqlite3.connect(state / "provider.db")) as provider:
        actual = Counter(provider.execute("SELECT request, cents FROM refunds"))
    expected = Counter((request, 500) for request in REQUESTS)
    return [
        Invariant(
            f"Refund {key[0]} at {key[1]} cents", str(expected[key]), str(actual[key])
        )
        for key in sorted(actual.keys() | expected.keys())
    ]
