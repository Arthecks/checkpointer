"""Regressions found in review. Disposable files only."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard.ai.adapters import claude_hook, local
from checkpointer_guard.desktop import data
from checkpointer_guard.render import checkpoints as cp

if __package__:
    from . import test_desktop as harness
else:
    import test_desktop as harness

SID = "00000000-1234-4567-abcd-000000000001"
UTC = timezone.utc


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()


class ClaudeReadings(Folder):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(UTC)
        self.feed = self.root / "claude-limits.json"
        reply = self.root / "projects" / "fixture" / (SID + ".jsonl")
        reply.parent.mkdir(parents=True)
        reply.write_text(json.dumps(dict(
            type="assistant", sessionId=SID, isSidechain=False, timestamp=self.now.isoformat(),
            message=dict(role="assistant", usage=dict(input_tokens=1, output_tokens=2)))) + "\n")
        env = patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        self.cache = {}

    def measure(self, used, age):
        self.feed.with_name("claude-usage.json").write_text(json.dumps(dict(
            schema=1, source="claude-code-mod", observed_at=int(self.now.timestamp()) - age,
            windows=dict(five_hour=dict(used_percentage=used, resets_at=int(self.now.timestamp()) + 3600)))))

    def read(self):
        return data.read_provider("claude", feed=self.feed, cache=self.cache)

    def row(self):
        return data.usage(self.read(), data.Settings(), "5h")[0]

    def test_new_measurement_replaces_the_cached_one(self):
        self.measure(50, 60)
        first = self.read()
        self.measure(95, 1)
        self.assertEqual((self.row()["value"], self.row()["state"]), (95, "stop"))
        self.assertNotEqual(first, self.read())  # the desktop redraws only on a difference
        self.assertEqual(self.read(), self.read())

    def test_limit_stop_is_a_visible_change(self):
        before = self.read()
        claude_hook.record(json.dumps(dict(session_id=SID, hook_event_name="StopFailure",
                                           error="rate_limit")).encode(),
                           self.feed.with_name("claude-events.json"), now=self.now + timedelta(seconds=1))
        with patch.object(claude_hook, "limit_reached_at", return_value=self.now + timedelta(seconds=1)):
            after = self.read()
        self.assertEqual(after.limit_reached, "rate_limit")
        self.assertNotEqual(before, after)
        with patch.object(claude_hook, "limit_reached_at", return_value=None):
            self.assertIsNone(self.read().limit_reached)

    def test_usage_beyond_the_limit_is_a_stop(self):
        for used in (103, 100.4):
            self.measure(used, 1)
            self.assertEqual((float(self.row()["value"]), self.row()["state"]), (100, "stop"))


class Codex(Folder):
    def test_local_date_ahead_of_utc(self):
        now = datetime(2026, 1, 1, 22, 30, tzinfo=UTC)  # 01:30 on 2 January in Istanbul
        folder = self.root / "sessions/2026/01/02"
        folder.mkdir(parents=True)
        path = folder / "rollout-fixture.jsonl"
        path.touch()
        with patch.object(local, "_local_date", return_value=date(2026, 1, 2), create=True):
            self.assertEqual(local._latest(self.root, now)[0], path)


class SourceLauncher(unittest.TestCase):
    def test_hook_flag_never_opens_the_window(self):
        script = Path(__file__).resolve().parents[1] / "Checkpointer.pyw"
        desktop = type(sys)("checkpointer_guard.desktop.app")
        desktop.main = lambda: self.fail("desktop started")
        with patch.dict(sys.modules, {desktop.__name__: desktop}), patch.object(claude_hook, "main") as hook, \
                patch.object(sys, "argv", [str(script), "--claude-hook"]), patch.object(sys, "path", list(sys.path)):
            runpy.run_path(str(script), run_name="__main__")
        hook.assert_called_once_with()


class Checkpoints(Folder):
    def setUp(self):
        super().setUp()
        self.source = self.root / "test.blend"
        self.source.write_bytes(b"0")
        self.folder = self.root / "copies"
        self.folder.mkdir()

    def versions(self):
        return sorted(p.read_bytes() for p in self.folder.glob("*/periodic-*/project"))

    def test_restart_keeps_older_versions(self):
        store = data.Store(self.source, self.folder)
        for value in (b"1", b"2", b"3"):
            self.source.write_bytes(value)
            store.save(3, False)
        for _ in range(3):
            self.assertIsNone(data.Store(self.source, self.folder).save(3, False))
        self.assertEqual(self.versions(), [b"1", b"2", b"3"])
        self.source.write_bytes(b"4")
        self.assertIsNotNone(data.Store(self.source, self.folder).save(3, False))
        self.assertEqual(self.versions(), [b"2", b"3", b"4"])

    def test_restart_never_trusts_a_damaged_copy(self):
        data.Store(self.source, self.folder).save(3, False)
        next(self.folder.glob("*/periodic-*/project")).write_bytes(b"x")
        self.assertIsNotNone(data.Store(self.source, self.folder).save(3, False))

    def test_changing_source_leaves_no_partial_copy(self):
        manager = cp.Manager(self.source, self.folder)
        copy = cp.shutil.copyfileobj

        def racing(src, dst, size):
            copy(src, dst, size)
            self.source.write_bytes(b"changed while copying")
        with patch.object(cp.shutil, "copyfileobj", racing), self.assertRaises(ValueError):
            manager.save()
        self.assertEqual(manager.entries(), [])
        self.assertEqual(cp.inspect(manager.save()), "verified")

    def test_log_written_during_read_is_read_again(self):
        log = self.root / "run.jsonl"
        log.write_bytes(b'{"version":1,"start":1,"end":3,"step":1}\n')
        read, calls = data.monitor.read, []

        def racing(path):
            result = read(path)
            if not calls:
                with path.open("ab") as out:
                    out.write(b'{"frame":1,"seconds":1}\n')
            calls.append(path)
            return result
        with patch.object(data.monitor, "read", racing):
            self.assertEqual(data.read_log(log)[1]["completed"], 1)
        self.assertEqual(len(calls), 2)


@unittest.skipUnless(harness.tk, "Tk unavailable")
class Window(harness.Workspace):
    wait = harness.NativeWindow.wait

    def setUp(self):
        super().setUp()
        try:
            self.root = harness.tk.Tk()
        except harness.tk.TclError:
            self.skipTest("Tk display unavailable")
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *e: self.errors.append(e)
        with patch("checkpointer_guard.desktop.app.read_provider", side_effect=ValueError), \
                patch("checkpointer_guard.desktop.motion.decoder", return_value=None):
            self.app = harness.Desktop(self.root, self.path)
            self.wait()
        self.addCleanup(self.app.close)

    def test_periodic_copies_survive_a_failure(self):
        a = self.app
        source = self.folder / "test.txt"
        source.write_text("synthetic")
        a.store = data.Store(source, self.folder)
        a.schedule()
        a.history_rows = rows = [object()]
        a.page = 5
        with patch.object(a.store, "save", side_effect=ValueError), patch.object(a.toast, "show") as toast:
            for _ in range(2):
                a.save_copy(False)
                self.wait()
                self.assertIsNotNone(a.period)
            toast.assert_called_once()  # one notice for a series of failures
        self.assertIs(a.history_rows, rows)
        self.assertEqual(a.notice, "Periodic copy failed · will try again")
        a.save_copy(False)
        self.wait()
        self.assertFalse(a.period_failed)
        self.assertEqual(a.history_rows[0][3], "verified")
        a.stop_period()
        with patch.object(a.store, "save", side_effect=ValueError):
            a.save_copy(False)
            self.wait()
        self.assertIsNone(a.period)  # never re-enabled once the user stopped it

    def test_render_watch_survives_brief_failures_only(self):
        a = self.app
        a.log = self.folder / "run.jsonl"
        a.log.write_bytes(b'{"version":1,"start":1,"end":3,"step":1}\n{"frame":1,"seconds":1}\n')
        a.read_render()
        self.wait()
        shown = a.render
        a.motion.visible = True
        with patch("checkpointer_guard.desktop.app.read_log", side_effect=ValueError):
            for _ in range(2):
                a.read_render(True)
                self.wait()
                self.assertIs(a.render, shown)
                self.assertIsNotNone(a.watch_id)
            a.read_render(True)
            self.wait()
        self.assertIsNone(a.render)
        self.assertIsNone(a.watch_id)


if __name__ == "__main__":
    unittest.main()
