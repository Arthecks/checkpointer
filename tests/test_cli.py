"""Regression checks for the original public commands."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from checkpointer_guard.cli import main


def invoke(*args):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            code = main(args)
        except SystemExit as exc:
            code = exc.code
    return code, stdout.getvalue().strip(), stderr.getvalue()


class CommandTests(unittest.TestCase):
    def test_manual_contract(self):
        for used, state, expected_code in [
            ("79.999", "ok", 0), ("80", "warn", 0), ("100", "stop", 2),
            ("100.001", "stop", 2),
        ]:
            with self.subTest(used=used):
                code, out, err = invoke("ai-check", "--used", used, "--limit", "100")
                self.assertEqual((code, err), (expected_code, ""))
                self.assertEqual(json.loads(out), {
                    "state": state, "source": "manual", "enforced": False,
                })

    def test_invalid_budget(self):
        for used, limit in [("NaN", "1"), ("Infinity", "1"), ("-1", "10"),
                            ("1", "0"), ("1", "-2"), ("1", "NaN")]:
            with self.subTest(used=used, limit=limit):
                code, out, err = invoke("ai-check", "--used", used, "--limit", limit)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("Invalid budget values", err)

    def test_custom_thresholds_keep_advisory_contract(self):
        for used, state, expected in [("139.99", "ok", 0), ("140", "warn", 0),
                                      ("180.999", "warn", 0), ("181", "stop", 2)]:
            code, out, err = invoke("ai-check", "--used", used, "--limit", "200",
                                    "--warning-percent", "70", "--safety-margin-percent", "9.5")
            self.assertEqual((code, err), (expected, ""))
            self.assertEqual(json.loads(out), {
                "state": state, "source": "manual", "enforced": False,
            })

    def test_invalid_options_return_a_clean_error(self):
        for option, value in [("--warning-percent", "0"), ("--warning-percent", "sNaN"),
                              ("--safety-margin-percent", "20"), ("--safety-margin-percent", "-1"),
                              ("--used", "not-a-number"), ("--limit", "1e99999999")]:
            inputs = {"--used": "1", "--limit": "100", option: value}
            code, out, err = invoke("ai-check", *(v for pair in inputs.items() for v in pair))
            self.assertEqual((code, out), (1, ""))
            self.assertTrue(err.startswith("checkpointer: "))
            self.assertNotIn("not-a-number", err)

    def test_snapshot_preserves_source_and_previous_copies(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "saved scene.blend"
            destination = Path(folder) / "backup copies"
            source.write_bytes(b"saved")
            copies = []
            for _ in range(2):
                code, out, err = invoke("snapshot", str(source), str(destination))
                self.assertEqual((code, err), (0, ""))
                copies.append(Path(out))
            self.assertNotEqual(*copies)
            for path in [source, *copies]:
                self.assertEqual(path.read_bytes(), b"saved")

    def test_render_scan_reports_gaps_without_changing_frames(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "0001.png").write_bytes(b"unverified")
            (root / "0002.png").touch()
            args = ("render-scan", folder, "--start", "1", "--end")
            code, out, err = invoke(*args, "3")
            self.assertEqual((code, err), (2, ""))
            self.assertEqual(json.loads(out), {
                "missing": [3], "empty": [2], "present_unverified": [1],
            })
            self.assertEqual(invoke(*args, "1")[0], 0)
            self.assertEqual({p.name: p.read_bytes() for p in root.iterdir()},
                             {"0001.png": b"unverified", "0002.png": b""})
