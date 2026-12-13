"""Check a packaged runtime: isolation, every module importable, Tk window with icons.

Run as ``python -I -m checkpointer_guard.desktop.selftest``. Uses a temporary
settings file and never reads or writes the user's desktop preferences.
"""
import importlib
import os
from pathlib import Path
import pkgutil
import sys
import tempfile

# Modules that only run inside Blender's own Python.
BLENDER_ONLY = {"checkpointer_guard.render.bridge"}


def main():
    failures = []
    prefix = Path(sys.prefix).resolve()
    print("python", sys.version.split()[0])
    print("prefix", prefix.name)  # never the user's path in a shareable report
    print("isolated", bool(sys.flags.isolated or sys.flags.ignore_environment), "site", "site" in sys.modules)
    for entry in sys.path:
        resolved = Path(entry).resolve() if entry else Path.cwd()
        if prefix not in (resolved, *resolved.parents):
            failures.append(f"path outside runtime: {entry}")
    import checkpointer_guard
    count = 0
    for info in pkgutil.walk_packages(checkpointer_guard.__path__, "checkpointer_guard."):
        if info.name in BLENDER_ONLY or info.name.endswith(".__main__"):
            continue
        try:
            importlib.import_module(info.name)
            count += 1
        except Exception as error:  # report every failure, keep going
            failures.append(f"import {info.name}: {error!r}")
    print("modules", count)
    import tkinter as tk
    from .app import Desktop, app_identity
    app_identity()
    with tempfile.TemporaryDirectory() as tmp:
        root = tk.Tk()
        root.withdraw()
        try:
            desktop = Desktop(root, config=Path(tmp) / "desktop.json")
            root.update()
            print("tk", root.tk.call("info", "patchlevel"), "icons", len(desktop.icons))
            if len(desktop.icons) != 4:
                failures.append("window icons missing")
        finally:
            root.destroy()
    for failure in failures:
        print("FAIL", failure)
    print("result", "ok" if not failures else "failed")
    return 1 if failures else 0


if __name__ == "__main__":
    os.environ.pop("CHECKPOINTER_DISPOSABLE", None)
    sys.exit(main())
