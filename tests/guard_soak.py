"""Opt-in offline concurrent reader soak. Only disposable input, no live clients."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
from datetime import datetime, timezone
import gc
import json
import os
from pathlib import Path
import tempfile
import time
import tracemalloc

from benchmark_local import counters
from checkpointer_guard.ai.adapters.local import _read
from checkpointer_guard.desktop.data import read_log
from checkpointer_guard.desktop.watch import Monitor
from checkpointer_guard.render.lease import lease


def sample(rounds, start, cpu):
    gc.collect()
    peak, read, written = counters()
    handles = None
    if os.name == "nt":
        count = ctypes.c_ulong()
        if not ctypes.windll.kernel32.GetProcessHandleCount(ctypes.c_void_p(-1), ctypes.byref(count)):
            raise ctypes.WinError()
        handles = count.value
    heap, high = tracemalloc.get_traced_memory()
    print(json.dumps(dict(rounds=rounds, seconds=round(time.monotonic()-start, 3),
                          cpu=round(time.process_time()-cpu, 3), heap=heap, peak_heap=high,
                          peak_rss=peak, handles=handles, read=read, written=written)), flush=True)


def run(root, *, steady=False):
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    folder = root/"sessions/2026/01/01"
    folder.mkdir(parents=True)
    rollout = folder/"rollout-test.jsonl"
    events = root/"events"
    monitor = Monitor(root/"settings")
    previous = None

    def reader(name, *, cache, feed):
        return _read(root, now, simulation=True, cache=cache)

    with (ThreadPoolExecutor(max_workers=2) as pool, lease(root/"events.lock"),
          events.open("x") as log, rollout.open("x") as ai):
        print(json.dumps(dict(version=1, start=1, end=3000, step=1)), file=log)
        tracemalloc.start()
        start, cpu = time.monotonic(), time.process_time()
        rounds = 10000 if steady else 3000
        for i in range(rounds):
            if i == 0 or (not steady and i % 10 == 0):
                print(json.dumps(dict(frame=i//10+1, seconds=1, sha256="f"*64)), file=log, flush=True)
                print('{"timestamp":"2026-01-01T00:00:00Z","type":"event_msg",'
                      '"payload":{"type":"token_count","info":null,"rate_limits":'
                      '{"primary":{"used_percent":42,"window_minutes":300,"resets_at":1767229000}}}}',
                      file=ai, flush=True)
            left = pool.submit(monitor.poll, reader, ["codex"])
            right = pool.submit(read_log, events, previous)
            capture = left.result(timeout=5)["codex"]
            previous = right.result(timeout=5)
            expected = 1 if steady else i//10+1
            if (not capture or not capture.observations or previous[1]["status"] != "running"
                    or len(previous[3]) != expected):
                raise RuntimeError("Missing or stale input")
            if (i+1) % (2000 if steady else 300) == 0:
                sample(i+1, start, cpu)
            if not steady:
                time.sleep(max(0, start+(i+1)/10-time.monotonic()))
        tracemalloc.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steady", action="store_true", help="10,000 cached pairs, no delay")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), steady=args.steady)
