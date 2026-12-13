import os
import shutil
import tempfile
import unittest
from pathlib import Path

from checkpointer_guard.render.checkpoints import Manager, inspect


class Retention(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "input"
        self.source.write_bytes(b"saved")
        self.manager = Manager(self.source, self.source.parent, keep=1)
        self.first = self.manager.save()

    def rotate(self):
        self.source.write_bytes(b"next")
        self.manager.save()

    def test_valid_foreign_copy_and_copied_receipt_survive(self):
        foreign = self.manager.root / ("periodic-1-" + "b" * 32)
        shutil.copytree(self.first, foreign)
        shutil.copyfile(self.first.with_suffix(".owner"), foreign.with_suffix(".owner"))
        self.rotate()
        self.assertEqual(inspect(foreign), "verified")
        self.assertFalse(self.first.exists())

    def test_missing_receipt_preserves_legacy_backups(self):
        self.first.with_suffix(".owner").unlink()
        self.rotate()
        self.assertEqual(inspect(self.first), "verified")

    def test_replaced_payload_and_matching_digest_are_not_owned(self):
        from checkpointer_guard.core import digest
        payload = self.first / "project"
        payload.write_bytes(b"unrelated")
        (self.first / "sha256").write_bytes(digest(payload).encode())
        self.rotate()
        self.assertEqual(payload.read_bytes(), b"unrelated")

    def test_hard_link_blocks_cleanup(self):
        os.link(self.first / "project", self.source.parent / "alias")
        self.rotate()
        self.assertEqual(inspect(self.first), "unsafe")
