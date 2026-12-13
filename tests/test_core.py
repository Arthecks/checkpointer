import unittest
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from checkpointer_guard.core import budget, snapshot, scan_frames

class CoreTests(unittest.TestCase):
    def test_budget(self):
        for used, expected in [("0","ok"),("79","ok"),("80","warn"),("100","stop"),("101","stop")]:
            self.assertEqual(budget(D(used), D(100)), expected)
    def test_invalid_budget(self):
        for value in ("NaN", "-1", "Infinity"):
            with self.assertRaises(ValueError):
                budget(D(value), D(100))
    def test_snapshot(self):
        with TemporaryDirectory() as d:
            p = Path(d)/"project.blend"
            p.write_bytes(b"original")
            a = snapshot(p, Path(d)/"backups")
            p.write_bytes(b"updated")
            b = snapshot(p, Path(d)/"backups")
            self.assertEqual(a.read_bytes(), b"original")
            self.assertEqual(b.read_bytes(), b"updated")
            self.assertNotEqual(a,b)
    def test_frames(self):
        with TemporaryDirectory() as d:
            p = Path(d)
            (p/"0001.png").write_bytes(b"unverified")
            (p/"0002.png").touch()
            self.assertEqual(scan_frames(p,1,3), {"missing":[3],"empty":[2],"present_unverified":[1]})
            with self.assertRaises(ValueError):
                scan_frames(p,1,3,"same.png")
