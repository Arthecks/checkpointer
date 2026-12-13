"""Disposable files only. Native checks skip when Tk has no display."""
import io
import json
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from checkpointer_guard.desktop.data import Settings, Store, read_log, read_provider, usage

try:
    import tkinter as tk
    from checkpointer_guard.desktop.app import Desktop
    from checkpointer_guard.desktop.motion import png, spring
except ImportError:
    tk = None


class Workspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "desktop.json"


class DesktopData(Workspace):
    def test_settings_persist_only_preferences(self):
        self.assertEqual(Settings.load(self.path), Settings())
        prefs = Settings(False, 69, 20, 4, 3)
        prefs.save(self.path)
        self.assertEqual(Settings.load(self.path), prefs)
        self.assertEqual(set(json.loads(self.path.read_bytes())),
                         {"motion", "warning", "margin", "minutes", "keep"})

    def test_invalid_preferences(self):
        for attrs in ({"warning": 91}, {"motion": 1}, {"minutes": False},
                      {"keep": 0}, {"minutes": 1441}, {"margin": -1}):
            with self.subTest(attrs=attrs), self.assertRaises(ValueError):
                Settings(**attrs)

    def test_export_expires_and_is_not_live(self):
        now = datetime.now(timezone.utc)
        self.path.write_text(json.dumps({"rate_limits": {"five_hour": {
            "used_percentage": 82, "resets_at": int(now.timestamp())+3600}}}))
        capture = read_provider("claude", self.path, now)
        self.assertEqual(capture.origin, "imported")
        self.assertEqual(usage(capture, Settings(), "5h", now)[0]["state"], "warn")
        self.assertIsNone(usage(capture, Settings(), "7d", now)[0])
        later = now + timedelta(minutes=5)
        self.assertEqual(usage(capture, Settings(), "5h", later)[0]["state"], "stale")
        capture.origin = "simulation"
        self.assertEqual(usage(capture, Settings(), "5h", now), (None, []))

    def test_missing_observation_time_is_unknown(self):
        self.path.write_text('{"rate_limits":{"seven_day":{"used_percentage":33}}}')
        entry = read_provider("claude", self.path)
        self.assertEqual(usage(entry, Settings(), "7d")[0]["state"], "unknown")

    def test_ambiguous_buckets(self):
        windows = {k: {"primary": {"usedPercent": 12, "windowDurationMins": 300}}
                   for k in ("a", "b")}
        self.path.write_text(json.dumps({"rateLimitsByLimitId": windows}))
        entry = read_provider("codex", self.path)
        self.assertIsNone(usage(entry, Settings(), "5h")[0])

    def test_log_cache_changes_and_incomplete(self):
        self.path.write_bytes(b'{"version":1,"start":2,"end":4,"step":2}\n{"frame":2,"seconds":4}\n')
        log = read_log(self.path)
        self.assertEqual(log[1]["remaining"], 1)
        self.assertIs(read_log(self.path, log), log)
        with self.path.open("ab") as out:
            out.write(b'{"status":"complete"}\n')
        self.assertEqual(read_log(self.path, log)[1]["status"], "incomplete")
        self.path.write_bytes(b'{')
        with self.assertRaises(ValueError):
            read_log(self.path, log)

    def test_selection_milestone_unchanged_and_audit(self):
        self.path.write_bytes(b"temporary project")
        store = Store(self.path, self.folder)
        self.assertEqual(store.audit(), [])
        self.assertEqual(list(self.folder.iterdir()), [self.path])
        self.assertEqual(store.save(1, True)[0][1], "Milestone")
        self.assertEqual(len(store.save(1, False)), 2)
        self.assertIsNone(store.save(1, False))
        next(self.folder.glob("*/periodic-*/project")).write_bytes(b"altered")
        self.assertIn("corrupt", [row[3] for row in store.audit()])
        self.assertEqual(self.path.read_bytes(), b"temporary project")

    @unittest.skipUnless(tk, "Tk unavailable")
    def test_spring_and_decoder_limits(self):
        self.assertEqual(spring(0), (0, 0))
        self.assertGreater(spring(.4)[0], 1)
        self.assertEqual(spring(1), (1, 0))
        with self.assertRaises(EOFError):
            png(io.BytesIO(b"\x89PNG\r\n\x1a\n"+b"\xff"*8))


@unittest.skipUnless(tk, "Tk unavailable")
class NativeWindow(Workspace):
    def setUp(self):
        super().setUp()
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display unavailable")
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *e: self.errors.append(e)
        with patch("checkpointer_guard.desktop.app.read_provider", side_effect=ValueError), \
                patch("checkpointer_guard.desktop.motion.decoder", return_value=None):
            self.app = Desktop(self.root, self.path)
            self.wait()
        self.addCleanup(self.app.close)

    def wait(self):
        end = time.monotonic()+3
        while self.app.job and time.monotonic() < end:
            self.root.update()
            time.sleep(.01)
        self.assertIsNone(self.app.job)
        self.assertFalse(self.errors)

    def test_navigation_and_motion(self):
        self.assertEqual(self.app.sources["codex"], "No readable local data")
        for index in range(6):
            self.app.goto(index)
            self.assertTrue(self.app.actions)
            self.assertEqual(self.app.motion.name,
                             ("signature", "orbit", "layers", None, None, None)[index])
        self.app.toggle_motion()
        self.assertFalse(Settings.load(self.path).motion)
        self.assertFalse(self.app.motion.tweens)
        self.assertIsNone(self.app.motion.clip)
        self.assertIsNone(self.app.motion.probe)

    def test_data_and_filters(self):
        path = self.folder/"render.jsonl"
        path.write_bytes(b'{"version":1,"start":1,"end":241,"step":1}\n{"frame":2,"seconds":1}\n')
        self.app.log = path
        self.app.goto(2)
        self.app.read_render()
        self.wait()
        self.app.select_frame(2)
        self.assertEqual(self.app.render[1]["completed"], 1)
        self.app.offset = 240
        self.app.draw()
        self.assertEqual(self.app.offset, 240)
        self.app.goto(3)
        self.app.store = Store(path, self.folder)
        self.app.save_copy(True)
        self.wait()
        self.assertEqual(self.app.history_rows[0][3], "verified")
        self.app.schedule()
        self.app.change(keep=2)
        self.assertIsNone(self.app.period)

    def test_no_implicit_restart_or_project_access(self):
        self.assertIsNone(self.app.period)
        self.assertIsNone(self.app.store)
        self.assertIsNone(self.app.log)
        self.assertFalse(self.path.exists())

    def test_freshness_timer_and_window_change(self):
        now = datetime.now(timezone.utc)
        data = self.folder / "metrics.json"
        data.write_text(json.dumps({"rate_limits": {"five_hour": {
            "used_percentage": 28, "resets_at": int(now.timestamp())+120}}}))
        self.app.captures["claude"] = read_provider("claude", data, now)
        self.app.schedule_expiry()
        self.assertIsNotNone(self.app.age_id)
        self.app.goto(1)
        next(action[4] for action in self.app.actions if action[0] == 1024)()
        self.assertEqual(self.app.window, "7d")
        self.assertIsNone(self.app.motion.clip)

    def test_native_button_cancel_and_stop(self):
        from types import SimpleNamespace
        self.root.deiconify()
        self.root.update()
        self.app.press(SimpleNamespace(x=660, y=108))
        self.app.release(SimpleNamespace(x=10, y=8))
        self.assertEqual(self.app.page, 0)
        self.app.goto(2)
        self.app.motion.map_changed(False)
        self.assertFalse(self.app.motion.tweens)
        self.assertIsNone(self.app.motion.probe)
        self.app.toggle_motion()
        self.assertFalse(self.app.motion.active)
