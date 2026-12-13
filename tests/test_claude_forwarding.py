"""Terminal forwarding regressions. Only the Python formatter runs for real."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard.ai.adapters.common import session_id
from checkpointer_guard.desktop.data import Settings, config_path, read_provider, usage
from checkpointer_guard.desktop.watch import Monitor

LAUNCHER = Path(__file__).resolve().parents[1] / "ClaudeMonitor.py"
SESSION = "00000000-1234-4567-abcd-000000000001"


class ClaudeForwarding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = dict.fromkeys(("CLAUDE_CONFIG_DIR", "HOME", "USERPROFILE", "LOCALAPPDATA",
                             "XDG_CONFIG_HOME"), tmp.name)
        profile = patch.dict(os.environ, env, CLAUDE_CODE_SESSION_ID=SESSION)
        profile.start()
        self.addCleanup(profile.stop)
        self.monitor = Monitor(config_path())
        self.path = self.home / "projects" / "test" / (SESSION + ".jsonl")
        self.path.parent.mkdir(parents=True)
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.short = self.now + timedelta(minutes=2)
        self.week = self.now + timedelta(days=6)
        self.event = dict(session_id=SESSION, transcript_path=str(self.path), rate_limits={
            "five_hour": dict(used_percentage=0, resets_at=int(self.short.timestamp())),
            "seven_day": dict(used_percentage=37, resets_at=int(self.week.timestamp()))})
        self.launcher = runpy.run_path(str(LAUNCHER))

    def append(self, seconds, error=False):
        event = dict(type="assistant", sessionId=SESSION, isSidechain=False, entrypoint="cli",
                     timestamp=(self.now - timedelta(seconds=seconds)).isoformat(),
                     message=dict(role="assistant", stop_reason=None if error else "max_tokens",
                                  usage=dict(input_tokens=5, output_tokens=0 if error else 32)),
                     isApiErrorMessage=error)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event) + "\n")

    def format_status(self):
        args = self.launcher["arguments"]("fixture", SESSION)
        settings = json.loads(args[args.index("--settings") + 1])
        command = shlex.split(settings["statusLine"]["command"])
        self.assertEqual(command, [Path(sys.executable).as_posix(), "-I", "-B",
                                   LAUNCHER.as_posix(), "--status"])
        result = subprocess.run(command, input=json.dumps(self.event), text=True,
                                cwd=self.home, capture_output=True, timeout=10, check=True)
        self.assertEqual(result.stderr, "")
        return result.stdout.strip()

    def poll(self):
        return self.monitor.poll(read_provider, ["claude"])["claude"]

    def test_start_pairs_one_new_session_without_a_prompt(self):
        client = self.home / "fixture.exe"
        client.touch()
        with patch.object(sys, "argv", [str(LAUNCHER), "--client", str(client), "--start"]), \
                patch.object(sys, "stdin") as stdin, patch.object(sys, "stdout") as stdout, \
                patch.object(subprocess, "Popen") as desktop, \
                patch.object(subprocess, "call", return_value=0) as terminal:
            stdin.isatty.return_value = stdout.isatty.return_value = True
            self.assertEqual(self.launcher["main"](), 0)
        desktop.assert_called_once()
        paired = session_id(desktop.call_args.kwargs["env"]["CLAUDE_CODE_SESSION_ID"])
        self.assertNotEqual(paired, SESSION)
        self.assertEqual(desktop.call_args.kwargs["stdin"], subprocess.DEVNULL)
        terminal.assert_called_once()
        command, = terminal.call_args.args
        self.assertEqual(command[:-1], [str(client), "--session-id", paired, "--settings"])
        self.assertEqual(set(json.loads(command[-1])), {"statusLine"})
        self.assertEqual(os.environ["CLAUDE_CODE_SESSION_ID"], SESSION)

    def test_zero_usage_and_independent_reset_boundaries(self):
        self.append(1)
        self.assertEqual(self.format_status(), "5h 0%  7d 37%")
        capture = self.poll()
        self.assertTrue(capture.session_match)
        self.assertEqual(capture.surface, "terminal")
        for key, percent, reset, state in (("5h", "0", self.short, "stale"),
                                           ("7d", "37", self.week, "ok")):
            row, _ = usage(capture, Settings(), key, self.now)
            self.assertEqual((row["value"], row["resets_at"], row["state"]),
                             (percent, reset.isoformat(), "ok"))
            self.assertEqual(usage(capture, Settings(), key, self.short)[0]["state"], state)
            self.assertEqual(usage(capture, Settings(), key, self.week)[0]["reason"], "window_reset")

    def test_mismatched_transcript_cannot_publish_under_paired_id(self):
        self.append(1)
        self.event["transcript_path"] = str(self.home / self.path.name)
        self.assertEqual(self.format_status(), "Quota unavailable")
        self.assertFalse(self.monitor.feed.exists())
        self.assertIsNone(usage(self.poll(), Settings(), "5h", self.now)[0])

    def test_client_error_after_truncation_never_reactivates_prior_quota(self):
        self.append(3)
        self.event["rate_limits"]["seven_day"]["used_percentage"] = 99
        self.assertEqual(self.format_status(), "5h 0%  7d 99%")
        self.assertEqual(usage(self.poll(), Settings(), "7d", self.now)[0]["state"], "stop")
        original = self.monitor.feed.read_bytes()
        self.append(2)  # Another truncated reply without a matching callback.
        self.append(1, error=True)
        self.assertEqual(self.format_status(), "Quota unavailable")
        self.assertEqual(self.monitor.feed.read_bytes(), original)
        capture = self.poll()
        for key in ("5h", "7d"):
            self.assertIsNone(usage(capture, Settings(), key, self.now)[0])
        self.assertEqual(self.monitor.alerts(capture, Settings(), self.now), [])
