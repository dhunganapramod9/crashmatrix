"""Preserve pending receipts until completion and deduplicate at the provider."""

import sqlite3
from contextlib import closing
from pathlib import Path

from crashmatrix import Invariant, checkpoint, record


def setup(state: Path, seed: int) -> None:
    with closing(sqlite3.connect(state / "ledger.db")) as db:
        db.execute("CREATE TABLE refunds (request TEXT PRIMARY KEY, cents INTEGER)")


def run(state: Path) -> None:
    receipt = state / "pending"
    done = state / "done"
    with closing(sqlite3.connect(state / "ledger.db")) as db:
        count = db.execute("SELECT count(*) FROM refunds").fetchone()[0]
        record(
            "state",
            "Refund R17",
            f"payments={count}, pending={receipt.exists()}, done={done.exists()}",
        )
        if done.exists():
            return
        if receipt.exists():
            if not count:
                raise RuntimeError("receipt without provider credit")
            record("recovery", "Provider confirmed R17")
            checkpoint("reconciled")
        else:
            checkpoint("dispatch")
            with db:
                db.execute(
                    "INSERT INTO refunds VALUES ('R17',500) ON CONFLICT(request) DO NOTHING"
                )
            record("commit", "Refund R17", "500 cents credited")
            receipt.write_text("R17")
            checkpoint("credited")
        done.touch()
        receipt.unlink(missing_ok=True)
        record("commit", "Local completion", "R17")


def check(state: Path) -> list[Invariant]:
    with closing(sqlite3.connect(state / "ledger.db")) as db:
        rows = db.execute("SELECT cents FROM refunds WHERE request='R17'").fetchall()
    return [
        Invariant(
            "ExactlyOneRefund R17", "500 cents", f"{sum(r[0] for r in rows)} cents"
        ),
        Invariant("RefundCount R17", "1", str(len(rows))),
    ]
