"""Opaque session binding, local history and complete file-to-toast delivery."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard.ai.adapters import claude_local, desktop_history, local
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.desktop.data import Settings, Store, config_path
from checkpointer_guard.desktop.watch import Monitor

if __package__:
    from . import test_desktop_polish as harness
else:
    import test_desktop_polish as harness

A = "00000000-1234-4567-abcd-000000000001"
B = A[:-1]+"2"
LAUNCHER = Path(__file__).resolve().parents[1]/"ClaudeMonitor.py"


def reply(home, sid, now, percent, surface="cli"):
    file = home/"projects"/"example"/(sid+".jsonl")
    file.parent.mkdir(parents=True, exist_ok=True)
    message = dict(role="assistant", usage=dict(input_tokens=21, output_tokens=4))
    file.write_text(json.dumps(dict(sessionId=sid, isSidechain=False, entrypoint=surface,
                                     type="assistant", timestamp=now.isoformat(), message=message))+"\n")
    limits = {name: dict(used_percentage=percent, resets_at=int(now.timestamp())+1200)
              for name in ("five_hour", "seven_day")}
    return json.dumps(dict(session_id=sid, transcript_path=str(file), rate_limits=limits)).encode()


def rollout(home, sid, now, extra=None, partition=None):
    file = home/"sessions"/(partition or now).strftime("%Y/%m/%d")/("rollout-test-"+sid+".jsonl")
    file.parent.mkdir(parents=True, exist_ok=True)
    header = dict(type="session_meta", payload=dict(id=sid, **(extra or {})))
    window = dict(window_minutes=10080, used_percent=97, resets_at=int(now.timestamp())+7200)
    event = dict(timestamp=now.isoformat(), type="event_msg", payload=dict(
        type="token_count", rate_limits=dict(limit_id="codex", secondary=window)))
    file.write_text(json.dumps(header)+"\n"+json.dumps(event)+"\n")


class SessionBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.feed = self.home/"limits.json"
        self.now = datetime.now(timezone.utc)
        env = patch.dict(os.environ, CLAUDE_CONFIG_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)

    def test_two_clients_same_timestamp_no_cross_session_quota(self):
        first = reply(self.home, A, self.now, 92, "claude-vscode")
        second = reply(self.home, B, self.now, 23, "claude-desktop")
        claude_local.publish(first, self.feed)
        with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=B):
            self.assertFalse(any(o.signal.metric == "quota" for o in
                                 claude_local.read_claude(self.feed, {}).observations))
            claude_local.publish(second, self.feed)
        cache = {}
        for sid, percent, name in ((A, 92, "vscode"), (B, 23, "desktop")):
            with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=sid):
                entry = claude_local.read_claude(self.feed, cache)
                self.assertEqual(entry.surface, name)
                self.assertTrue(entry.session_match)
                self.assertEqual([o.value for o in entry.observations if o.signal.metric == "quota"],
                                 [percent, percent])
                self.assertNotIn(sid, self.feed.read_text())

    def test_duplicate_host_session_and_old_timestamp_only_feed(self):
        raw = reply(self.home, A, self.now, 98)
        self.feed.write_text(json.dumps(dict(schema=1, observed=self.now.isoformat(),
                                             limits=json.loads(raw)["rate_limits"])))
        with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=A):
            capture = claude_local.read_claude(self.feed, {})
            self.assertFalse(Monitor(self.feed).alerts(capture, Settings(), self.now))
            other = self.home/"projects"/"other"/(A+".jsonl")
            other.parent.mkdir()
            other.write_bytes(b"{}\n")
            with self.assertRaises(InputError):
                claude_local.read_claude(self.feed, {})

    def test_expired_callback_and_invalid_feed_are_inert(self):
        raw = reply(self.home, A, self.now-timedelta(minutes=6), 96)
        self.assertEqual(claude_local.publish(raw, self.feed), {})
        self.assertFalse(self.feed.exists())
        reply(self.home, A, self.now, 96)
        self.feed.write_text(json.dumps(dict(schema=2, replies={"a"*64: None})))
        result = claude_local.read_claude(self.feed, {})
        self.assertIn("invalid_feed", result.issues)
        self.assertFalse(Monitor(self.feed).alerts(result, Settings(), self.now))

    def test_unbound_rollout_preserves_uncertainty_and_rejects_conflicts(self):
        rollout(self.home, A, self.now)
        result = local._read(self.home, self.now, simulation=True)
        self.assertFalse(result.session_match)
        rollout(self.home, A, self.now, dict(threadId=B))
        with self.assertRaises(InputError):
            local._read(self.home, self.now, simulation=True)

    def test_desktop_history_cannot_issue_alerts(self):
        file = self.home/"plan-usage-history.json"
        sample = dict(org="private", t=int(self.now.timestamp()*1000), u=dict(fh=91, sd=96))
        file.write_text(json.dumps(dict(version=2, samples=[sample])))
        with patch.object(desktop_history, "location", return_value=file):
            result = claude_local.read_claude(self.feed, {})
        self.assertFalse(result.session_match)
        self.assertFalse(result.desktop_history["verified"])
        self.assertEqual(result.desktop_history["seven_day"], 96)
        self.assertNotIn("private", repr(result))
        self.assertFalse(Monitor(self.feed).alerts(result, Settings(), self.now))
        for other in [dict(org="different"), dict(u={"sd": 101}), dict(t=sample["t"])]:
            last = {**sample, "t":sample["t"]+1, **other}
            with self.assertRaises(InputError):
                desktop_history.parse(json.dumps(dict(version=2, samples=[sample, last])).encode())

    def test_codex_old_partition_and_parent_rejection(self):
        created = self.now-timedelta(days=12)
        prefix = f"{int(created.timestamp()*1000):012x}"
        sid = prefix[:8]+"-"+prefix[8:]+"-7678-abcd-012345678901"
        rollout(self.home, sid, self.now, partition=created)
        self.assertTrue(local._read(self.home, self.now, simulation=True, thread=sid).session_match)
        for extra in (dict(sessionId=B), dict(parentThreadId=A), dict(source={"subagent": {}})):
            rollout(self.home, sid, self.now, extra, created)
            with self.assertRaises(InputError):
                local._read(self.home, self.now, simulation=True, thread=sid)


@unittest.skipUnless(harness.tk, "Tk required")
class EndToEnd(unittest.TestCase):
    setUp = harness.GlassUI.setUp
    pump = harness.GlassUI.pump
    sheet = harness.GlassUI.sheet

    def exercise(self, provider):
        home = self.path.parent
        app = self.app
        now = datetime.now(timezone.utc)
        source = home/"fixture.txt"
        source.write_text("verified payload")
        app.store = Store(source, home)
        app.goto(5)
        self.sheet(app.protect, lambda d: d.accept())
        env = dict.fromkeys(("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_CONFIG_HOME",
                             "CODEX_HOME", "CLAUDE_CONFIG_DIR"), str(home))
        with patch.dict(os.environ, env, CLAUDE_CODE_SESSION_ID=A, CODEX_THREAD_ID=B):
            app.monitor = Monitor(config_path())
            if provider == "claude":
                raw = reply(home, A, now, 92)
                result = subprocess.run([sys.executable, "-I", "-B", str(LAUNCHER), "--status"],
                                        cwd=home, input=raw, capture_output=True, timeout=10, check=True)
                self.assertIn(b"5h 92%", result.stdout)
                self.assertIn(b"7d 92%", result.stdout)
            else:
                rollout(home, B, now)
            self.root.after_cancel(app.poll_id)
            app.poll_usage()
            for _ in range(50):
                self.pump(60)
                if app.monitor_future is None and app.job is None:
                    break
            self.assertTrue(app.captures[provider].session_match)
            self.assertIsNotNone(app.toast.window)
            self.assertEqual([row[-1] for row in app.history_rows], ["verified"])
            self.assertIsNone(app.protected)
            app.toast.close()
            app.check_alerts()
            self.assertIsNone(app.toast.window)
            self.assertIsNone(app.job)
            self.assertEqual(source.read_text(), "verified payload")

    def test_terminal_status_to_verified_copy(self):
        self.exercise("claude")

    def test_codex_weekly_to_verified_copy(self):
        self.exercise("codex")
