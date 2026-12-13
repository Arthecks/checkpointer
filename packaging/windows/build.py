"""Build the standalone Windows release of Checkpointer without downloading anything.

Usage (from the repository root, with the 64-bit CPython 3.13 that runs the tests):
    py -3.13 -I -B packaging/windows/build.py [--out FINAL-WINDOWS]

The bundled runtime is a trimmed copy of the local CPython installation, isolated with a
``python313._pth`` file (no site, no environment paths). The launcher is compiled with the
.NET Framework 4 ``csc.exe`` that ships with Windows. Nothing is signed or published.
"""
import argparse
import hashlib
from html.parser import HTMLParser
import importlib.util
import os
from pathlib import Path
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
VERSION = "v0.1.0-alpha.1"  # release name; the Python package version is 0.1.0a1 (PEP 440)
STAMP = (2026, 12, 13, 0, 0, 0)  # fixed timestamps keep the payload reproducible
PY = f"python{sys.version_info.major}{sys.version_info.minor}"
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"

# Extension modules the application or the standard library it uses can load.
EXTENSIONS = ["_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll", "_decimal.pyd", "_ctypes.pyd",
              "libffi-8.dll", "_uuid.pyd", "select.pyd", "_socket.pyd", "_overlapped.pyd", "_asyncio.pyd",
              "_queue.pyd", "unicodedata.pyd"]
# Standard library parts the application never imports (tests, IDE, packaging, network servers, ...).
STDLIB_SKIP = {"test", "idlelib", "ensurepip", "turtledemo", "pydoc_data", "venv", "site-packages", "sqlite3",
               "lib2to3", "unittest", "xmlrpc", "wsgiref", "dbm", "curses", "_pyrepl", "__phello__",
               "turtle.py", "pydoc.py", "doctest.py", "tabnanny.py", "_pydecimal.py"}
# Loaded with runpy.run_path (Blender runs bridge.py and its helpers from source files).
RUN_AS_SOURCE = {"checkpointer_guard/render/bridge.py", "checkpointer_guard/render/lease.py",
                 "checkpointer_guard/render/assets.py"}
TCL_SKIP = {"tzdata", "demos", "images", "nmake"}
TCL_SKIP_SUFFIX = {".lib", ".sh"}
# Credential formats that must never ship. Personal markers are added at build time (private_markers).
SENSITIVE = [re.compile(p, re.I) for p in (
    rb"sk-[A-Za-z0-9]{20}", rb"ghp_[A-Za-z0-9]{20}", rb"AKIA[0-9A-Z]{16}", rb"-----BEGIN [A-Z ]*PRIVATE KEY")]
# Optional, untracked list of extra personal markers (one per line), e.g. an e-mail name.
PRIVATE_MARKERS = HERE / "private-markers.txt"


def private_markers():
    """Patterns for the builder's own account and profile path; the source names nobody."""
    user = os.environ.get("USERNAME", "").strip()
    patterns = [re.compile(rb"\b" + re.escape(user.encode()) + rb"\b", re.I)] if len(user) >= 3 else []
    if PRIVATE_MARKERS.is_file():  # matched anywhere, also inside longer names and addresses
        patterns += [re.compile(re.escape(w.strip().encode()), re.I)
                     for w in PRIVATE_MARKERS.read_text(encoding="utf-8").splitlines() if len(w.strip()) >= 3]
    profile = os.environ.get("USERPROFILE", "")
    if profile:
        parts = [re.escape(x.encode()) for x in re.split(r"[\\/]+", profile) if x]
        patterns.append(re.compile(rb"[\\/]+".join(parts), re.I))
    return patterns


def compile_to(source, target, display):
    """Sourceless .pyc whose recorded file name carries no local path."""
    py_compile.compile(str(source), cfile=str(target), dfile=display, doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)


def stdlib_zip(lib, target, work):
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for source in sorted(lib.rglob("*.py")):
            rel = source.relative_to(lib)
            if rel.parts[0] in STDLIB_SKIP or "__pycache__" in rel.parts or "tests" in rel.parts:
                continue
            pyc = work / "stdlib.pyc"
            compile_to(source, pyc, rel.as_posix())
            info = zipfile.ZipInfo(rel.with_suffix(".pyc").as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(info, pyc.read_bytes())


def stage_runtime(python, app, work):
    for name in ("pythonw.exe", "python.exe", f"{PY}.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(python / name, app / name)
    for name in EXTENSIONS:
        shutil.copy2(python / "DLLs" / name, app / name)
    stdlib_zip(python / "Lib", app / f"{PY}.zip", work)
    for source in (python / "tcl").rglob("*"):
        rel = source.relative_to(python / "tcl")
        if source.is_dir() or TCL_SKIP.intersection(rel.parts) or source.suffix in TCL_SKIP_SUFFIX:
            continue
        (app / "tcl" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, app / "tcl" / rel)
    # Isolated runtime: only these paths, no site module, environment variables ignored.
    (app / f"{PY}._pth").write_text(f"{PY}.zip\n.\nlib\n", encoding="ascii")


def stage_app(app):
    package = ROOT / "src" / "checkpointer_guard"
    for source in sorted(package.rglob("*")):
        rel = source.relative_to(package.parent)
        if source.is_dir() or "__pycache__" in rel.parts:
            continue
        target = app / "lib" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".py" and rel.as_posix() not in RUN_AS_SOURCE:
            compile_to(source, target.with_suffix(".pyc"), rel.as_posix())
        elif source.suffix in (".py", ".png", ".webm") or "claude_mod" in rel.parts:
            shutil.copy2(source, target)  # The Claude Code mod is installed from these files.


class _Text(HTMLParser):
    """Plain text of one HTML section, keeping <pre> blocks as they are."""
    BLOCKS = {"p", "pre", "h1", "h2", "h3", "h4", "li", "section", "div", "dt", "dd"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.pre = [], 0

    def handle_starttag(self, tag, attrs):
        self.pre += tag == "pre"
        if tag in self.BLOCKS:
            self.parts.append("\n\n")

    def handle_endtag(self, tag):
        self.pre -= tag == "pre"
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data if self.pre else re.sub(r"\s+", " ", data))

    def text(self):
        text = re.sub(r"[ \t]+\n", "\n", "".join(self.parts).replace("\u00b6", ""))
        return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def incorporated_software(python):
    """CPython's own list of third-party code compiled into its build (zlib, libmpdec, ...)."""
    page = python / "Doc" / "html" / "license.html"
    if not page.is_file():
        raise SystemExit(f"{page} is missing: install the CPython documentation to ship complete notices")
    html = page.read_text(encoding="utf-8")
    start = html.find('<section id="licenses-and-acknowledgements-for-incorporated-software">')
    end = html.find('<div class="clearer">', start)
    if start < 0 or end < 0:
        raise SystemExit("Unexpected license.html layout")
    parser = _Text()
    parser.feed(html[start:end])
    return ("Licenses and acknowledgements for software incorporated in CPython " + sys.version.split()[0] +
            ",\nextracted from the CPython documentation (Doc/html/license.html).\n\n" + parser.text())


def licenses(python, folder):
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "LICENSE", folder / "Checkpointer-LICENSE.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", folder / "THIRD-PARTY-NOTICES.txt")
    shutil.copy2(python / "LICENSE.txt", folder / "Python-LICENSE.txt")
    (folder / "Python-incorporated-software.txt").write_text(incorporated_software(python), encoding="utf-8")
    # Tcl and Tk are distributed under the same licence text; the Windows build ships it with Tk.
    shutil.copy2(python / "tcl" / "tk8.6" / "license.terms", folder / "Tcl-Tk-LICENSE.txt")
    (folder / "README.txt").write_text(
        "Checkpointer is released under the MIT licence (Checkpointer-LICENSE.txt).\n"
        "It bundles an unmodified, trimmed CPython " + sys.version.split()[0] + " runtime with Tcl/Tk 8.6.\n"
        "Python-LICENSE.txt: the Python licence and the Microsoft runtime conditions.\n"
        "Python-incorporated-software.txt: code compiled into the Python build (zlib, libmpdec, libffi, ...).\n"
        "Tcl-Tk-LICENSE.txt: the Tcl/Tk licence.\n"
        "THIRD-PARTY-NOTICES.txt: the full inventory, including what is not bundled, and trademarks.\n",
        encoding="utf-8")


def zip_folder(folder, target, prefix=""):
    with zipfile.ZipFile(target, "w") as out:
        for source in sorted(folder.rglob("*")):
            if source.is_dir():
                continue
            info = zipfile.ZipInfo(prefix + source.relative_to(folder).as_posix(), STAMP)
            # Already-compressed data is stored; everything else is deflated.
            info.compress_type = zipfile.ZIP_STORED if source.suffix in (".webm", ".png", ".zip") else zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with source.open("rb") as data:
                out.writestr(info, data.read(), compresslevel=9)


def compile_launcher(target, payload=None):
    if not CSC.is_file():
        raise SystemExit(f"csc.exe not found at {CSC}")
    args = [str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/debug-",
            f"/out:{target}", f"/win32icon:{ROOT / 'brand' / 'checkpointer.ico'}",
            f"/win32manifest:{HERE / 'app.manifest'}",
            "/r:System.Windows.Forms.dll", "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll"]
    if payload:
        args.append(f"/resource:{payload},payload.zip")
    args.append(str(HERE / "Launcher.cs"))
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(result.stdout + result.stderr)


def audit(folder):
    """Fail the build if a personal marker or credential pattern ships."""
    hits, patterns = [], SENSITIVE + private_markers()
    for path in folder.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if path.suffix == ".zip":
                with zipfile.ZipFile(path) as z:
                    data = b"".join(z.read(n) for n in z.namelist())
            for pattern in patterns:
                # Removing NUL bytes also exposes ASCII text stored as UTF-16 in binaries.
                if pattern.search(data) or pattern.search(data.replace(b"\x00", b"")):
                    hits.append(f"{path.relative_to(folder)}: {pattern.pattern!r}")
    if hits:
        raise SystemExit("Sensitive data found:\n" + "\n".join(hits))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "FINAL-WINDOWS")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 13) or sys.maxsize < 2**32 or os.name != "nt":
        raise SystemExit("Run with 64-bit CPython 3.13 on Windows")
    python = Path(sys.base_prefix)
    if importlib.util.find_spec("tkinter") is None:
        raise SystemExit("tkinter is required")
    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="checkpointer-build-") as tmp:
        work = Path(tmp)
        app = work / "Checkpointer" / "app"
        app.mkdir(parents=True)
        stage_runtime(python, app, work)
        stage_app(app)
        licenses(python, app.parent / "licenses")
        shutil.copy2(HERE / "README-Windows.txt", app.parent / "README.txt")
        audit(app.parent)
        payload = work / "payload.zip"
        zip_folder(app, payload)
        name = f"Checkpointer-{VERSION}-win64"
        compile_launcher(out / f"{name}.exe", payload)
        shutil.copy2(out / f"{name}.exe", out / f"{name}-Setup.exe")
        compile_launcher(app.parent / "Checkpointer.exe")
        zip_folder(app.parent, out / f"{name}-portable.zip", prefix="Checkpointer/")
        shutil.copy2(HERE / "README-Windows.txt", out / "README.txt")
        shutil.copytree(app.parent / "licenses", out / "licenses")
        logo = out / "logo"
        logo.mkdir()
        for item in ("checkpointer-logo.svg", "checkpointer-logo-1024.png", "checkpointer.ico"):
            shutil.copy2(ROOT / "brand" / item, logo / item)
        audit(out)
        files = sorted(p for p in out.rglob("*") if p.is_file())
        (out / "SHA256SUMS.txt").write_text(
            "".join(f"{sha256(p)}  {p.relative_to(out).as_posix()}\n" for p in files), encoding="ascii")
        for p in files:
            print(f"{p.stat().st_size/1048576:8.2f} MiB  {p.relative_to(out).as_posix()}")
        unpacked = sum(p.stat().st_size for p in app.rglob("*") if p.is_file())
        print(f"runtime unpacked {unpacked/1048576:.2f} MiB, payload {payload.stat().st_size/1048576:.2f} MiB")


if __name__ == "__main__":
    main()
