"""Exercise background collection, consent and local notifications with synthetic files."""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import unittest

from checkpointer_guard.ai.adapters.common import Capture
from checkpointer_guard.desktop.data import Store

if __package__:
    from . import test_desktop_polish as harness
else:
    import test_desktop_polish as harness


@unittest.skipUnless(harness.tk, "Tk required")
class MonitorUI(unittest.TestCase):
    setUp = harness.GlassUI.setUp
    pump = harness.GlassUI.pump
    sheet = harness.GlassUI.sheet

    def capture(self, level):
        now = datetime.now(timezone.utc)
        cap = Capture("codex", "local", now)
        cap.add("rollout", "quota", "account", "primary/300m", "codex",
                level, int(now.timestamp())+900)
        return cap

    def test_poll_alerts_and_pinned_import(self):
        a = self.app
        imported = Capture("claude", "imported")
        a.captures["claude"] = imported
        self.assertIsNone(a.protected)
        a.goto(1)
        self.root.after_cancel(a.poll_id)
        with patch("checkpointer_guard.desktop.app.read_provider", return_value=self.capture(81)) as read:
            a.poll_usage()
            self.pump(240)
        self.assertEqual(read.call_count, 1)
        self.assertIs(a.captures["claude"], imported)
        self.assertIsNotNone(a.toast.window)
        popup = a.toast.window
        a.check_alerts()
        self.assertIs(a.toast.window, popup)
        a.toast.close()
        a.captures["codex"] = self.capture(96)
        a.check_alerts()
        self.assertIsNotNone(a.toast.window)
        self.assertIsNone(a.job)

    def test_one_verified_copy_only_after_explicit_consent(self):
        a = self.app
        source = self.path.parent/"test.txt"
        source.write_text("synthetic")
        a.store = Store(source, self.path.parent)
        a.goto(5)
        self.sheet(a.protect, lambda d: d.finish())
        self.assertIsNone(a.protected)
        self.sheet(a.protect, lambda d: d.accept())
        self.assertIs(a.protected, a.store)
        a.captures["codex"] = self.capture(90)
        a.check_alerts()
        for _ in range(25):
            if a.job is None:
                break
            self.pump(80)
        self.assertIsNone(a.protected)
        self.assertEqual(len(a.history_rows), 1)
        self.assertEqual(a.history_rows[0][-1], "verified")
        self.assertEqual(source.read_text(), "synthetic")
        a.check_alerts()
        self.assertIsNone(a.job)
        self.assertIsNone(a.period)
