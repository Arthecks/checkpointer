import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from checkpointer_guard.core import digest
from checkpointer_guard.render.assets import Dependencies
from checkpointer_guard.render.blender_copy import checkpoint


class CopySafety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source.blend"
        self.source.write_bytes(b"unchanged")
        self.save = Mock()
        self.bpy = NS(app=NS(background=True), data=NS(filepath=str(self.source)),
                      ops=NS(wm=NS(save_as_mainfile=self.save)))

    def test_background_only(self):
        self.bpy.app.background = False
        with self.assertRaises(ValueError):
            checkpoint(self.bpy, self.root)
        self.save.assert_not_called()

    def test_cancel_missing_payload_and_space_failure(self):
        for result in ({"CANCELLED"}, {"FINISHED"}):
            self.save.return_value = result
            with self.assertRaises(ValueError):
                checkpoint(self.bpy, self.root)
        self.save.side_effect = self.write
        with patch("os.fsync", side_effect=OSError(28, "full")), self.assertRaises(OSError):
            checkpoint(self.bpy, self.root)
        self.assertEqual(len(list(self.root.glob("copy-*.partial"))), 3)
        self.assertFalse(any(not p.suffix for p in self.root.glob("copy-*")))
        self.assertEqual(self.source.read_bytes(), b"unchanged")

    def write(self, filepath, copy, relative_remap, check_existing):
        self.assertTrue(copy and relative_remap and check_existing)
        with Path(filepath).open("xb") as out:
            out.write(b"edited")
        return {"FINISHED"}

    def test_recursive_save_ignored_and_next_copy_independent(self):
        def nested(**kwargs):
            with self.assertRaises(ValueError):
                checkpoint(self.bpy, self.root)
            return self.write(**kwargs)

        self.save.side_effect = nested
        first = checkpoint(self.bpy, self.root)
        second = checkpoint(self.bpy, self.root)
        self.assertEqual(self.save.call_count, 2)
        self.assertNotEqual(first, second)
        self.assertEqual(digest(first), (first.parent / "sha256").read_text())
        self.assertEqual(self.source.read_bytes(), b"unchanged")

    def test_changed_active_file_prevents_publication(self):
        def switch(**kwargs):
            self.bpy.data.filepath = kwargs["filepath"]
            return self.write(**kwargs)

        self.save.side_effect = switch
        with self.assertRaises(ValueError):
            checkpoint(self.bpy, self.root)
        self.assertTrue(next(self.root.glob("copy-*")).suffix == ".partial")

    def test_relative_remap_and_absolute_reference_share_a_digest(self):
        nested = self.root / "child"
        nested.mkdir()
        paths = [self.source, nested / ".." / self.source.name]
        self.assertEqual(Dependencies(paths).digest, Dependencies([self.source]).digest)
