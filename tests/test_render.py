import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from checkpointer_guard.core import digest
from checkpointer_guard.render.lease import lease
from checkpointer_guard.render.monitor import read
from checkpointer_guard.render.recovery import plan


def image(pixel=0):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes([0, pixel, 0, 0]))) + chunk(b"IEND", b""))


class Render(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / "events"
        self.lock = self.root / "events.lock"
        self.key = "a" * 64
        self.emit(version=1, start=1, end=6, step=1, fingerprint=self.key)
        self.one = self.root / "0001.png"
        self.one.write_bytes(image())
        self.emit(frame=1, seconds=2, sha256=digest(self.one))

    def emit(self, **event):
        with self.log.open("a") as f:
            print(json.dumps(event), file=f)

    def test_live_progress(self):
        with lease(self.lock):
            self.emit(frame=2, seconds=4)
            summary = read(self.log)[0]
            self.assertEqual(summary["status"], "running")
            self.assertEqual(summary["eta_seconds"], 12)
            self.assertEqual(summary["average_seconds"], 3)
            self.assertTrue(summary["estimated_finish_utc"])
            with self.assertRaises(ValueError):
                plan(self.root, self.log, self.key)

    def test_abrupt_process_exit_and_partial_event(self):
        code = """import os,sys
from pathlib import Path
from checkpointer_guard.render.lease import lease
with lease(Path(sys.argv[1])):
    with open(sys.argv[2], 'ab') as out:
        out.write(b'{"frame":2')
    os._exit(7)
"""
        child = subprocess.run([sys.executable, "-B", "-c", code, self.lock, self.log])
        self.assertEqual(child.returncode, 7)
        summary = read(self.log)[0]
        self.assertEqual(summary["status"], "unexpected_exit")
        self.assertEqual(summary["completed"], 1)

    def test_recovery(self):
        self.emit(status="cancelled")
        for i, content in enumerate([b"", image()[:-5], image()[:-1] + b"x", image()], 2):
            (self.root / f"{i:04d}.png").write_bytes(content)
        dest = self.root / "new"
        result = plan(self.root, self.log, self.key, dest)
        self.assertEqual(list(result["states"].values()),
                         ["verified", "empty", "incomplete", "corrupt", "unrecorded", "missing"])
        self.assertEqual(result["render"], [2,3,4,5,6])
        self.assertEqual((dest / self.one.name).read_bytes(), self.one.read_bytes())
        with self.assertRaises(FileExistsError):
            plan(self.root, self.log, self.key, dest)

    def test_changed_settings_and_valid_substitution(self):
        self.emit(status="complete")
        self.assertEqual(read(self.log)[0]["status"], "incomplete")
        for current in (None, "b" * 64):
            self.assertFalse(plan(self.root, self.log, current)["reuse"])
        self.one.write_bytes(image(42))
        self.assertEqual(plan(self.root, self.log, self.key)["states"][1], "hash_mismatch")

    def test_unknown_and_duplicate(self):
        self.assertEqual(read(self.log)[0]["status"], "unknown")
        self.emit(frame=1, seconds=2)
        with self.assertRaises(ValueError):
            read(self.log)

    def test_mixed_or_ambiguous_events_are_rejected(self):
        base = self.log.read_bytes()
        for invalid in (b'{"status":"complete","frame":2}', b'{"frame":2,"frame":3,"seconds":1}'):
            self.log.write_bytes(base + invalid + b"\n")
            with self.assertRaises(ValueError):
                plan(self.root, self.log, self.key)
