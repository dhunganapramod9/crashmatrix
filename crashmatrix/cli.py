import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import NoReturn

from .artifacts import capture, load, save, write
from .contracts import BudgetExceeded, describe, diagnose
from .model import Config, Divergence, Trial
from .replay import minimize, replay
from .report import render
from .search import explore, sweep


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> "NoReturn":
        if "--json" in sys.argv[1:]:
            raise ValueError(message)
        super().error(message)


def parser() -> argparse.ArgumentParser:
    root = Parser(
        prog="crashmatrix",
        description="Test restart safety in a trusted local Python scenario.",
    )
    commands = root.add_subparsers(dest="command", required=True)
    diagnostic = commands.add_parser(
        "diagnose", help="explain recovery conflicts and find minimal provider changes"
    )
    diagnostic.add_argument("study", type=Path)
    diagnostic.add_argument(
        "--reads", type=int, help="maximum reads, up to the study horizon"
    )
    diagnostic.add_argument(
        "--budget", type=int, default=100000, help="maximum distinct search states"
    )
    diagnostic.add_argument("--json", action="store_true")
    test = commands.add_parser("test", help="explore checkpoint schedules")
    test.add_argument("script", nargs="?", type=Path, default=Path("scenario.py"))
    test.add_argument(
        "--variant", default="", help="scenario input exposed as CRASHMATRIX_VARIANT"
    )
    test.add_argument("--depth", type=int, default=1)
    test.add_argument("--restarts", type=int, default=8)
    test.add_argument("--timeout", type=float, default=10.0)
    test.add_argument("--seed", type=int, default=0)
    test.add_argument(
        "--strategy", default="exhaustive", choices=["exhaustive", "single", "random"]
    )
    test.add_argument(
        "--occurrence", type=int, default=0, help="per name and worker, 0 selects all"
    )
    test.add_argument("--out", type=Path, default=Path(".crashmatrix"))
    for cmd in ("replay", "minimize", "report"):
        sub = commands.add_parser(cmd)
        sub.add_argument(
            "artifact", type=Path, nargs="?", default=Path(".crashmatrix/failure.json")
        )
        if cmd != "report":
            sub.add_argument("--scenario", type=Path)
        if cmd != "replay":
            sub.add_argument(
                "-o",
                "--output",
                type=Path,
                default=Path("report.html" if cmd == "report" else "minimized.json"),
            )
        if cmd == "minimize":
            sub.add_argument("--budget", type=int, default=100)
        sub.add_argument("--json", action="store_true")
    test.add_argument("--budget", type=int, default=100)
    test.add_argument("--json", action="store_true")
    return root


def run(args: argparse.Namespace) -> tuple[int, dict[str, object], str]:
    if args.command == "diagnose":
        report = diagnose(args.study, budget=args.budget, reads=args.reads)
        return (
            int(not report.feasible),
            {"feasible": report.feasible, **asdict(report)},
            describe(report),
        )
    if args.command == "test":
        config = Config(
            args.depth,
            args.restarts,
            args.timeout,
            args.budget,
            args.seed,
            args.strategy,
            args.occurrence,
            args.variant,
        )
        paths: list[str] = []

        def emit(t: Trial) -> None:
            path = args.out / (
                "failure.json" if not paths else f"failure-{len(paths) + 1:03}.json"
            )
            save(path, capture(args.script, config, t))
            paths.append(str(path))

        summary = explore(args.script, config, emit)
        summary.artifacts = paths
        data = summary.data()
        incomplete = bool(summary.pending or summary.skipped)

        text = (
            f"{len(summary.trials) + len(summary.skipped)} executed · {len(summary.trials)} reachable · {len(summary.skipped)} skipped · {summary.pending} pending\n"
            f"{len(paths)} violations · {len(set(t.signature for t in summary.trials if t.signature))} unique signatures · depth {config.depth} · budget {config.budget}"
        )
        if data["control_failed"]:
            text += "\nControl violated an invariant. Crash exploration stopped."
        if incomplete:
            text += "\nINCOMPLETE exploration"
        if paths:
            first = next(t for t in summary.trials if t.signature)
            text += (
                "\n"
                + "\n".join(str(c) for c in first.checks if c.failed)
                + "\n"
                + "\n".join(paths)
            )
        return (4 if incomplete else int(bool(paths))), data, text
    failure = load(args.artifact)
    if args.command == "report":
        write(args.output, render(failure, args.artifact))
        return 0, {"report": str(args.output)}, str(args.output)
    if args.command == "replay":
        trial = replay(failure, args.scenario)
        return (
            1,
            {**asdict(trial), "signature": trial.signature},
            f"Reproduced {trial.signature}\n"
            + "\n".join(str(c) for c in trial.checks if c.failed),
        )
    result = minimize(failure, args.scenario, args.budget)
    save(args.output, result)
    r = result.reduction
    assert r
    return (
        (0 if r.one_minimal else 4),
        asdict(result),
        (
            f"{len(r.original)} → {len(result.trial.faults)} crashes · {r.executions} executions · "
            f"{'single-deletion minimal' if r.one_minimal else 'budget exhausted'}\nReplay with crashmatrix replay {args.output}"
        ),
    )


def main() -> int:
    argv = sys.argv[1:]
    try:
        if argv and argv[0].endswith(".py"):
            legacy = argparse.ArgumentParser()
            legacy.add_argument("script", type=Path)
            legacy.add_argument("--json", type=Path)
            old = legacy.parse_args(argv)
            rows = sweep(old.script)
            if old.json:
                write(old.json, json.dumps(rows, indent=2))
            for row in rows:
                print(row["target"], row["errors"] or "PASS")
            return int(any(row["errors"] for row in rows))
        args = parser().parse_args(argv)
        code, data, text = run(args)
        print(json.dumps({"exit": code, **data}) if args.json else text)
        return code
    except (ValueError, RuntimeError, OSError) as exc:
        code = (
            4
            if isinstance(exc, BudgetExceeded)
            else 5
            if isinstance(exc, Divergence)
            else 2
            if isinstance(exc, (ValueError, FileNotFoundError, FileExistsError))
            else 3
        )
        if "--json" in argv:
            print(json.dumps({"exit": code, "error": str(exc)}))
        else:
            print(f"CrashMatrix: {exc}", file=sys.stderr)
        return code
