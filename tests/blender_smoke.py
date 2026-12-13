"""Explicit opt-in only. Pass the trusted Blender executable as argument."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from checkpointer_guard.render.monitor import read
from checkpointer_guard.render.recovery import plan
from checkpointer_guard.core import digest

with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    env = os.environ.copy()
    env.pop("CHECKPOINTER_SOURCE", None)
    env.pop("CHECKPOINTER_EVENTS", None)
    for key in ("HOME", "USERPROFILE", "TEMP", "TMP", "BLENDER_USER_CONFIG", "BLENDER_USER_DATAFILES",
                "BLENDER_USER_SCRIPTS", "BLENDER_USER_RESOURCES", "CHECKPOINTER_DISPOSABLE"):
        env[key] = temp
    script = Path(__file__).resolve().with_name("blender_scene.py")
    command = [sys.argv[1], "--background", "--factory-startup",
                             "--disable-autoexec", "-t", "1", "--python-exit-code", "1",
               "--python", str(script)]
    subprocess.run(command, cwd=root, env=env, check=True, stdout=subprocess.PIPE)
    original = digest(root / "tiny.blend")
    result = subprocess.run(command, cwd=root, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print(result.stdout.decode(errors="replace")[-900:])
    result.check_returncode()
    copies = list((root / "backups").iterdir())
    assert len(copies) == 3 and not any(p.suffix for p in copies)
    for folder in copies:
        assert digest(folder / "scene.blend") == (folder / "sha256").read_text()
    print("Untitled scene and two distinct edited checkpoints verified")
    summary, frames, key, records = read(root / "events")
    print(summary)
    assert summary["status"] == "complete" and len(records) == 2
    assert key == (root / "current").read_text() and all(records.values())
    bridge = script.parents[1] / "src" / "checkpointer_guard" / "render" / "bridge.py"
    probe = subprocess.check_output(command[:-1] + [str(bridge)], cwd=root,
                                    env=dict(env, CHECKPOINTER_SOURCE=str(root / "tiny.blend")))
    assert ("CHECKPOINTER_FINGERPRINT " + key).encode() in probe, probe[-500:]
    assert plan(root, root / "events", key, root / "new")["reuse"] == [1, 2]
    assert not plan(root, root / "events", "0" * 64)["reuse"]
    for asset in ("texture.png", "assets.blend"):
        changed = (root / (asset + ".key")).read_text()
        assert plan(root, root / "events", changed)["render"] == [1, 2]
    assert digest(root / "tiny.blend") == original
    for n in frames:
        assert digest(root / ("%04d.png" % n)) == records[n]
    print("Recovery verified, original files unchanged")
