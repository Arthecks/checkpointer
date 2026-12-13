"""End-to-end status tests with fake clients, clocks and disposable inputs."""

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checkpointer_guard.cli import main

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
TIME = NOW.isoformat()
CLAUDE = {"session_id": "private-user", "rate_limits": {
    "five_hour": {"used_percentage": 84, "resets_at": 1767225900}},
    "cost": {"total_cost_usd": 0.11}}
CODEX = {"rateLimits": {"primary": {"usedPercent": 55, "windowDurationMins": 300,
                                   "resetsAt": 1767225900}, "secondary": None}}


class StatusTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.claude = self.folder / "private-claude.json"
        self.codex = self.folder / "private-codex.json"
        self.claude.write_text(json.dumps(CLAUDE), encoding="utf-8")
        self.codex.write_text(json.dumps(CODEX), encoding="utf-8")
        self.both = ("--claude-input", str(self.claude), "--claude-observed-at", TIME,
                     "--codex-input", str(self.codex), "--codex-observed-at", TIME)
        clock = patch("checkpointer_guard.ai.status.datetime")
        self.addCleanup(clock.stop)
        clock.start().now.return_value = NOW
        lookup = patch("checkpointer_guard.ai.status.shutil.which", side_effect=[None, "codex"] * 10)
        self.addCleanup(lookup.stop)
        self.lookup = lookup.start()

    def run_status(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main(["ai-status", *args]), 0)
        self.assertEqual(stderr.getvalue(), "")
        self.assertNotIn("private", stdout.getvalue())
        data = json.loads(stdout.getvalue())
        self.assertFalse(data["enforced"])
        self.assertEqual(data["schema_version"], 1)
        return data["providers"]

    def test_default_no_discovery_of_history_or_external_calls(self):
        with patch("checkpointer_guard.ai.status.local.read_codex") as read, \
                patch("subprocess.Popen") as process, patch("socket.socket") as network:
            data = self.run_status()
            read.assert_not_called()
            process.assert_not_called()
            network.assert_not_called()
        self.assertFalse(data["claude"]["on_path"])
        self.assertTrue(data["codex"]["on_path"])
        for provider in data.values():
            self.assertEqual(provider["origin"], "none")
            self.assertEqual(provider["quota_state"], "unknown")
            self.assertFalse(provider["enforced"])

    def test_simulation_never_uses_installed_tools(self):
        with patch("checkpointer_guard.ai.status.local.read_codex") as read:
            data = self.run_status("--simulate", *self.both)
            self.lookup.assert_not_called()
            read.assert_not_called()
        self.assertEqual(data["claude"]["quota_state"], "warn")
        self.assertEqual(data["codex"]["quota_state"], "ok")
        for provider in data.values():
            self.assertEqual(provider["origin"], "simulation")
            self.assertEqual(provider["actual_charges"], "unknown")
            self.assertTrue(all(item["source"].startswith("simulation/")
                                for item in provider["observations"]))

    def test_imported_is_distinct_from_simulation_and_local(self):
        data = self.run_status(*self.both, "--safety-margin-percent", "16")
        self.assertEqual(data["claude"]["origin"], "imported")
        self.assertEqual(data["claude"]["quota_state"], "stop")
        self.assertEqual(data["claude"]["limiting_window"]["window"], "five_hour")
        self.assertEqual(data["claude"]["observations"][1]["value"], "0.11")
        self.assertIn("unsupported_cost", data["codex"]["issues"])

    def test_missing_time_does_not_use_file_mtime(self):
        result = self.run_status("--claude-input", str(self.claude))["claude"]
        self.assertIsNone(result["age_seconds"])
        self.assertEqual(result["quota_state"], "unknown")
        self.assertIn("missing_time", result["issues"])

    def test_stale_and_future_samples(self):
        for offset, expected in [(-300, "stale"), (-299, "warn"), (1, "unknown")]:
            observed = (NOW + timedelta(seconds=offset)).isoformat()
            result = self.run_status("--claude-input", str(self.claude),
                                     "--claude-observed-at", observed)["claude"]
            self.assertEqual(result["quota_state"], expected)
            self.assertEqual(result["observations"][1]["state"],
                             "available" if expected == "warn" else expected)

    def test_unrecognized_window_does_not_claim_an_all_clear(self):
        data = {"rate_limits": {"five_hour": {"used_percentage": 12}, "new": {"used": 100}}}
        self.claude.write_text(json.dumps(data), encoding="utf-8")
        result = self.run_status(*self.both)["claude"]
        self.assertIn("unsupported_window", result["issues"])
        self.assertEqual(result["quota_state"], "unknown")

    def test_missing_bucket_does_not_hide_an_independent_stop(self):
        data = {"rateLimitsByLimitId": {"codex": {"primary": {"usedPercent": 100}},
                                        "extra": {"primary": None}}}
        self.codex.write_text(json.dumps(data), encoding="utf-8")
        result = self.run_status(*self.both)["codex"]
        self.assertIn("missing_bucket", result["issues"])
        self.assertEqual(result["quota_state"], "stop")

    def test_reset_expiry_and_limiting_bucket(self):
        self.codex.write_text(json.dumps({"rateLimits": {
            "primary": {"usedPercent": 45, "windowDurationMins": 300, "resetsAt": 1767225900},
            "secondary": {"usedPercent": 87, "windowDurationMins": 10080, "resetsAt": 1767225600}
        }}), encoding="utf-8")
        result = self.run_status("--codex-input", str(self.codex),
                                 "--codex-observed-at", "2025-12-31T23:59:00Z")["codex"]
        self.assertEqual(result["quota_state"], "stale")
        self.assertEqual(result["limiting_window"]["window"], "secondary/10080m")

    def test_missing_file_and_invalid_input_are_isolated(self):
        self.claude.unlink()
        data = self.run_status(*self.both)
        self.assertIn("unavailable", data["claude"]["issues"])
        self.assertEqual(data["codex"]["quota_state"], "ok")
        self.claude.write_bytes(b'{"version":"private","cost":{}}')
        data = self.run_status(*self.both)
        self.assertIn("unsupported_version", data["claude"]["issues"])
        self.assertEqual(data["codex"]["quota_state"], "ok")

    def test_access_denied_cannot_leak_or_break_other_provider(self):
        with patch("checkpointer_guard.ai.status.local.read_codex",
                   side_effect=PermissionError("private data")):
            data = self.run_status("--codex-local", *self.both[:4])
        self.assertIn("unavailable", data["codex"]["issues"])
        self.assertEqual(data["claude"]["quota_state"], "warn")

    def test_stdin_and_no_files_written(self):
        before = {p: p.read_bytes() for p in self.folder.iterdir()}
        stream = io.TextIOWrapper(io.BytesIO(json.dumps(CODEX).encode()))
        with stream, patch("sys.stdin", stream):
            data = self.run_status("--codex-input", "-", "--codex-observed-at", TIME)
        self.assertEqual(data["codex"]["quota_state"], "ok")
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_incompatible_options_cannot_touch_local_data(self):
        for options in [("--codex-local", "--simulate"), ("--codex-local", "--codex-input", "-"),
                        ("--claude-input", "-", "--codex-input", "-"),
                        ("--codex-local", "--codex-observed-at", TIME),
                        ("--max-age-seconds", "0"), ("--simulate",)]:
            with self.subTest(options=options), patch("checkpointer_guard.ai.status.local.read_codex") as read:
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    main(["ai-status", *options])
                read.assert_not_called()
