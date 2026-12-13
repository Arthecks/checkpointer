"""UI polish coverage with a disposable configuration and no provider access."""
import json
from datetime import datetime
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from checkpointer_guard.desktop.language import date_label, search_key, translate
from checkpointer_guard.desktop.data import Settings

try:
    import tkinter as tk
    from checkpointer_guard.desktop.app import Desktop
    from checkpointer_guard.desktop.sheets import Sheet
except ImportError:
    tk = None


class Languages(unittest.TestCase):
    def test_migration_and_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "prefs.json"
            path.write_text('{"keep": 4, "motion": false}')
            self.assertEqual(Settings.load(path), Settings(False, keep=4))
            for lang in ("tr", "en"):
                prefs = Settings(False, keep=4, language=lang)
                prefs.save(path)
                self.assertEqual(Settings.load(path), prefs)
            with self.assertRaises(ValueError):
                Settings(language="invalid")

    def test_turkish_search_dates_and_templates(self):
        self.assertEqual(search_key("İZİN Işığı"), search_key("izin ışığı"))
        self.assertEqual(date_label(datetime(2026, 2, 7), "tr"), "07 Şub")
        self.assertEqual(translate("tr", "{done} of {total} frames", done=7, total=24),
                         "7 / 24 kare")
        self.assertEqual(translate("en", "Language"), "Language")


@unittest.skipUnless(tk, "Tk required")
class GlassUI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("Display unavailable")
        self.root.withdraw()
        self.path = Path(tmp.name)/"prefs.json"
        self.errors = []
        self.root.report_callback_exception = lambda *exc: self.errors.append(exc)
        with patch("checkpointer_guard.desktop.app.read_provider", side_effect=ValueError), \
                patch("checkpointer_guard.desktop.motion.decoder", return_value=None):
            self.app = Desktop(self.root, self.path)
            self.pump(150)
        self.addCleanup(self.app.close)

    def pump(self, ms):
        done = tk.BooleanVar(self.root)
        self.root.after(ms, lambda: done.set(True))
        self.root.wait_variable(done)
        self.assertEqual(self.errors, [])

    def wait_for_light(self):
        # First use builds the ribbon images before the 130 ms tween starts.
        deadline = time.monotonic() + 2
        while self.app.paint_id or self.app.motion.tweens:
            if time.monotonic() >= deadline:
                self.fail("Canvas animation did not settle")
            self.pump(10)

    def sheet(self, action, interact):
        def handle():
            try:
                interact(self.app.dialog)
            finally:
                if self.app.dialog and not self.app.dialog.done.get():
                    self.app.dialog.finish()
        self.root.after(20, handle)
        value = action()
        self.assertEqual(self.errors, [])
        self.assertIsNone(self.app.dialog)
        return value

    def test_switch_without_restart_and_search(self):
        self.app.goto(5)
        self.sheet(self.app.choose_language, lambda d: (d.move(1), d.accept()))
        self.assertEqual(Settings.load(self.path).language, "tr")
        self.assertEqual(self.app.tr("Settings"), "Ayarlar")
        def select(d):
            d.field.insert(0, "KAYIT")
            d.choices(True)
            d.accept()
        self.sheet(self.app.jump, select)
        self.assertEqual(self.app.page, 3)
        self.sheet(self.app.choose_language, lambda d: (d.move(-1), d.accept()))
        self.assertEqual(Settings.load(self.path).language, "en")

    def test_bounds_numeric_step_and_cancel(self):
        def handle(d):
            d.field.delete(0, "end")
            d.field.insert(0, "10000")
            d.accept()
            self.assertFalse(d.done.get())
            d.move(-1)
            d.accept()
        self.sheet(lambda: self.app.edit("keep", "Periodic copies", 1000), handle)
        self.assertEqual(self.app.prefs.keep, 1000)
        result = self.sheet(lambda: Sheet(self.app, "Milestone", "İğüşöç"*160, confirm=True).show(),
                            lambda d: d.key(SimpleNamespace(keysym="Escape")))
        self.assertIsNone(result)

    def test_option_rows_clear_buttons_and_wrapped_lines_keep_indent(self):
        for count in range(1, 8):
            def check(d, count=count):
                boxes = [(y-h/2, y+h/2) for _, y, _, h, *_ in self.app.actions]
                rows, buttons = boxes[d.fixed:], boxes[:d.fixed]
                self.assertEqual(len(rows), count)
                for top, bottom in rows:
                    for b_top, b_bottom in buttons:
                        self.assertTrue(bottom <= b_top or top >= b_bottom, (count, top, b_top))
            self.sheet(lambda: Sheet(self.app, "Integrations",
                                     options=[f"Option {i}" for i in range(count)]).show(), check)
        sheet = Sheet(self.app, "Integrations")
        lines = sheet.wrap("   › " + "Connect the limit alert to see when a usage limit stops a reply. "*3)
        self.assertGreater(len(lines), 2)
        hang = " " * round(sheet.font.measure("   › ") / sheet.font.measure(" "))
        for line in lines[1:]:
            self.assertTrue(line.startswith(hang) and not line[len(hang)].isspace(), line)
            self.assertLessEqual(sheet.font.measure(line), 401)
        self.assertEqual(sheet.wrap("plain " * 40)[1][0], "p")

    def test_hover_stops_and_uses_images_only(self):
        a = self.app
        a.goto(4)
        with patch.object(a.c, "winfo_viewable", return_value=True):
            a.motion.show(True)
            a.hover(SimpleNamespace(x=90, y=134))
            self.wait_for_light()
            items = a.c.find_withtag("reflection")
            self.assertTrue(items)
            self.assertTrue(all(a.c.type(i) == "image" for i in items))
            self.assertFalse(a.motion.tweens)
            self.assertIsNone(a.paint_id)
            pos = a.c.coords(items[0])
            a.hover(SimpleNamespace(x=132, y=145))
            self.wait_for_light()
            self.assertNotEqual(pos, a.c.coords(items[0]))
            a.toggle_motion()
            a.hover(SimpleNamespace(x=120, y=134))
            self.assertFalse(a.c.find_withtag("reflection"))
            self.assertIsNone(a.paint_id)
            self.assertFalse(a.motion.tweens)

    def test_layout_both_languages(self):
        a = self.app
        a.history_rows = [(datetime.now(), "Milestone", 8900, "verified")]
        a.store = SimpleNamespace(source=Path("İĞÜŞÖÇışüğçö"*6+".blend"))
        for lang in ("tr", "en"):
            a.change(language=lang)
            for page in range(6):
                a.goto(page)
                labels = [i for i in a.c.find_all() if a.c.type(i)=="text"]
                for i in labels:
                    left, top, right, bottom = a.c.bbox(i)
                    self.assertTrue(0 <= left < right <= 1080 and 0 <= top < bottom <= 675,
                                    (lang, page, a.c.itemcget(i, "text")))
                for x, _, width, _, _, tag in a.actions:
                    if tag:
                        bbox = a.c.bbox(a.c.find_withtag(tag)[-1])
                        self.assertLessEqual(bbox[2]-bbox[0], width)
                self.assertFalse(a.motion.tweens)
