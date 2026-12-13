"""Read-only executable discovery. Never infer installation from preferences."""
import os
import shutil
from pathlib import Path


def discover(roots=()):
    found = set()
    on_path = shutil.which("blender")
    if on_path:
        found.add(Path(on_path).resolve())
    defaults = [Path("/Applications"), Path.home() / "Applications", Path("/opt"),
                Path("/snap/bin"), Path("/usr/local/bin")]
    for key, suffix in (("ProgramFiles", "Blender Foundation"), ("LOCALAPPDATA", "Programs"),
                        ("ProgramFiles(x86)", "Steam/steamapps/common/Blender"),
                        ("ProgramFiles", "Steam/steamapps/common/Blender"),
                        ("USERPROFILE", "scoop/apps/blender")):
        if os.environ.get(key):
            defaults.append(Path(os.environ[key]) / suffix)
    for root in [*defaults, *roots]:
        if root.is_file():
            found.add(root.resolve())
        elif root.is_dir():
            for pattern in ("blender.exe", "*/blender.exe", "Blender Foundation/*/blender.exe",
                            "blender", "*/blender",
                            "Blender*.app/Contents/MacOS/Blender"):
                found.update(p.resolve() for p in root.glob(pattern) if p.is_file())
    return sorted(str(p) for p in found if p.name.lower() in ("blender", "blender.exe"))
