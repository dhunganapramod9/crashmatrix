"""Simulate application retries after an ambiguous tool result. No process fault."""

import sqlite3
from contextlib import closing
from pathlib import Path

from crashmatrix import Invariant, record


def run(state: Path) -> None:
    with closing(sqlite3.connect(state / "tools.db")) as db:
        db.execute("CREATE TABLE tickets (request TEXT)")
        for attempt in (1, 2):
            try:
                with db:
                    db.execute("INSERT INTO tickets VALUES ('T42')")
                record("commit", "create_ticket T42", f"attempt {attempt}")
                if attempt == 1:
                    raise TimeoutError("response lost after commit")
                break
            except TimeoutError as exc:
                record("transport", str(exc), "client retries in the same process")


def check(state: Path) -> list[Invariant]:
    with closing(sqlite3.connect(state / "tools.db")) as db:
        count = db.execute(
            "SELECT count(*) FROM tickets WHERE request='T42'"
        ).fetchone()[0]
    return [Invariant("Tickets created for T42", "1", str(count))]
