"""Disposable local client trees. No credentials, client calls or global configuration."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard.ai.adapters import claude_local, local
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.cli import main
from checkpointer_guard.desktop.data import Settings, read_provider, usage
from checkpointer_guard.desktop.watch import Monitor

SID = "00000000-1234-4567-abcd-000000000001"


class LocalMonitor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.monitor = Monitor(self.home/"desktop.json")
        self.now = datetime.now(timezone.utc)
        self.reply = self.home/"projects"/"fixture"/(SID+".jsonl")
        self.log = self.home/"sessions"/self.now.strftime("%Y/%m/%d")/("rollout-test-"+SID+".jsonl")
        for path in (self.reply, self.log):
            path.parent.mkdir(parents=True)
        env = patch.dict(os.environ, CLAUDE_CONFIG_DIR=tmp.name, CODEX_HOME=tmp.name, CODEX_THREAD_ID=SID)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.write_claude()
        self.write_codex()

    def write_claude(self, when=None):
        message = dict(role="assistant", content="private", usage=dict(input_tokens=123, output_tokens=7))
        self.reply.write_text(json.dumps(dict(type="assistant", message=message, sessionId=SID,
                                              isSidechain=False, timestamp=(when or self.now).isoformat()))+"\n")

    def publish(self, sid=SID):
        limits = {name: dict(used_percentage=84, resets_at=int(self.now.timestamp())+600)
                  for name in ("five_hour", "seven_day")}
        raw = json.dumps(dict(rate_limits=limits, session_id=sid, transcript_path=str(self.reply),
                              unrelated="private")).encode()
        claude_local.publish(raw, self.monitor.feed)

    def write_codex(self, used=81, reset=60, bucket="codex", when=None, *, append=False):
        event = dict(timestamp=(when or self.now).isoformat(), type="event_msg", payload=dict(
            type="token_count", rate_limits=dict(limit_id=bucket,
                primary=dict(window_minutes=300, used_percent=used,
                             resets_at=int(self.now.timestamp())+reset if reset else None),
                secondary=dict(window_minutes=10080, used_percent=35,
                               resets_at=int(self.now.timestamp())+432000))))
        header = dict(type="session_meta", payload=dict(id=SID))
        with self.log.open("a" if append else "w") as stream:
            if not append:
                stream.write(json.dumps(header)+"\n")
            stream.write(json.dumps(event)+"\n")

    def read(self):
        return self.monitor.poll(read_provider, ("claude", "codex"))

    def test_cache_and_independent_source_failure(self):
        before = self.read()
        self.assertTrue(before["codex"].session_match)
        self.assertFalse(before["claude"].session_match)
        self.assertNotIn("private", repr(before))
        with patch.object(local, "_token_line", side_effect=AssertionError), \
                patch.object(claude_local, "_reply", side_effect=AssertionError):
            self.assertEqual(before, self.read())
        with self.log.open("ab") as f:
            f.write(b"{")
        self.assertIsNone(self.read()["codex"])
        self.write_codex(91)
        self.reply.unlink()
        later = self.read()
        self.assertIsNone(later["claude"])
        self.assertEqual(usage(later["codex"], Settings(), "5h")[0]["state"], "stop")

    def test_bridge_is_numeric_and_never_refreshes_an_old_reply(self):
        self.assertIsNone(usage(self.read()["claude"], Settings(), "5h")[0])
        self.publish()
        capture = self.read()["claude"]
        self.assertEqual(len(self.monitor.alerts(capture, Settings(), self.now)), 2)
        for forbidden in ("private", SID, "projects", "content"):
            self.assertNotIn(forbidden, self.monitor.feed.read_text())
        self.assertEqual(usage(capture, Settings(), "7d", self.now+timedelta(minutes=5))[0]["state"], "stale")
        self.write_claude(self.now+timedelta(seconds=1))
        self.assertIsNone(usage(self.read()["claude"], Settings(), "7d")[0])

    def test_host_session_never_falls_back_to_another_reply(self):
        with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=SID):
            self.assertTrue(self.read()["claude"].session_match)
        self.assertFalse(self.read()["claude"].session_match)
        with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=SID[:-1]+"2"):
            self.assertIsNone(self.read()["claude"])

    def test_bridge_entry_point_and_existing_file_safety(self):
        raw = json.dumps(dict(session_id=SID, transcript_path=str(self.reply),
                              rate_limits=dict(five_hour=dict(used_percentage=89, resets_at=int(
                                  self.now.timestamp())+120)))).replace("89,", "89.999999999999999999,")
        with patch("checkpointer_guard.desktop.data.config_path", return_value=self.home/"desktop.json"), \
                patch("sys.stdin") as stdin, redirect_stdout(io.StringIO()) as out:
            stdin.buffer = io.BytesIO(raw.encode())
            claude_local.main()
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(usage(self.read()["claude"], Settings(), "5h")[0]["state"], "warn")
        self.monitor.feed.write_text("{}")
        with self.assertRaises(InputError):
            self.publish()
        self.assertEqual(self.monitor.feed.read_text(), "{}")

    def test_ambiguous_and_mismatched_claude(self):
        with self.assertRaises(InputError):
            self.publish("wrong")
        other = self.reply.with_name(SID[:-1]+"2.jsonl")
        other.write_bytes(self.reply.read_bytes())
        stamp = self.reply.stat().st_mtime_ns
        os.utime(other, ns=(stamp, stamp))
        self.assertIsNone(self.read()["claude"])
        self.assertFalse(self.monitor.feed.exists())

    def test_warning_escalation_and_rearm(self):
        def current():
            return self.monitor.alerts(self.read()["codex"], Settings(), self.now)
        self.assertEqual(current(), [("codex", "5h", "warn")])
        self.assertFalse(current())
        # Grow the rollout as the client does. Same-size rewrites can share an mtime.
        self.write_codex(91, reset=61, append=True)
        self.assertEqual(current(), [("codex", "5h", "stop")])
        self.assertFalse(current())
        self.now += timedelta(seconds=62)
        self.write_codex(82, append=True)
        self.assertEqual(current(), [("codex", "5h", "warn")])

    def test_no_advice_for_invalid_evidence(self):
        for kwargs in (dict(reset=None), dict(reset=20000), dict(reset=-1),
                       dict(bucket="other"), dict(when=self.now-timedelta(minutes=6)),
                       dict(when=self.now+timedelta(seconds=1))):
            with self.subTest(kwargs=kwargs):
                self.write_codex(**kwargs)
                self.assertFalse(self.monitor.alerts(self.read()["codex"], Settings(), self.now))
        self.write_codex()
        capture = self.read()["codex"]
        for origin in ("simulation", "imported"):
            capture.origin = origin
            self.assertFalse(self.monitor.alerts(capture, Settings(), self.now))

    def test_two_local_sources_cli(self):
        out = io.StringIO()
        with patch("checkpointer_guard.desktop.data.config_path", return_value=self.home/"desktop.json"), \
                redirect_stdout(out):
            main(["ai-status", "--claude-local", "--codex-local"])
        self.assertNotIn(SID, out.getvalue())
        for provider in json.loads(out.getvalue())["providers"].values():
            self.assertEqual(provider["origin"], "local")
            self.assertFalse(provider["account_verified"])
            self.assertFalse(provider["enforced"])
            self.assertTrue(provider["observations"])
