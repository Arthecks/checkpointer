"""Blender-independent local asset evidence. Compatible with Python 3.7."""
import hashlib
import os
import stat
from pathlib import Path


def stamp(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Unsupported dependency")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def sha(path):
    h = hashlib.sha256()
    before = stamp(path)
    with path.open("rb") as stream:
        if not os.path.samestat(path.stat(), os.fstat(stream.fileno())):
            raise ValueError("File changed")
        for block in iter(lambda: stream.read(262144), b""):
            h.update(block)
    if stamp(path) != before:
        raise ValueError("File changed")
    return h.hexdigest()


class Dependencies:
    """Hash each distinct dependency once. Keep paths and metadata in memory."""

    def __init__(self, paths):
        self.files = {}
        manifest = hashlib.sha256(b"local-assets-v1")
        unique = set()
        for path in set(map(Path, paths)):
            # Blender remaps relative paths in copies, e.g. nested/../../image.png.
            # Only collapse dot components when filesystem resolution agrees.
            normalized = Path(os.path.normpath(path))
            if (not path.is_absolute() or str(path).startswith(("//", "\\\\"))
                    or path.resolve(strict=True) != normalized
                    or (path != normalized and normalized.resolve() != normalized)):
                raise ValueError("Unverified asset set")
            unique.add(normalized)
            if len(unique) > 4096:
                raise ValueError("Too many dependencies")
        for path in sorted(unique):
            self.files[path] = stamp(path)
            manifest.update(hashlib.sha256(os.fsencode(path)).digest())
            manifest.update(bytes.fromhex(sha(path)))
        if not self.unchanged():
            raise ValueError("Asset changed")
        self.digest = manifest.hexdigest()

    def unchanged(self):
        try:
            return all(stamp(p) == expected for p, expected in self.files.items())
        except (OSError, ValueError):
            return False
