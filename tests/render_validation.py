"""Two manual invocations. Never attach, retry or launch recovery during a scan."""
import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import time
import tkinter as tk
from unittest.mock import patch
import zlib

from checkpointer_guard.core import digest
from checkpointer_guard.desktop.app import Desktop
from checkpointer_guard.render.checkpoints import Manager, inspect
from checkpointer_guard.render.monitor import read
from checkpointer_guard.render import png
from checkpointer_guard.render.recovery import plan


def check_view(root, status):
    window = tk.Tk()
    window.withdraw()
    errors = []
    window.report_callback_exception = lambda *args: errors.append(args)
    with patch.object(Desktop, "poll_usage"), patch("checkpointer_guard.desktop.motion.decoder",
                                                  return_value=None):
        app = Desktop(window, root/"settings.json")
        try:
            app.goto(2)
            app.log = root/"events"
            app.read_render()
            deadline = time.monotonic()+5
            while app.job and time.monotonic() < deadline:
                window.update()
                time.sleep(.01)
            _, summary, frames, records = app.render
            assert summary["status"] == status and list(frames) == [1, 2, 3, 4]
            assert list(records) == [1, 2, 3] and summary["remaining"] == 1
            assert bool(summary["estimated_finish_utc"]) == (status == "running")
            app.draw()
            texts = [app.c.itemcget(i, "text") for i in app.c.find_all() if app.c.type(i) == "text"]
            assert {status.replace("_", " ").capitalize(), "PNG", "1 – 4", "Not checked"} <= set(texts), texts
            assert not errors
        finally:
            app.close()


def run(exe, root, mode):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CHECKPOINTER_", "BLENDER_", "PYTHON"))}
    for key in ("HOME", "USERPROFILE", "TEMP", "TMP", "BLENDER_USER_CONFIG", "BLENDER_USER_DATAFILES",
                "BLENDER_USER_SCRIPTS", "BLENDER_USER_RESOURCES", "CHECKPOINTER_DISPOSABLE"):
        env[key] = str(root)
    cmd = [exe, "--background", "--factory-startup", "--disable-autoexec", "-t", "1",
           "--python-exit-code", "1", "--python", str(Path(__file__).with_name("render_fixture.py").resolve()),
           "--", mode]
    with (root/(mode+".log")).open("xb") as log:
        with subprocess.Popen(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT) as proc:
            if mode == "interrupt":
                deadline = time.monotonic()+30
                while not (root/"paused").exists() and time.monotonic() < deadline and proc.poll() is None:
                    time.sleep(.05)
                try:
                    assert (root/"paused").exists()
                    check_view(root, "running")
                    try:
                        plan(root/"frames", root/"events")
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("Open render accepted")
                finally:
                    (root/"release").touch()
            assert proc.wait(timeout=90) == (19 if mode == "interrupt" else 0), mode


def hashes(root):
    return {p.name: digest(p) for p in [root/"fixture.blend", root/"events",
                                        *(root/"frames").glob("*.png")]}


def prepare(exe, root):
    root.mkdir(parents=True)
    run(exe, root, "create")
    source = root/"fixture.blend"
    original = digest(source)
    manager = Manager(source, root/"backups", keep=1)
    schedule = manager.watch(1)
    first = next(schedule)
    milestone = manager.save(milestone=True)
    assert manager.save() is None
    assert all(inspect(p) == "verified" and digest(p/"project") == original for p in (first, milestone))
    source.touch()
    second = next(schedule)
    schedule.close()
    assert not first.exists() and len(manager.audit()) == 2
    assert all(inspect(p) == "verified" and digest(p/"project") == original for p in (second, milestone))
    (second/"project").write_bytes(b"damage")
    assert inspect(second) == "corrupt" and inspect(milestone) == "verified"
    print("Periodic rotation, milestone and damage detection passed", flush=True)
    run(exe, root, "interrupt")
    check_view(root, "unexpected_exit")
    summary, _, key, records = read(root/"events")
    assert summary["status"] == "unexpected_exit" and all(records.values())
    frames = root/"frames"
    assert plan(frames, root/"events", key)["render"] == [4]
    broken = frames/"0002.png"
    broken.write_bytes(b"!" + broken.read_bytes()[1:])
    (frames/"0003.png").unlink()
    result = plan(frames, root/"events", key)
    assert result["states"] == {1: "verified", 2: "corrupt", 3: "missing", 4: "missing"}
    assert digest(source) == original
    (root/"before").write_text(json.dumps(hashes(root)))
    print("Tk running and unexpected exit passed.", result, flush=True)


def image_data(path):
    """Compare lossless scanlines of our tiny PNGs, ignoring variable Blender metadata."""
    assert path.stat().st_size < 1024 * 1024
    with path.open("rb") as stream:
        assert png.check(stream) == "valid"
    raw = path.read_bytes()
    assert raw[16:24] == (32).to_bytes(4, "big") * 2
    offset = 8
    blocks = []
    while offset < len(raw):
        size = int.from_bytes(raw[offset:offset+4], "big")
        if raw[offset+4:offset+8] == b"IDAT":
            blocks.append(raw[offset+8:offset+8+size])
        offset += size+12
    return raw[16:29], zlib.decompress(b"".join(blocks))


def recover(exe, root):
    before = json.loads((root/"before").read_text())
    assert hashes(root) == before
    frames, events, stage = root/"frames", root/"events", root/"recovered"
    _, _, key, records = read(events)
    result = plan(frames, events, key, stage)
    assert result["reuse"] == [1] and result["render"] == [2, 3, 4]
    (root/"request").write_text(json.dumps(dict(key=key, frames=result["render"])))
    run(exe, root, "recover")
    outputs = sorted(stage.glob("*.png"))
    assert [p.name for p in outputs] == [f"{i:04}.png" for i in range(1, 5)]
    assert digest(outputs[0]) == records[1]
    assert len({image_data(p) for p in outputs}) == 4 and hashes(root) == before
    print("Four distinct valid PNGs. Originals unchanged.", flush=True)


def audit(root):
    assert hashes(root) == json.loads((root/"before").read_text())
    assert digest(root/"recovered"/"0001.png") == read(root/"events")[3][1]
    for n in range(1, 5):
        name = f"{n:04}.png"
        assert image_data(root/"recovered"/name) == image_data(root/"bench"/name)
    times = json.loads((root/"timings").read_text())
    for i in (1, 2, 5, 6):
        summary, _, key, records = read(root/f"bench-{i}")
        assert summary["status"] == "complete" and key and all(records.values())
    plain, guard = (median(times[k]) for k in ("plain", "guard"))
    print(times, "medians (ms)", plain, guard, "delta %", (guard/plain-1)*100)


def measure(exe, root):
    assert hashes(root) == json.loads((root/"before").read_text())
    run(exe, root, "measure")
    audit(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("action", choices=["prepare", "recover", "measure"])
    parser.add_argument("label", choices=["291", "42"])
    args = parser.parse_args()
    if not __debug__ or not args.exe.is_absolute():
        parser.error("Enable assertions and provide an absolute trusted executable")
    folder = Path(__file__).resolve().parents[1]/"build"/("render-trial-"+args.label)
    if folder.resolve() != folder:
        parser.error("Unexpected redirected folder")
    dict(prepare=prepare, recover=recover, measure=measure)[args.action](args.exe, folder)
