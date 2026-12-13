"""Plan only from a closed run. Optionally stage verified copies in a new directory."""
import hashlib
import shutil

from ..core import digest
from . import png
from .monitor import read, valid_hash


def classify(path, compatible, expected):
    if path.is_symlink():
        return "unsafe"
    try:
        if not path.exists():
            return "missing"
        if not path.is_file():
            return "unsafe"
        if not path.stat().st_size:
            return "empty"
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            state = png.check(stream, checksum)
        if state != "valid":
            return state
        if not compatible:
            return "settings_unverified"
        if not valid_hash(expected):
            return "unrecorded"
        return "verified" if checksum.hexdigest() == expected else "hash_mismatch"
    except OSError:
        return "unreadable"


def plan(folder, events, current=None, stage=None):
    summary, frames, key, records = read(events)
    if summary["format"] != "PNG":
        raise ValueError("Only PNG sequences support recovery")
    if not folder.is_dir() or summary["status"] in ("running", "unknown"):
        raise ValueError("Need a frame directory and a closed render")
    compatible = valid_hash(key) and current == key
    states = {}
    reuse, render = [], []
    if stage is not None:
        stage.mkdir(exist_ok=False)
    for n in frames:
        path = folder / f"{n:04d}.png"
        state = classify(path, compatible, records.get(n))
        states[n] = state
        if state != "verified":
            render.append(n)
            continue
        if stage is not None:
            target = stage / path.name
            temp = target.with_suffix(".partial")
            with path.open("rb") as src, temp.open("xb") as out:
                shutil.copyfileobj(src, out, 1048576)
            if digest(temp) != records[n]:
                raise ValueError("Frame changed during staging")
            temp.rename(target)
        reuse.append(n)
    return dict(settings_match=compatible, states=states, reuse=reuse, render=render,
                restarted=False)
