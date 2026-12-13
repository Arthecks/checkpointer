"""Resize the unlabelled glass plates without resampling their rounded edges."""
from dataclasses import dataclass
import math
import struct
import tkinter as tk
import zlib


@dataclass(frozen=True)
class Layout:
    width: int = 1080
    height: int = 675

    @property
    def inset(self):
        return 105 if self.width < 1080 else 0

    @property
    def extra(self):
        return max(0, self.width+self.inset-1080)

    @property
    def down(self):
        return max(0, self.height-675)

    @property
    def split(self):
        return self.extra // 2


def stretch(source, cuts, vertical=False):
    """Insert flat strips or remove interior pixels at each design seam."""
    if not any(delta for _, delta in cuts):
        return source
    length = source.height() if vertical else source.width()
    target = tk.PhotoImage(master=source)
    def copy(start, stop, dest, amount=1):
        if start >= stop:
            return
        region = (0, start, source.width(), stop) if vertical else (start, 0, stop, source.height())
        xy = (0, dest) if vertical else (dest, 0)
        zoom = (1, amount) if vertical else (amount, 1)
        source.tk.call(str(target), "copy", str(source), "-from", *region, "-to", *xy, "-zoom", *zoom)
    pos = shift = 0
    for seam, delta in cuts:
        copy(pos, seam, pos+shift)
        if delta > 0:
            copy(seam, seam+1, seam+shift, delta)
        pos = seam-min(0, delta)
        shift += delta
    copy(pos, length, pos+shift)
    return target


def plate(source, layout, page=None):
    left, right = layout.split, layout.extra-layout.split
    if page is None:
        cuts = [(56, -layout.inset), (670, layout.extra)]
        y = 370
    else:
        # Avoid the three native video crops. Coordinates are panel-relative.
        cuts = [(370 if page == 1 else 218, left), (698, right)]
        y = 457
    return stretch(stretch(source, cuts), [(y, layout.down)], vertical=True)


def ribbons(master, width, height):
    """Soft, full-height, slanted transmission band with no radial highlight."""
    def chunk(name, data):
        return struct.pack(">I", len(data))+name+data+struct.pack(">I", zlib.crc32(name+data))
    rows = []
    for y in range(height):
        v = (y+.5)/height
        opacity = 255 * math.sin(math.pi*v)**.55
        alpha = bytearray()
        for x in range(width):
            u = (x+.5)/width
            band = math.sin(math.pi*u)**1.6
            bias = 1-.52*abs(u-.76+.52*v)
            alpha.append(round(opacity*band*bias))
        rows.append(bytes(alpha))
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    images = []
    for level in range(10):
        table = bytes(round(i*level*5/255) for i in range(256))
        raw = bytearray()
        for row in rows:
            raw.append(0)
            line = bytearray((174, 234, 229, 0))*width
            line[3::4] = row.translate(table)
            raw.extend(line)
        data = (bytes.fromhex("89504e470d0a1a0a") + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(raw, 1)) + chunk(b"IEND", b""))
        images.append(tk.PhotoImage(master=master, data=data, format="png"))
    return images


class Rail(tk.Canvas):
    """Themed scrollbar. The viewport owns all scrolling and bounds."""
    def __init__(self, owner, axis):
        super().__init__(owner, width=12, height=12, bg="#111920", highlightthickness=0)
        self.horizontal = axis == "x"
        self.scroll = owner.c.xview_moveto if self.horizontal else owner.c.yview_moveto
        self.thumb = self.create_line(0, 0, 0, 0, fill="#609e98", width=6, capstyle="round")
        self.first, self.last = 0., 1.
        self.bind("<Configure>", lambda e: self.update_thumb())
        self.bind("<Button-1>", self.press)
        self.bind("<B1-Motion>", self.drag)

    def length(self):
        return max(1, self.winfo_width() if self.horizontal else self.winfo_height())

    def update_thumb(self, start=None, end=None):
        if start is not None:
            self.first, self.last = float(start), float(end)
        lo = self.first*self.length()+4
        hi = max(lo+1, self.last*self.length()-4)
        self.coords(self.thumb, *((lo,6,hi,6) if self.horizontal else (6,lo,6,hi)))

    def position(self, event):
        return (event.x if self.horizontal else event.y)/self.length()

    def press(self, event):
        pos = self.position(event)
        self.grip = pos-self.first if self.first <= pos <= self.last else (self.last-self.first)/2
        self.drag(event)

    def drag(self, event):
        if not self.master.dialog:
            self.master.clear_light()
            self.scroll(self.position(event)-self.grip)
