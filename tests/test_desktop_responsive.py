"""Responsive desktop regression tests using the isolated polish harness."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import test_desktop_polish as harness
else:
    import test_desktop_polish as harness


@unittest.skipUnless(harness.tk, "Tk required")
class ResponsiveUI(unittest.TestCase):
    setUp = harness.GlassUI.setUp
    pump = harness.GlassUI.pump
    wait_for_light = harness.GlassUI.wait_for_light

    def test_layout_matrix(self):
        a = self.app
        a.store = SimpleNamespace(source=Path("Çalışma.blend"))
        a.history_rows = [(datetime.now(), "Milestone", 1024, "verified")]*18
        for dpi, w, h in [(96, 560, 460), (120, 1020, 675), (144, 1440, 900)]:
            self.root.tk.call("tk", "scaling", dpi/72)
            a.viewport(w, h)
            for lang in ("en", "tr"):
                a.change(language=lang)
                for page in range(6):
                    a.goto(page)
                    with self.subTest(page=page, lang=lang, dpi=dpi):
                        boxes = []
                        for item in a.c.find_all():
                            if a.c.type(item) != "text":
                                continue
                            text = a.c.itemcget(item, "text")
                            if not text:
                                continue
                            x, y, end, bottom = a.c.bbox(item)
                            self.assertTrue(a.layout.inset <= x < end <= 1080+a.layout.extra
                                            and 0 <= y < bottom <= 675+a.layout.down, text)
                            for l, t, r, b, label in boxes:
                                self.assertTrue(min(end,r)-max(x,l) <= 2 or min(bottom,b)-max(y,t) <= 1,
                                                (text, label))
                            boxes.append((x, y, end, bottom, text))
                        for cx, cy, width, height, _, tag in a.actions:
                            if tag or height == 28:
                                label = next(b for b in boxes if b[0] <= cx <= b[2] and b[1] <= cy <= b[3])
                                self.assertLessEqual(label[2]-label[0]+8, width, label)

    def test_quick_selection_and_horizontal_fade(self):
        a = self.app
        a.goto(4)
        with patch.object(a.c, "winfo_viewable", return_value=True):
            a.motion.show(True)
            for page in (5, 3, 5, 4):
                start = a.nav_y
                a.goto(page)
                self.assertAlmostEqual(a.nav_y, start, delta=3)
                self.pump(35)
            self.wait_for_light()
            self.assertEqual(a.c.coords("marker"), list(a.actions[4][:2]))
            a.hover(SimpleNamespace(x=89, y=128))
            self.wait_for_light()
            pos = a.c.coords("reflection")
            self.assertTrue(pos)
            a.hover(SimpleNamespace(x=89, y=145))
            self.assertIsNone(a.paint_id)
            self.assertEqual(pos, a.c.coords("reflection"))
            a.fade_light()
            self.pump(65)
            self.assertTrue(a.light)
            self.wait_for_light()
            self.assertFalse(a.c.find_withtag("reflection"))

    def test_window_preferences(self):
        prefs = harness.Settings(width=1012, height=578, maximized=True)
        prefs.save(self.path)
        self.assertEqual(harness.Settings.load(self.path), prefs)
        for invalid in ({"height": 0}, {"width": True}, {"maximized": 1}):
            with self.assertRaises(ValueError):
                harness.Settings(**invalid)
