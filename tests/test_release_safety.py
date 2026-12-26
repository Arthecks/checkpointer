"""Failure injection uses synthetic files and isolated child processes only."""
import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard.render import checkpoints as cp


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "test.blend"
        self.source.write_bytes(b"previous")
        self.manager = cp.Manager(self.source, self.root, keep=1)
        self.manual = self.manager.save(True)
        self.old = self.manager.save()
        self.source.write_bytes(b"changed")

    def protected(self):
        for folder in self.old, self.manual:
            self.assertEqual(cp.inspect(folder), "verified")
            self.assertEqual((folder / "project").read_bytes(), b"previous")
        self.assertEqual(self.source.read_bytes(), b"changed")

    def test_out_of_space_before_staging(self):
        with patch.object(cp.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(OSError):
                self.manager.save()
        self.assertEqual(len(self.manager.entries()), 2)
        self.protected()

    def test_disk_full_mid_write(self):
        def partial(src, dst, size):
            dst.write(src.read(3))
            raise OSError(errno.ENOSPC, "full")
        with patch.object(cp.shutil, "copyfileobj", partial), self.assertRaises(OSError):
            self.manager.save()
        self.assertEqual(len(self.manager.entries()), 2)  # no partial copy left on a full disk
        self.protected()

    def test_receipt_failure_preserves_previous(self):
        original = cp.sync_write

        def full(path, data):
            if path.suffix == ".owner":
                raise OSError(errno.ENOSPC, "full")
            original(path, data)

        with patch.object(cp, "sync_write", full), self.assertRaises(OSError):
            self.manager.save()
        self.protected()
        self.assertEqual(list(self.manager.audit().values()).count("verified"), 3)

    def test_corruption_after_publication_blocks_rotation(self):
        original = cp.sync_write

        def corrupt(path, data):
            original(path, data)
            if path.suffix == ".owner":
                (path.with_suffix("") / "project").write_bytes(b"damage")

        with patch.object(cp, "sync_write", corrupt), self.assertRaises(ValueError):
            self.manager.save()
        self.assertIn("corrupt", self.manager.audit().values())
        self.protected()

    def test_replaced_store(self):
        self.manager.root.rename(self.root / "moved")
        self.manager.root.mkdir()
        with self.assertRaises(ValueError):
            self.manager.save()
        self.assertFalse(list(self.manager.root.iterdir()))

    def test_hard_linked_source(self):
        os.link(self.source, self.root / "another")
        with self.assertRaises(ValueError):
            self.manager.save()
        self.protected()

    def test_abrupt_exit_at_publication_boundaries(self):
        code = """
from pathlib import Path
import sys, os
from checkpointer_guard.render import checkpoints as cp
source = Path(sys.argv[1])
manager = cp.Manager(source, source.parent, keep=1)
original = cp.sync_write
def stop(path, data):
    if path.name == sys.argv[2] or path.suffix == sys.argv[2]:
        os._exit(23)
    original(path, data)
cp.sync_write = stop
manager.save()
"""
        for boundary in ("sha256", ".owner"):
            child = subprocess.run([sys.executable, "-B", "-c", code, str(self.source), boundary],
                                   env=dict(os.environ, PYTHONPATH=str(Path(cp.__file__).resolve().parents[2])),
                                   cwd=self.root, timeout=15)
            self.assertEqual(child.returncode, 23)
            self.protected()
        states = list(self.manager.audit().values())
        self.assertEqual(states.count("incomplete"), 1)
        self.assertEqual(states.count("verified"), 3)
        self.assertEqual(cp.inspect(self.manager.save()), "verified")
        self.assertEqual(cp.inspect(self.manual), "verified")
