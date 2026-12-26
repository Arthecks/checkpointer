"""Publish verified saved-file copies before rotating periodic backups."""
import hashlib
import os
import re
import shutil
import stat
import time
from uuid import uuid4

from ..core import digest
from .lease import lease


def stamp(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def plain(path):
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def receipt(folder):
    # Bind the published names and file identities to this store. A copied
    # directory, even with a correct checksum, has no matching receipt.
    payload, checksum = folder / "project", folder / "sha256"
    if (folder.resolve() != folder or not folder.is_dir()
            or {p.name for p in folder.iterdir()} != {"project", "sha256"}
            or not plain(payload) or not plain(checksum) or checksum.stat().st_size != 64):
        raise ValueError("Unexpected checkpoint contents")
    identity = (folder.name, stamp(folder)[:2], stamp(payload), stamp(checksum))
    return hashlib.sha256(repr(identity).encode() + checksum.read_bytes()).hexdigest().encode()


def sync_write(path, data):
    with path.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())


def sync_directory(path):
    """Persist directory entries before reclaiming older data where supported."""
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def inspect(folder):
    if folder.is_symlink() or not folder.is_dir() or folder.resolve() != folder:
        return "unsafe"
    data, checksum = folder / "project", folder / "sha256"
    if folder.suffix or not data.is_file() or not checksum.is_file():
        return "incomplete"
    if not plain(data) or not plain(checksum) or checksum.stat().st_size != 64:
        return "unsafe"
    return "verified" if digest(data).encode() == checksum.read_bytes() else "corrupt"


class Manager:
    def __init__(self, source, destination, keep=5, *, audit_only=False):
        if type(keep) is not int or keep < 1:
            raise ValueError("Keep must be positive")
        self.source = source.resolve(strict=not audit_only)
        if not audit_only and (source.is_symlink() or destination.is_symlink()):
            raise ValueError("Redirected checkpoint path")
        self.audit_only = audit_only
        key = hashlib.sha256(os.fsencode(os.path.normcase(self.source))).hexdigest()
        self.root = destination.resolve() / ("checkpointer-" + key)
        if ((not audit_only and not self.source.is_file())
                or self.root.is_symlink() or self.root.resolve() != self.root
                or self.root in self.source.parents):
            raise ValueError("Unsafe source or backup location")
        if not audit_only:
            self.root.mkdir(parents=True, exist_ok=True)
            self.identity = stamp(self.root)[:2]
        self.keep = keep
        self.last = None

    def entries(self):
        return sorted(p for p in self.root.iterdir()
                      if re.fullmatch(r"(periodic|milestone)-[0-9]+-[a-f0-9]{32}(\.partial)?", p.name))

    def audit(self):
        return {p.name: inspect(p) for p in self.entries()}

    def _rotate(self, final, expected):
        retained = 1
        for folder in reversed(self.entries()):
            if folder == final or folder.suffix or not folder.name.startswith("periodic-"):
                continue
            owner = self.root / (folder.name + ".owner")
            try:
                if not plain(owner) or owner.stat().st_size != 64:
                    continue
                proof = owner.read_bytes()
                if proof != receipt(folder):
                    continue
                if retained < self.keep:
                    retained += 1
                    continue
                if inspect(folder) != "verified" or proof != receipt(folder):
                    continue
            except (OSError, ValueError):
                continue
            if receipt(final) != expected:
                raise ValueError("Published checkpoint changed during rotation")
            owner.unlink()
            (folder / "sha256").unlink()
            (folder / "project").unlink()
            folder.rmdir()

    def resume(self):
        """After a restart, treat the source as unchanged if the newest periodic copy still matches it.

        Otherwise every restart would add an identical copy and rotate an older version away.
        """
        if self.last is not None:
            return
        newest = next((p for p in reversed(self.entries())
                       if p.name.startswith("periodic-") and not p.suffix), None)
        if newest is None:
            return
        try:
            before = stamp(self.source)
            if ((self.root / (newest.name + ".owner")).read_bytes() == receipt(newest)
                    and inspect(newest) == "verified"
                    and digest(self.source).encode() == (newest / "sha256").read_bytes()
                    and stamp(self.source) == before):
                self.last = before
        except (OSError, ValueError):
            pass  # Unproven: save a new copy.

    @staticmethod
    def _discard(stage):
        """Best effort: remove only the files this failed, unpublished save created."""
        try:
            for name in ("project", "sha256"):
                (stage / name).unlink(missing_ok=True)
            stage.rmdir()
        except OSError:
            pass

    def save(self, milestone=False):
        if self.audit_only:
            raise ValueError("Read-only checkpoint store")
        if self.root.resolve(strict=True) != self.root or stamp(self.root)[:2] != self.identity:
            raise ValueError("Checkpoint store replaced")
        with lease(self.root / ".lock"):
            before = stamp(self.source)
            if not milestone and before == self.last:
                return None
            if before[2] == 0 or self.source.resolve(strict=True) != self.source or not plain(self.source):
                raise ValueError("Invalid saved project")
            if shutil.disk_usage(self.root).free < before[2] + 4096:
                raise OSError("Insufficient space for checkpoint")
            kind = "milestone" if milestone else "periodic"
            final = self.root / f"{kind}-{time.time_ns()}-{uuid4().hex}"
            stage = final.with_suffix(".partial")
            stage.mkdir()
            data = stage / "project"
            try:
                with self.source.open("rb") as src, data.open("xb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                    dst.flush()
                    os.fsync(dst.fileno())
                checksum = digest(data)
                if checksum != digest(self.source) or before != stamp(self.source):
                    raise ValueError("Project changed during checkpoint")
                sync_write(stage / "sha256", checksum.encode())
                sync_directory(stage)
                stage.rename(final)
            except BaseException:
                self._discard(stage)
                raise
            expected = receipt(final)
            if not milestone:
                sync_write(final.with_suffix(".owner"), expected)
            sync_directory(self.root)
            if (inspect(final) != "verified" or (final / "sha256").read_bytes() != checksum.encode()
                    or receipt(final) != expected or stamp(self.source) != before):
                raise ValueError("Published checkpoint verification failed")
            if not milestone:
                self._rotate(final, expected)
                self.last = before
            return final

    def watch(self, seconds):
        if not 1 <= seconds <= 86400:
            raise ValueError("Interval must be 1 to 86400 seconds")
        self.resume()
        while True:
            result = self.save()
            if result:
                yield result
            time.sleep(seconds)
