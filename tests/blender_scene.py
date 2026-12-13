"""Disposable background smoke scene. Invoked only by the smoke runner."""
import os
import sys
import runpy
from pathlib import Path

import bpy

root = Path(os.environ["CHECKPOINTER_DISPOSABLE"])
modules = Path(__file__).resolve().parents[1] / "src" / "checkpointer_guard" / "render"
checkpoint = runpy.run_path(str(modules / "blender_copy.py"))["checkpoint"]
copies = root / "backups"
scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.samples = 1
scene.cycles.device = "CPU"
scene.cycles.use_denoising = False
scene.render.resolution_x = scene.render.resolution_y = 32
scene.render.resolution_percentage = 100
scene.frame_start, scene.frame_end = 1, 2
scene.render.image_settings.file_format = "PNG"
scene.render.filepath = str(root / "####")
if not (root / "tiny.blend").exists():
    copies.mkdir()
    assert not bpy.data.filepath
    scene["state_marker"] = "untitled"
    untitled = checkpoint(bpy, copies)
    assert not bpy.data.filepath
    (root / "untitled").write_text(untitled.parent.name)
    texture = bpy.data.images.new("test", width=4, height=4)
    texture.filepath_raw = str(root / "texture.png")
    texture.file_format = "PNG"
    texture.save()
    texture.use_fake_user = True
    material = bpy.data.materials.new("Shared")
    library = str(root / "assets.blend")
    bpy.data.libraries.write(library, {material}, fake_user=True)
    with bpy.data.libraries.load(library, link=True) as (src, dst):
        dst.materials = ["Shared"]
    bpy.context.object.data.materials.append(dst.materials[0])
    bpy.ops.wm.save_as_mainfile(filepath=str(root / "tiny.blend"))
    sys.exit(0)
bridge = runpy.run_path(str(modules / "bridge.py"))
loaded = bridge["load_saved"](root / "tiny.blend")
key, deps, _ = loaded
scene = bpy.context.scene
if not key:
    bridge["dependencies"]()
assert key
assert {root / "texture.png", root / "assets.blend"} <= set(deps.files)
(root / "current").write_text(key)
bridge["install"](root / "events", loaded)
bpy.ops.render.render(animation=True)
for asset in (root / "texture.png", root / "assets.blend"):
    original_bytes = asset.read_bytes()
    try:
        asset.write_bytes(original_bytes + b"changed")
        assert not deps.unchanged()
        changed = bridge["fingerprint"](scene, fresh=True)
        assert changed and changed != key
        (root / (asset.name + ".key")).write_text(changed)
    finally:
        asset.write_bytes(original_bytes)
assert bridge["fingerprint"](scene, fresh=True) == key
scene.render.resolution_x = 64
assert bridge["fingerprint"](scene, fresh=True) != key
original = bpy.data.filepath
saved = []
for size in (64, 96):
    scene.render.resolution_x = size
    scene["state_marker"] = size
    bpy.data.objects["Cube"].location.x = size / 8
    saved.append((size, checkpoint(bpy, copies)))
    assert bpy.data.filepath == original
assert saved[0][1] != saved[1][1]
for size, copy_path in saved:
    bpy.ops.wm.open_mainfile(filepath=str(copy_path), use_scripts=False)
    assert bpy.context.scene.render.resolution_x == size
    assert bpy.context.scene["state_marker"] == size
    assert bpy.data.objects["Cube"].location.x == size / 8
    assert {root / "texture.png", root / "assets.blend"} <= set(bridge["dependencies"]().files)
untitled = copies / (root / "untitled").read_text() / "scene.blend"
bpy.ops.wm.open_mainfile(filepath=str(untitled), use_scripts=False)
assert bpy.context.scene["state_marker"] == "untitled"
print("UNSAVED COPY AND ASSETS VERIFIED")
print("SMOKE", bpy.app.version_string)
