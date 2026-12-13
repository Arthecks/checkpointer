"""Process lifetime lock compatible with Blender's embedded Python."""
import os
from contextlib import contextmanager


@contextmanager
def lease(path, create=True):
    if path.is_symlink():
        raise ValueError("Unsafe lock path")
    with path.open("a+b" if create else "r+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except PermissionError as exc:
                raise BlockingIOError("Busy") from exc
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
