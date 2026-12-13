"""Run inside background Blender before one animation. No persistent hooks."""
import hashlib
import json
import os
import runpy
import time
from contextlib import ExitStack
from pathlib import Path

import bpy

lease = runpy.run_path(str(Path(__file__).with_name("lease.py")))["lease"]
assets = runpy.run_path(str(Path(__file__).with_name("assets.py")))
sha = assets["sha"]


def dependencies():
    paths = list(bpy.utils.blend_paths(absolute=True, packed=False, local=False))
    for library in bpy.data.libraries:
        paths.append(bpy.path.abspath(library.filepath, library=library.parent))
    for image in bpy.data.images:
        if image.packed_file or image.source in ("GENERATED", "VIEWER"):
            continue
        if image.source in ("SEQUENCE", "TILED"):
            raise ValueError("Unsupported image sequence")
        if image.filepath:
            paths.append(bpy.path.abspath(image.filepath, library=image.library))
    return assets["Dependencies"](paths)


def settings(scene):
    render = scene.render
    image = render.image_settings
    view = scene.view_settings
    cycles = getattr(scene, "cycles", None)
    eevee = getattr(scene, "eevee", None)
    return (bpy.app.version_string, scene.name, scene.frame_start, scene.frame_end,
            scene.frame_step, render.engine, render.resolution_x, render.resolution_y,
            render.resolution_percentage, render.film_transparent, render.use_border,
            render.pixel_aspect_x, render.pixel_aspect_y, image.file_format,
            image.color_mode, image.color_depth, view.view_transform, view.look,
            view.exposure, view.gamma, getattr(cycles, "samples", None),
            getattr(cycles, "use_denoising", None), render.use_multiview,
            getattr(eevee, "taa_render_samples", None), getattr(cycles, "max_bounces", None),
            getattr(render, "use_compositing", None), getattr(render, "use_sequencer", None))


def fingerprint(scene, fresh=False, project_hash=None, deps=None):
    if not bpy.data.filepath or (bpy.data.is_dirty and not fresh):
        return None
    deps = deps or dependencies()
    key = (project_hash or sha(Path(bpy.data.filepath)), settings(scene), deps.digest)
    return hashlib.sha256(json.dumps(key).encode()).hexdigest()


def load_saved(source):
    # Some background versions report is_dirty even immediately after loading.
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Use a fresh background process")
    original = assets["stamp"](source)
    before = sha(source)
    result = bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    if ("FINISHED" not in result or sha(source) != before
            or assets["stamp"](source) != original):
        raise ValueError("Could not load stable input")
    try:
        deps = dependencies()
        deps.files[source] = original
        if not deps.unchanged():
            raise ValueError("Input changed during dependency scan")
    except (AttributeError, TypeError, ValueError, OSError, RuntimeError):
        return None, None, None
    key = fingerprint(bpy.context.scene, fresh=True, project_hash=before, deps=deps)
    return key, deps, before


def install(path, loaded=None):
    stack = ExitStack()
    state = {}

    def emit(**event):
        state["log"].write(json.dumps(event) + "\n")
        state["log"].flush()

    def start(scene, *args):
        if state:
            return
        try:
            log = stack.enter_context(path.open("x", encoding="utf8"))
            stack.enter_context(lease(Path(str(path) + ".lock")))
            key, deps, project = loaded or (None, None, None)
            if key and (not deps.unchanged() or key != fingerprint(
                    scene, fresh=True, project_hash=project, deps=deps)):
                key = None
            state["deps"] = deps
            state.update(log=log, key=key, config=settings(scene), last=time.monotonic())
            emit(version=1, start=scene.frame_start, end=scene.frame_end,
                 step=scene.frame_step, fingerprint=key,
                 format=scene.render.image_settings.file_format)
        except Exception:
            stack.close()
            raise

    def written(scene, *args):
        if not state or state["log"].closed:
            return
        n = scene.frame_current
        output = Path(scene.render.frame_path(frame=n))
        now = time.monotonic()
        checksum = None
        if state["key"] and (settings(scene) != state["config"] or not state["deps"].unchanged()):
            state["key"] = None
        if (state["key"] and scene.render.image_settings.file_format == "PNG"
                and not scene.render.use_multiview and output.name == "%04d.png" % n
                and output.is_file() and not output.is_symlink()):
            checksum = sha(output)
        emit(frame=n, seconds=now - state["last"], sha256=checksum)
        state["last"] = now

    def finish(status):
        def done(*args):
            if state and not state["log"].closed:
                try:
                    emit(status=status)
                finally:
                    stack.close()
        return done

    handlers = bpy.app.handlers
    handlers.render_init.append(start)
    handlers.render_write.append(written)
    handlers.render_complete.append(finish("complete"))
    handlers.render_cancel.append(finish("cancelled"))


if __name__ == "__main__":
    source = os.environ.get("CHECKPOINTER_SOURCE")
    loaded = load_saved(Path(source)) if source else None
    if os.environ.get("CHECKPOINTER_EVENTS"):
        install(Path(os.environ["CHECKPOINTER_EVENTS"]), loaded)
    else:
        print("CHECKPOINTER_FINGERPRINT", loaded[0] if loaded else None)
