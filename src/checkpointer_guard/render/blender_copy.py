"""Experimental background-only Blender save-copy checkpoint. No registration."""
import os
import runpy
from pathlib import Path
from uuid import uuid4

_files = runpy.run_path(str(Path(__file__).with_name("assets.py")))
_busy = False


def checkpoint(bpy, destination):
    """Called synchronously by an isolated Blender test on the main thread."""
    global _busy
    if _busy or not bpy.app.background:
        raise ValueError("Requires an idle background test")
    if not destination.is_dir() or destination.resolve() != destination:
        raise ValueError("Use a private absolute directory")
    original = bpy.data.filepath
    before = _files["stamp"](Path(original)) if original else None
    final = destination / ("copy-" + uuid4().hex)
    stage = final.with_suffix(".partial")
    _busy = True
    try:
        stage.mkdir(mode=0o700)
        payload = stage / "scene.blend"
        result = bpy.ops.wm.save_as_mainfile(filepath=str(payload), copy=True,
                                            relative_remap=True, check_existing=True)
        if (result != {"FINISHED"} or bpy.data.filepath != original
                or (original and before != _files["stamp"](Path(original)))):
            raise ValueError("Save-copy cancelled or source changed")
        if payload.is_symlink() or not payload.is_file() or not payload.stat().st_size:
            raise ValueError("Missing checkpoint")
        with payload.open("r+b") as stream:
            os.fsync(stream.fileno())
        digest = _files["sha"](payload)
        with (stage / "sha256").open("xb") as stream:
            stream.write(digest.encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        stage.rename(final)
        return final / payload.name
    finally:
        _busy = False
