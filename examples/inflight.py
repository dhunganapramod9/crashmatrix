"""Run a disconnected original POST across client death and recovery."""

import argparse
import json
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import asdict, dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from itertools import combinations, product
from pathlib import Path
from threading import Event, Thread

from crashmatrix import Config, Fault
from crashmatrix.artifacts import write
from crashmatrix.decision import Policy
from crashmatrix.engine import execute
from examples.ambiguity import ACTIONS, SCRIPT, fixed

HORIZON = 2
WORLDS = ("aborted", "after-recovery", "before-retry", "before-read-1", "before-read-2")
CONTRACTS = {
    "join": "Status waits for the original operation to settle before reading.",
    "retry-check": "The retry checks the retained key atomically with its effect.",
    "original-check": "The original rechecks the key atomically at commit.",
}


@dataclass(frozen=True)
class Outcome:
    replies: tuple[str, ...]
    action: str
    at_return: tuple[str, ...]
    settled: tuple[str, ...]


class Provider(HTTPServer):
    """The original runs independently. Only explicit barriers advance it."""

    def __init__(self, path: Path, world: str, enabled: tuple[str, ...]):
        if world not in WORLDS or not set(enabled) <= CONTRACTS.keys():
            raise ValueError("unknown schedule or contract")
        self.path = path
        self.world = world
        self.enabled = enabled
        self.posts = self.reads = 0
        self.release = Event()
        self.original: Thread | None = None
        self.error: Exception | None = None
        self.at_return: tuple[str, ...] | None = None
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE credits(actor TEXT, token TEXT)")
        super().__init__(("127.0.0.1", 0), Handler)

    def commit(self, actor: str) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if f"{actor}-check" in self.enabled:
                if db.execute("SELECT 1 FROM credits WHERE token='R17'").fetchone():
                    return
            db.execute("INSERT INTO credits VALUES (?, 'R17')", (actor,))

    def ledger(self) -> tuple[str, ...]:
        with closing(sqlite3.connect(self.path)) as db:
            return tuple(
                r[0] for r in db.execute("SELECT actor FROM credits ORDER BY rowid")
            )

    def pending(self) -> None:
        self.release.wait()
        try:
            self.commit("original")
        except Exception as exc:
            self.error = exc

    def settle(self) -> None:
        self.release.set()
        if self.original:
            self.original.join()
        if self.error:
            raise RuntimeError("original commit failed") from self.error


class Handler(BaseHTTPRequestHandler):
    server: Provider

    def reply(self, value: str) -> None:
        self.send_response_only(200)
        self.end_headers()
        self.wfile.write(value.encode())

    def do_POST(self) -> None:
        if self.path != "/charge" or self.headers.get("Idempotency-Key") != "R17":
            self.send_error(400)
            return
        server = self.server
        server.posts += 1
        if server.posts == 1:
            if server.world != "aborted":
                server.original = Thread(target=server.pending)
                server.original.start()
            self.close_connection = True
            return
        if server.world == "before-retry":
            server.settle()
        server.commit("retry")
        self.reply("confirmed")

    def do_GET(self) -> None:
        server = self.server
        if self.path == "/status":
            server.reads += 1
            if (
                "join" in server.enabled
                or server.world == f"before-read-{server.reads}"
            ):
                server.settle()
            self.reply("found" if server.ledger() else "missing")
        elif self.path == "/audit":
            # The verifier runs only after the recovery interpreter has exited.
            server.at_return = server.ledger()
            server.settle()
            self.reply(str(len(server.ledger())))
        else:
            self.send_error(404)


def observe(world: str, enabled: tuple[str, ...], policy: Policy) -> Outcome:
    with (
        tempfile.TemporaryDirectory() as tmp,
        Provider(Path(tmp) / "ledger.db", world, enabled) as server,
    ):
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            variant = json.dumps({"port": server.server_port, "plan": asdict(policy)})
            trial = execute(SCRIPT, [Fault("pending")], Config(variant=variant))
        finally:
            server.shutdown()
            thread.join()
            server.settle()
        initial, recovery = trial.history
        events = recovery.events
        action = events[-1].name
        replies = tuple(e.detail for e in events if e.kind == "read")
        ledger = server.ledger()
        if (
            not initial.killed
            or initial.events[0].name != "RemoteDisconnected"
            or events[0].name != "R17 unknown"
            or events[-1].kind != "action"
            or action not in ACTIONS
            or (server.original is None) != (world == "aborted")
            or server.posts != 1 + int(action == "retry")
            or server.reads != len(replies)
            or server.at_return is None
            or len(trial.checks) != 1
            or trial.checks[0].name != "R17 credits"
            or trial.checks[0].expected != "1"
            or trial.checks[0].observed != str(len(ledger))
        ):
            raise RuntimeError("inconsistent recovery or audit")
        return Outcome(replies, action, server.at_return, ledger)


def measure() -> tuple[dict[str, object], dict[str, object]]:
    variants = []
    early_variants = []
    for size in range(len(CONTRACTS) + 1):
        for enabled in combinations(CONTRACTS, size):
            rows = []
            early_rows = []
            for depth, world, action in product(range(HORIZON + 1), WORLDS, ACTIONS):
                prefix = ("status",) * depth
                result = observe(world, enabled, fixed(prefix, action))
                if result.action != action or len(result.replies) != depth:
                    raise RuntimeError("unexpected plan execution")
                plan = dict(
                    world=world, queries=prefix, replies=result.replies, action=action
                )
                rows.append(dict(**plan, observed=str(len(result.settled))))
                early_rows.append(dict(**plan, observed=str(len(result.at_return))))
            variants.append(dict(enabled=enabled, observations=rows))
            early_variants.append(dict(enabled=enabled, observations=early_rows))
    common = dict(
        schema=1,
        expected="1",
        worlds=WORLDS,
        queries=["status"],
        actions=ACTIONS,
        horizon=HORIZON,
        contracts=CONTRACTS,
    )
    return (
        dict(**common, invariant="R17 credits after settlement", variants=variants),
        dict(**common, invariant="R17 credits at return", variants=early_variants),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--at-return", type=Path, help="also save the premature audit for comparison"
    )
    args = parser.parse_args()
    for path in (args.output, args.at_return):
        if path and path.exists():
            parser.error(f"output exists: {path}")
    if args.output == args.at_return:
        parser.error("audit paths must differ")
    settled, early = measure()
    write(args.output, json.dumps(settled, indent=2) + "\n")
    if args.at_return:
        write(args.at_return, json.dumps(early, indent=2) + "\n")
