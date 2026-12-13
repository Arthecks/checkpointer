"""Short Canvas tweens and a single optional, bounded local video decoder."""

import math
import os
from pathlib import Path
import queue
import subprocess
import threading
import time
import tkinter as tk

ASSETS = Path(__file__).with_name("assets")
# Fixed V3.2 geometry: side length, angle, backdrop, and canvas center.
CLIPS = {"signature": (216, -8, "overview", 539, 190),
         "orbit": (201, 0, "ai-guard", 302, 241),
         "layers": (204, -8, "render-guard", 538, 185)}


def spring(t):
    if t >= 1:
        return 1.0, 0
    p = t * 7.9
    decay = math.exp(-.69 * p)
    return 1 - decay * (math.cos(p) + .69 * math.sin(p)), abs(math.sin(p)) * decay


def decoder():
    # Never execute an ffmpeg.exe from the current project directory.
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)
             and Path(p).resolve() != Path.cwd().resolve()]
    for folder in paths:
        exe = Path(folder) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if exe.is_file() and os.access(exe, os.X_OK):
            return str(exe)
    return None


def png(stream):
    data = bytearray(stream.read(8))
    if data != b"\x89PNG\r\n\x1a\n":
        raise EOFError
    while len(data) < 512000:
        header = stream.read(8)
        size = int.from_bytes(header[:4], "big")
        if len(header) != 8 or size > 512000:
            break
        data.extend(header)
        data.extend(stream.read(size + 4))
        if header[4:] == b"IEND":
            return bytes(data)
    raise EOFError


class Clip:
    """Only the worker reads the pipe. Tk objects stay on the main thread."""

    def __init__(self, exe, name):
        size, angle, panel, cx, cy = CLIPS[name]
        self.size = size
        self.header = f"P6\n{size} {size}\n255\n".encode()
        left, top = cx - size//2 - 183, cy - size//2 - 63
        # Composite over the unlabelled panel once per frame in the decoder.
        # Only the cropped background is looped. Avoid PNG compression in the pipe.
        filters = (f"[0:v]scale={size}:{size}:flags=bilinear,format=rgba,"
                   f"rotate={angle}*PI/180:c=none[object];"
                   f"[1:v]crop={size}:{size}:{left}:{top},format=rgb24,"
                   "loop=-1:1:0[base];[base][object]overlay=shortest=1:format=rgb,format=rgb24")
        self.frames = queue.Queue(3)
        self.closed = threading.Event()
        self.failed = False
        args = [exe, "-loglevel", "error", "-nostdin", "-stream_loop", "-1",
                "-threads", "1", "-c:v", "libvpx-vp9", "-i", str(ASSETS / (name + ".webm")),
                "-framerate", "30", "-threads", "1", "-i", str(ASSETS / (panel + ".png")),
                "-an", "-filter_complex_threads", "1", "-filter_complex", filters,
                "-threads", "1", "-f", "rawvideo", "-"]
        self.pipe = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.worker = threading.Thread(target=self._read, daemon=True)
        self.worker.start()

    def _read(self):
        try:
            while not self.closed.is_set():
                raw = self.pipe.stdout.read(self.size*self.size*3)
                if len(raw) != self.size*self.size*3:
                    raise EOFError
                frame = self.header + raw
                while not self.closed.is_set():
                    try:
                        self.frames.put(frame, timeout=.08)
                        break
                    except queue.Full:
                        continue
        except (EOFError, OSError):
            self.failed = not self.closed.is_set()
        finally:
            self.pipe.stdout.close()
            self.pipe.wait()

    def close(self):
        self.closed.set()
        if self.pipe.poll() is None:
            self.pipe.kill()
        self.worker.join(.25)


class Motion:
    def __init__(self, canvas, enabled=True):
        self.c = canvas
        self.enabled = enabled
        self.visible = False
        self.tweens = {}
        self.clip = self.timer = self.name = self.target = None
        self.exe = decoder()
        self.bad = set()
        self.photo = tk.PhotoImage(master=canvas)
        self.count = 0
        self.probe = None
        self.mapped = False
        canvas.bind("<Map>", lambda e: self.map_changed(True))
        canvas.bind("<Unmap>", lambda e: self.map_changed(False))
        canvas.bind("<Visibility>", self._visibility)

    def _visibility(self, event):
        if self.mapped:
            self.show(str(event.state) != "VisibilityFullyObscured")

    def map_changed(self, mapped):
        self.mapped = mapped
        if self.probe:
            self.c.after_cancel(self.probe)
            self.probe = None
        self.show(mapped)
        if mapped and self.enabled and os.name == "nt":
            self._check_cover()

    def _check_cover(self):
        # DWM can leave a covered Tk window mapped. Query hit targets only
        # inside this canvas. Never inspect or store other applications' data.
        import ctypes
        from ctypes.wintypes import POINT
        hit = ctypes.windll.user32.WindowFromPoint
        hit.argtypes = [POINT]
        hit.restype = ctypes.c_void_p
        x, y = self.c.winfo_rootx(), self.c.winfo_rooty()
        own = self.c.winfo_id()
        w, h = self.c.winfo_width(), self.c.winfo_height()
        exposed = any(hit(POINT(x+dx, y+dy)) == own
                      for dx in (w//2, 8, w-8) for dy in (h//2, 8, h-8))
        if exposed != self.visible:
            self.show(exposed)
        self.probe = self.c.after(350, self._check_cover)

    @property
    def active(self):
        return self.visible and self.enabled and self.c.winfo_viewable()

    def tween(self, key, ms, paint):
        if key in self.tweens:
            self.c.after_cancel(self.tweens.pop(key)[0])
        start = time.monotonic()

        def tick():
            self.tweens.pop(key, None)
            t = min(1, (time.monotonic() - start) * 1000 / ms) if self.active else 1
            paint(t)
            if t < 1:
                self.tweens[key] = self.c.after(16, tick), paint
        # The synchronous first frame must start at the previous position even
        # when the system clock advances a whole tick during setup.
        if self.active:
            paint(0)
            self.tweens[key] = self.c.after(16, tick), paint
        else:
            paint(1)

    def finish(self):
        for timer, paint in list(self.tweens.values()):
            self.c.after_cancel(timer)
            paint(1)
        self.tweens.clear()

    def show(self, visible):
        self.visible = visible
        if not self.active:
            self.finish()
        self.attach(self.name, self.target, getattr(self, "still", None))

    def attach(self, name, target, still):
        if self.clip and (not self.active or self.name != name):
            if self.timer:
                self.c.after_cancel(self.timer)
            self.timer = None
            self.clip.close()
            self.clip = None
        self.name, self.target, self.still = name, target, still
        if not name:
            return
        self.c.itemconfigure(target, image=self.photo if self.clip else still)
        if self.active and not self.clip and self.exe and name not in self.bad:
            try:
                self.clip = Clip(self.exe, name)
            except OSError:
                self.bad.add(name)
                return
            self.due = None
            self._next()

    def _next(self):
        self.timer = None
        if not self.active:
            self.show(False)
            return
        try:
            frame = self.clip.frames.get_nowait()
            self.photo.configure(data=frame, format="PPM")
            if self.due is None:
                self.c.itemconfigure(self.target, image=self.photo)
            self.count += 1
            now = time.monotonic()
            self.due = max(now, (self.due or now) + 1 / 30)
            delay = max(1, round((self.due - now) * 1000))
        except queue.Empty:
            if self.clip.failed:
                self.bad.add(self.name)
                self.show(False)
                return
            delay = 12
        self.timer = self.c.after(delay, self._next)
