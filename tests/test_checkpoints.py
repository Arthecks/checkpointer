import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from checkpointer_guard.render.checkpoints import Manager, inspect
from checkpointer_guard.render.lease import lease


class Checkpoints(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "çalışma.blend"
        self.path.write_bytes(b"saved")
        self.m = Manager(self.path, self.path.parent, 1)

    def test_rotation_and_integrity(self):
        manual = self.m.save(True)
        old = self.m.save()
        self.assertIsNone(self.m.save())
        self.path.write_bytes(b"changed")
        new = self.m.save()
        self.assertFalse(old.exists())
        self.assertEqual(inspect(manual), "verified")
        (new / "project").write_bytes(b"bad")
        self.assertEqual(inspect(new), "corrupt")
        self.assertEqual(self.path.read_bytes(), b"changed")

    def test_power_loss_and_full_disk(self):
        old = self.m.save()
        self.path.write_bytes(b"new saved data")
        for error in (OSError(28, "disk full"), KeyboardInterrupt()):
            with patch("os.fsync", side_effect=error), self.assertRaises(type(error)):
                self.m.save()
        self.assertEqual(list(self.m.audit().values()).count("incomplete"), 2)
        self.assertEqual(inspect(old), "verified")

    def test_busy_and_changed_source(self):
        with lease(self.m.root / ".lock"), self.assertRaises(OSError):
            self.m.save()
        with patch("shutil.copyfileobj", side_effect=lambda a,b,c: self.path.write_bytes(b"other")), self.assertRaises(ValueError):
            self.m.save()
        self.assertEqual(list(self.m.audit().values()), ["incomplete"])

    def test_interval(self):
        with self.assertRaises(ValueError):
            next(self.m.watch(0))
        stream = self.m.watch(12)
        next(stream)
        self.path.write_bytes(b"next")
        with patch("time.sleep") as sleep:
            next(stream)
            sleep.assert_called_once_with(12)
