import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

from checkpointer_guard.cli import main
from checkpointer_guard import render


def call(*args):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(map(str, args)))
    if code:
        raise AssertionError(code)
    return json.loads(out.getvalue())


class RenderCLI(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "test.blend"
        self.project.write_bytes(b"synthetic")

    def test_missing_original_audit(self):
        args = ("checkpoint", self.project, self.root)
        backup = Path(call(*args, "--milestone"))
        self.project.unlink()
        self.assertEqual(call(*args, "--audit"), {backup.name: "verified"})

    def test_portable_discovery(self):
        binary = self.root / "Blender 4.2" / "blender.exe"
        binary.parent.mkdir()
        binary.touch()
        self.assertIn(str(binary.resolve()), call("blender-detect", "--root", self.root))

    def test_mock_42_handlers_and_cli(self):
        handlers = NS(render_init=[], render_write=[], render_cancel=[], render_complete=[])
        settings = NS(engine="BLENDER_EEVEE_NEXT", resolution_x=32, resolution_y=32,
                      resolution_percentage=100, film_transparent=False, use_border=False,
                      pixel_aspect_x=1, pixel_aspect_y=1, use_multiview=False,
                      image_settings=NS(file_format="PNG", color_mode="RGB", color_depth="8"),
                      frame_path=lambda frame: str(self.root / f"{frame:04d}.png"))
        scene = NS(name="Scene", frame_start=1, frame_end=3, frame_step=2, render=settings,
                   view_settings=NS(view_transform="AgX", look="None", exposure=0, gamma=1),
                   frame_current=1)
        bpy = NS(app=NS(version_string="4.2.0", handlers=handlers),
                 data=NS(filepath=str(self.project), is_dirty=False))
        with patch.dict(sys.modules, bpy=bpy):
            adapter = runpy.run_path(str(Path(render.__file__).with_name("bridge.py")))
        log = self.root / "run"
        adapter["install"](log)
        handlers.render_init[0](scene)
        try:
            handlers.render_write[0](scene)
            self.assertEqual(call("render-status", log)["remaining"], 1)
        finally:
            handlers.render_cancel[0](scene)
        self.assertEqual(call("render-status", log)["status"], "cancelled")
        result = call("render-plan", self.root, log)
        self.assertFalse(result["restarted"])
        self.assertEqual(result["render"], [1, 3])
