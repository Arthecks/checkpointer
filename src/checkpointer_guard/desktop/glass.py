"""Native glass controls using precomputed surfaces from V3.2."""
import tkinter as tk
from tkinter import ttk
from tkinter.font import Font

from .layout import Layout, Rail, plate, ribbons, stretch

from .language import translate
from .motion import ASSETS, CLIPS, Motion, png, spring

WHITE, SOFT, MINT, BLUE = "#f1f3f5", "#c4d0dc", "#7ce5c0", "#90baff"
LINE = "#33414c"
PAGES = ("Overview", "AI Guard", "Render Guard", "Checkpoints", "Activity", "Settings")
NAV = [134, 174, 215, 255, 296, 566]


class Glass(ttk.Frame):
    def __init__(self, root, enabled):
        super().__init__(root)
        self.pack(fill="both", expand=True)
        self.c = tk.Canvas(self, width=1080, height=675, highlightthickness=0,
                           background="#10151b")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.c.grid(sticky="nsew")
        self.layout = Layout()
        self.plates = {}
        self.fonts = {}
        self.ribbon_cache = {}
        self.capsules = {}
        self.nav_y = None
        self.xrail, self.yrail = Rail(self, "x"), Rail(self, "y")
        self.c.configure(xscrollcommand=self.xrail.update_thumb, yscrollcommand=self.yrail.update_thumb,
                         scrollregion=(0, 0, 1080, 675), xscrollincrement=1, yscrollincrement=1)
        self.c.bind("<MouseWheel>", self.wheel)
        self.c.bind("<Button-4>", self.wheel)
        self.c.bind("<Button-5>", self.wheel)
        self.images = {}
        self.motion = Motion(self.c, enabled)
        self.actions = []
        self.faces = {}
        self.dialog = None
        self.hot = None
        self.light = None
        self.pending = None
        self.paint_id = None
        self.selected = -1
        self.pressed = None
        self.c.bind("<ButtonPress-1>", self.press)
        self.c.bind("<ButtonRelease-1>", self.release)
        self.c.bind("<Motion>", self.hover)
        self.c.bind("<Leave>", lambda e: self.fade_light())
        self.c.bind("<Tab>", lambda e: self.focus_next(1))
        self.c.bind("<Shift-Tab>", lambda e: self.focus_next(-1))
        for key in ("<Return>", "<space>"):
            self.c.bind(key, self.activate)
        self.c.focus_set()

    def viewport(self, w, h):
        # The icon rail frees 105 px. Below that, scroll instead of shrinking type.
        vertical = h < 675
        horizontal = w-12*vertical < 975
        vertical = h-12*horizontal < 675
        view = Layout(w-12*vertical, h-12*horizontal)
        if view == self.layout:
            return False
        if horizontal:
            self.xrail.grid(row=1, column=0, sticky="ew")
        else:
            self.xrail.grid_remove()
        if vertical:
            self.yrail.grid(row=0, column=1, sticky="ns")
        else:
            self.yrail.grid_remove()
        self.layout = view
        self.plates.clear()
        self.c.config(scrollregion=(view.inset, 0, 1080+view.extra, 675+view.down))
        self.c.xview_moveto(0)
        self.c.yview_moveto(0)
        return True

    def wheel(self, e):
        if self.dialog:
            return "break"
        self.clear_light()
        direction = -1 if e.num == 4 or e.delta > 0 else 1
        scroll = self.c.xview_scroll if e.state & 1 else self.c.yview_scroll
        scroll(direction*54, "units")
        return "break"

    def surface(self, name, page=None):
        if name not in self.plates:
            if page is not None:
                for key in list(self.plates):
                    if key != "shell":
                        self.plates.pop(key)
            self.plates[name] = plate(self.image(name), self.layout, page)
        return self.plates[name]

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = Font(root=self.c, family="Segoe UI", size=-size,
                                   weight="bold" if bold else "normal")
        return self.fonts[key]

    def capsule(self, key, width):
        width = round(width)
        if (key, width) not in self.capsules:
            source = self.image(key)
            delta = width-source.width()
            self.capsules[key, width] = stretch(source, [((source.width()-max(0,-delta))//2, delta)])
        return self.capsules[key, width]

    def image(self, key):
        if key not in self.images:
            with (ASSETS / (key + ".png")).open("rb") as source:
                self.images[key] = tk.PhotoImage(master=self.c, data=png(source), format="png")
        return self.images[key]

    def art(self, x, y, key, anchor="center"):
        return self.c.create_image(x, y, image=self.image(key), anchor=anchor)

    def tr(self, key, **values):
        return translate(self.prefs.language, key, **values)

    def text(self, x, y, value, size=12, color=WHITE, bold=False, anchor="w", **kw):
        if kw.pop("localize", True) and isinstance(value, str):
            value = self.tr(value)
        limit = kw.pop("limit", None)
        font = self.font(max(size, 12) if color == SOFT else max(size, 11), bold)
        if limit and font.measure(str(value)) > limit:
            # Only variable data (e.g. file names) needs ellipsis.
            text = str(value)
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo+hi+1)//2
                if font.measure(text[:mid]+"…") <= limit:
                    lo = mid
                else:
                    hi = mid-1
            value = text[:lo]+"…"
        item = self.c.create_text(x, y, text=value, fill=color, anchor=anchor, font=font, **kw)
        return item

    def line(self, x, y, end):
        self.c.create_line(x, y, end, y, fill=LINE)

    def action(self, x, y, w, h, callback, tag=None):
        self.actions.append((x, y, w, h, callback, tag))

    def hit(self, e):
        for action in self.actions:
            x, y, w, h = action[:4]
            if abs(x-self.c.canvasx(e.x)) <= w/2 and abs(y-self.c.canvasy(e.y)) <= h/2:
                return action

    def focus_next(self, step):
        self.selected = (self.selected + step) % len(self.actions)
        x, y, w, h = self.actions[self.selected][:4]
        self.c.delete("focus")
        for pos, radius, start, length, scroll in (
                (x, w/2, self.c.canvasx(0), self.c.winfo_width(), self.c.xview_scroll),
                (y, h/2, self.c.canvasy(0), self.c.winfo_height(), self.c.yview_scroll)):
            if pos-radius < start or pos+radius > start+length:
                scroll(round(pos-start-length/2), "units")
        self.c.create_rectangle(x-w/2, y-h/2, x+w/2, y+h/2, outline=BLUE, tags="focus")
        return "break"

    def activate(self, event):
        if self.selected >= 0:
            self.actions[self.selected][4]()

    def clear_light(self):
        tween = self.motion.tweens.pop("illumination", None)
        if tween:
            self.c.after_cancel(tween[0])
        if self.paint_id:
            self.c.after_cancel(self.paint_id)
        self.paint_id = self.pending = self.hot = self.light = None
        self.c.delete("reflection")

    def fade_light(self):
        if not self.hot:
            return
        if not self.motion.active or self.light is None:
            self.clear_light()
            return
        if self.paint_id:
            self.c.after_cancel(self.paint_id)
            self.paint_id = None
        self.hot = None
        start = self.level
        def fade(t):
            if t == 1:
                self.c.delete("reflection")
                self.light = None
            else:
                self.set_light(round(start*(1-t)**2))
        self.motion.tween("illumination", 330, fade)

    def set_light(self, level):
        self.level = level
        self.c.itemconfigure(self.light, image=self.band[level])

    def hover(self, e):
        hit = self.hit(e)
        cursor = "hand2" if hit else ""
        if self.c["cursor"] != cursor:
            self.c.configure(cursor=cursor)
        if not hit or not self.motion.active or hit[2] < 34:
            self.fade_light()
            return
        if self.hot != hit:
            self.clear_light()
            self.hot = hit
        px = self.c.canvasx(e.x)
        if self.pending != px:
            self.pending = px
            if not self.paint_id:
                self.paint_id = self.c.after(15, self.reflect)

    def reflect(self):
        self.paint_id = None
        if not self.motion.active or not self.hot:
            self.clear_light()
            return
        x, y, w, h = self.hot[:4]
        size = (120, 34) if w >= 125 else (72, 25) if w >= 78 else (34, 22)
        if self.light is None:
            if size not in self.ribbon_cache:
                self.ribbon_cache[size] = ribbons(self.c, *size)
            self.band = self.ribbon_cache[size]
            self.light = self.c.create_image(x, y, image=self.band[0], tags="reflection")
            self.motion.tween("illumination", 130, lambda t: self.set_light(round(9*t)))
        offset = (self.pending-x) * (1-size[0]*.74/w)
        self.c.coords(self.light, x+offset, y)

    def press(self, e):
        self.pressed = self.hit(e)
        if self.pressed and self.motion.active:
            x, y, w, h, _, tag = self.pressed
            if tag:
                self.c.move(tag, 0, 2)
                shape, width = self.faces[tag]
                self.c.itemconfigure(shape, image=self.capsule("down120", width))
            self.clear_light()


    def release(self, e):
        hit, self.pressed = self.pressed, None

        if hit and hit[5] and self.c.coords(self.faces[hit[5]][0])[1] != hit[1]:
            self.c.move(hit[5], 0, -2)
            shape, width = self.faces[hit[5]]
            self.c.itemconfigure(shape, image=self.capsule("pill120", width))
        if hit and hit == self.hit(e):
            hit[4]()

    def clear(self):
        self.clear_light()
        self.motion.finish()
        self.c.delete("all")
        self.actions.clear()
        self.faces.clear()
        self.pressed = None
        self.selected = -1

    def glide(self, key, axis, start, end, fixed, labels=None, width=150, old_width=None):
        vertical = axis == "y"
        marker = self.c.create_image(0, 0, tags=key)
        def paint(t):
            progress, velocity = spring(t)
            pos = start + (end-start)*progress
            if vertical:
                # Never overshoot into the adjacent row, even from Settings.
                pos = end + (start-end)*(1-t)**3
                self.nav_y = pos
                frame = min(round(velocity*10), 4)
                face = self.capsule("marker"+str(frame), width-frame*2)
                self.c.coords(marker, fixed, pos)
            else:
                span = width + ((old_width or width)-width)*(1-min(1, progress))
                face = self.capsule("lens0", round(span+velocity*19))
                self.c.coords(marker, pos, fixed)
            self.c.itemconfigure(marker, image=face)
            if labels:
                for label, center, bold in labels:
                    lens = max(0, 1-abs(center-pos)/36)*velocity
                    self.c.itemconfigure(label, font=self.font(12+round(3*lens), bold))
                    self.c.coords(label, center+(center-pos)*lens*.25, fixed)
        if start != end:
            self.motion.tween(key, 300 if vertical else 340, paint)
        else:
            paint(1)
        return marker

    def toggle(self, x, y, callback, animate=False):
        enabled = self.motion.enabled
        self.art(x, y, "rail"+str(int(enabled)))
        knob = self.art(x, y, "knob0")
        def paint(t):
            progress, speed = spring(t)
            self.c.coords(knob, x-7+(14*progress if enabled else 0), y)
            self.c.itemconfigure(knob, image=self.image("knob"+str(min(3, round(speed*8)))))
        if enabled and animate:
            self.motion.tween(("switch", y), 430, paint)
        else:
            paint(1)
        self.action(x, y, 42, 26, callback)

    def face(self, page, old, goto, toggle, animate=False):
        layout = self.layout
        pad, extra, down = layout.inset, layout.extra, layout.down
        positions = NAV[:-1]+[NAV[-1]+down]
        moving = "marker" in self.motion.tweens
        start = self.nav_y if self.nav_y is not None and (old != page or moving) else positions[page]
        self.clear()
        self.c.create_image(pad, 0, image=self.surface("shell"), anchor="nw")
        name = PAGES[page].lower().replace(" ", "-")
        self.c.create_image(183, 63, image=self.surface(name, page), anchor="nw")
        cx, width = (147, 43) if pad else (98, 150)
        self.glide("marker", "y", start, positions[page], cx, width=width)
        for i, label in enumerate(PAGES):
            if not pad:
                self.text(61, positions[i], label, 12, MINT if i == page else SOFT, i == page)
            self.action(cx, positions[i], width, 36, lambda i=i: goto(i))
        if not pad:
            self.text(28, 74, "WORKSPACE", 11, SOFT, True)
            self.text(60, 619+down, "Local only", 11, WHITE, True)
            self.text(60, 634+down, "v0.1.0a1", 11, SOFT)
        self.text(830+extra, 41, "Jump to", 12, SOFT)
        self.text(198, 41, PAGES[page], 25, WHITE, True)
        self.text(1008+extra, 41, "Motion", 12, SOFT, anchor="e")
        self.toggle(1030+extra, 41, toggle, animate)
        self.text(199, 654+down, "Observation only    ·    AI intervention disabled", 12, SOFT)
        if page < 3:
            name = ("signature", "orbit", "layers")[page]
            x, y = CLIPS[name][-2:]
            target = self.art(x+(0 if page == 1 else layout.split), y, name)
            self.motion.attach(name, target, self.image(name))
        else:
            self.motion.attach(None, None, None)
