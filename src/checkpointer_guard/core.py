"""Local, read-only assessment and non-overwriting file snapshots."""
import hashlib
import shutil
import tempfile
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone

def budget(used: Decimal, limit: Decimal, warning: Decimal = Decimal("0.8")) -> str:
    if not all(x.is_finite() for x in (used, limit, warning)) or used < 0 or limit <= 0 or not 0 < warning < 1:
        raise ValueError("Invalid budget values")
    return "stop" if used >= limit else "warn" if used >= limit * warning else "ok"

def digest(path: Path) -> str:
    with path.open("rb") as f:
        return _hash_stream(f)

def _hash_stream(f):
    h = hashlib.sha256()
    for chunk in iter(lambda: f.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()

def snapshot(source: Path, destination: Path) -> Path:
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Source must be a regular file")
    destination.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-"), dir=destination))
    partial = folder / "snapshot.partial"
    target = folder / source.name
    try:
        before = digest(source)
        shutil.copy2(source, partial)
        if digest(partial) != before or digest(source) != before:
            raise ValueError("Source changed during copying; snapshot rejected")
        partial.rename(target)
        return target
    except BaseException:
        shutil.rmtree(folder)
        raise

def scan_frames(folder: Path, start: int, end: int, pattern: str = "{frame:04d}.png"):
    if not folder.is_dir() or start < 0 or end < start or end - start > 100000:
        raise ValueError("Invalid folder or frame range")
    missing, empty, present = [], [], []
    names = set()
    for frame in range(start, end + 1):
        name = pattern.format(frame=frame)
        if Path(name).name != name or name in names or not name:
            raise ValueError("Pattern must produce unique filenames")
        names.add(name)
        p = folder / name
        if not p.is_file():
            missing.append(frame)
        elif p.stat().st_size == 0:
            empty.append(frame)
        else:
            present.append(frame)
    return {"missing": missing, "empty": empty, "present_unverified": present}
