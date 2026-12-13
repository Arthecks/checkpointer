"""Opt-in microbenchmarks. No user inputs, sessions or renderer invocation."""
import ctypes
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from checkpointer_guard.ai.adapters.local import _read
from checkpointer_guard.render.checkpoints import Manager
from checkpointer_guard.render.monitor import read


def counters():
    if os.name == "nt":
        handle = ctypes.c_void_p(-1)
        memory = (ctypes.c_size_t * 10)()
        io = (ctypes.c_ulonglong * 6)()
        kernel = ctypes.windll.kernel32
        if not (kernel.GetProcessIoCounters(handle, ctypes.byref(io)) and
                ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(memory),
                                                         ctypes.sizeof(memory))):
            raise ctypes.WinError()
        return memory[1 if ctypes.sizeof(ctypes.c_void_p) == 8 else 2], io[3], io[4]
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak * (1 if sys.platform == "darwin" else 1024), None, None


def measure(name, count, task):
    _, r, w = counters()
    start = time.perf_counter()
    cpu = time.process_time()
    for _ in range(count):
        task()
    used = time.process_time() - cpu
    elapsed = time.perf_counter() - start
    peak, end_r, end_w = counters()
    print(json.dumps(dict(task=name, runs=count, wall_ms=round(elapsed * 1000, 2),
                          cpu_ms=round(used * 1000, 2), peak_rss_bytes=peak,
                          read_bytes=None if r is None else end_r - r,
                          write_bytes=None if w is None else end_w - w)))


def run(root):
    source = root / "test.blend"
    with source.open("xb") as out:
        for _ in range(128):
            out.write(b"x" * 65536)
    manager = Manager(source, root / "store")
    measure("checkpoint_8MiB", 1, manager.save)
    measure("unchanged", 100, manager.save)
    print("store_bytes", sum(p.stat().st_size for p in manager.root.rglob("*") if p.is_file()))
    log = root / "events"
    with log.open("w") as out:
        print(json.dumps(dict(version=1, start=1, end=1000, step=1)), file=out)
        for n in range(1, 1001):
            print(json.dumps(dict(frame=n, seconds=1, sha256="f" * 64)), file=out)
        print(json.dumps(dict(status="complete")), file=out)
    measure("status_1000_frames", 20, lambda: read(log))
    folder = root / "sessions/2026/01/01"
    folder.mkdir(parents=True)
    with (folder / "rollout-test.jsonl").open("wb") as out:
        for _ in range(128):
            out.write(b"x" * 8191 + b"\n")
        out.write(b'{"timestamp":"2026-01-01T00:00:00Z","type":"event_msg",'
                  b'"payload":{"type":"token_count","info":null}}\n')
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    measure("synthetic_codex_tail", 100, lambda: _read(root, now, simulation=True))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
