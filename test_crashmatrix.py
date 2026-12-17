import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crashmatrix import sweep


class SweepTests(unittest.TestCase):
    def test_policies(self) -> None:
        for policy, failures in {
            "late": [4, 9],
            "early": [2, 3, 7, 8],
            "payload": [0],
            "intent": [],
        }.items():
            with self.subTest(policy=policy), patch.dict(os.environ, POLICY=policy):
                rows = sweep(Path(__file__).with_name("refunds.py"))
                self.assertEqual(len(rows), 1 if policy == "payload" else 11)
                self.assertEqual([r["target"] for r in rows if r["errors"]], failures)
                for i in failures:
                    self.assertIn(
                        "found 2" if policy == "late" else "found 0",
                        rows[i]["errors"][0],
                    )

    def scenario(self, body: str) -> Path:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        script = Path(tmp.name) / "example.py"
        script.write_text(
            f"def run(state, mark):\n    {body}\ndef check(state): return []\n"
        )
        return script

    def test_repeated_labels(self) -> None:
        rows = sweep(self.scenario("mark('x'); mark('x')"))
        self.assertEqual([len(r["trace"]) for r in rows], [2, 1, 2])
        self.assertEqual(rows[2]["recovery"], ["x", "x"])

    def test_empty(self) -> None:
        with self.assertRaisesRegex(ValueError, "no checkpoints"):
            sweep(self.scenario("pass"))

    def test_skip(self) -> None:
        with self.assertRaises(RuntimeError):
            sweep(self.scenario("raise SystemExit(0)"))

    def test_divergence(self) -> None:
        with self.assertRaisesRegex(ValueError, "diverged"):
            sweep(self.scenario("mark(str(state))"))
