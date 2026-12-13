"""Only for the disposable Phase 10 runner, executed inside Blender."""
import json
import os
from pathlib import Path
import runpy
import sys
import time

import bpy

root = Path(os.environ["CHECKPOINTER_DISPOSABLE"])
mode = sys.argv[sys.argv.index("--")+1]
assert bpy.app.background and not bpy.data.filepath and root.resolve() == Path.cwd()
source = root / "fixture.blend"
if mode == "create":
    assert not source.exists()
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 1
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 32
    scene.render.resolution_percentage = 100
    scene.frame_start, scene.frame_end = 1, 4
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(root / "frames" / "####")
    cube = bpy.data.objects["Cube"]
    for n in (1, 4):
        cube.location.x = n/3
        cube.keyframe_insert(data_path="location", frame=n)
    bpy.ops.wm.save_as_mainfile(filepath=str(source))
    sys.exit(0)

bridge = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                            "src/checkpointer_guard/render/bridge.py"))
loaded = bridge["load_saved"](source)
assert loaded[0]
scene = bpy.context.scene
assert scene.frame_start == 1 and scene.frame_end == 4
assert scene.render.resolution_x == scene.render.resolution_y == 32
assert scene.cycles.samples == 1 and scene.cycles.device == "CPU"
assert Path(scene.render.filepath) == root / "frames" / "####"

if mode == "interrupt":
    bridge["install"](root / "events", loaded)

    def stop_after_three(scene, *args):
        if scene.frame_current == 3:
            # Simulate loss of this background worker without a terminal event.
            (root / "paused").touch()
            for _ in range(300):
                if (root / "release").exists():
                    os._exit(19)
                time.sleep(.05)
            os._exit(20)

    bpy.app.handlers.render_write.append(stop_after_three)
    bpy.ops.render.render(animation=True)
    raise RuntimeError("Interruption did not fire")

elif mode == "recover":
    request = json.loads((root / "request").read_text())
    assert request == dict(key=loaded[0], frames=[2, 3, 4])
    for n in request["frames"]:
        output = root / "recovered" / ("%04d.png" % n)
        assert not output.exists()
        scene.frame_set(n)
        scene.render.filepath = str(output)
        assert bpy.ops.render.render(write_still=True) == {"FINISHED"}

elif mode == "measure":
    scene.render.filepath = str(root / "bench" / "####")
    handlers = [getattr(bpy.app.handlers, "render_"+name)
                for name in ("init", "write", "complete", "cancel")]
    timings = {"plain": [], "guard": []}
    bpy.ops.render.render(animation=True)
    for index, kind in enumerate(("plain", "guard", "guard", "plain") * 2):
        saved = [list(h) for h in handlers]
        if kind == "guard":
            bridge["install"](root / ("bench-%d" % index), loaded)
        start = time.perf_counter()
        assert bpy.ops.render.render(animation=True) == {"FINISHED"}
        timings[kind].append(1000 * (time.perf_counter()-start))
        for h, entries in zip(handlers, saved):
            h[:] = entries
    (root / "timings").write_text(json.dumps(timings))
else:
    raise ValueError("Unexpected mode")
