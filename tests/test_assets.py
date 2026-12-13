import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from checkpointer_guard.render.assets import Dependencies


class Assets(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name).resolve() / "image.png"
        self.file.write_bytes(b"data")

    def test_duplicate_paths_and_frame_checks_avoid_rereads(self):
        with patch("checkpointer_guard.render.assets.sha", return_value="a" * 64) as sha:
            assets = Dependencies([self.file, self.file])
            for _ in range(100):
                self.assertTrue(assets.unchanged())
            sha.assert_called_once_with(self.file)

    def test_probe_uses_content_even_with_restored_timestamp(self):
        before = Dependencies([self.file])
        info = self.file.stat()
        self.file.write_bytes(b"edit")
        os.utime(self.file, ns=(info.st_atime_ns, info.st_mtime_ns))
        self.assertNotEqual(before.digest, Dependencies([self.file]).digest)

    def test_missing_directory_or_unresolved_dependency(self):
        before = Dependencies([self.file])
        self.file.unlink()
        self.assertFalse(before.unchanged())
        for path in (self.file, self.file.parent, Path("relative")):
            with self.assertRaises((OSError, ValueError)):
                Dependencies([path])
