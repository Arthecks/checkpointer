"""Modal Canvas sheets. File and directory selection remains native."""
import tkinter as tk
from tkinter.font import Font

from .glass import MINT, SOFT, WHITE
from .language import search_key
from .layout import stretch


class Sheet:
    def __init__(self, app, title, body="", *, options=None, entry=None, bounds=None,
                 confirm=False, search=False, selected=0):
        self.app, self.c = app, app.c
        self.title, self.body = title, body
        self.options, self.bounds = options, bounds
        self.initial, self.confirm = entry, confirm
        self.search, self.selected = search, selected
        self.done = tk.BooleanVar(self.c, False)
        self.result = self.field = None
        self.page = 0
        self.font = Font(root=self.c, family="Segoe UI", size=-13)
        self.lines = self.wrap(body)

    def wrap(self, body):
        lines = []
        space = self.font.measure(" ") or 1
        for paragraph in body.splitlines():
            # Continuation lines hang under the text after any indent and list marker.
            lead = len(paragraph) - len(paragraph.lstrip(" ›✓–•"))
            hang = " " * round(self.font.measure(paragraph[:lead]) / space)
            if self.font.measure(hang) > 200:
                hang = ""
            while self.font.measure(paragraph) > 401:
                lo, hi = 1, len(paragraph)
                while lo < hi:
                    mid = (lo+hi+1)//2
                    if self.font.measure(paragraph[:mid]) <= 401:
                        lo = mid
                    else:
                        hi = mid-1
                end = paragraph.rfind(" ", len(hang)+1, lo+1)
                end = end if end > lo//2 else lo
                lines.append(paragraph[:end])
                paragraph = hang + paragraph[end:].lstrip()
            lines.append(paragraph)
        return lines

    def finish(self, result=None):
        self.result = result
        self.done.set(True)

    def accept(self):
        if self.options is not None:
            if self.visible:
                self.finish(self.visible[self.selected])
        elif self.field:
            value = self.field.get().strip()
            if self.bounds:
                lo, hi = self.bounds
                if not (value.isdecimal() and len(value) <= 6 and lo <= int(value) <= hi):
                    self.c.itemconfigure(self.prompt, fill="#ffba92")
                    self.field.selection_range(0, "end")
                    return
                value = int(value)
            self.finish(value)
        elif self.confirm:
            self.finish(True)
        else:
            self.finish()

    def move(self, direction):
        if self.options is not None and self.visible:
            self.selected = (self.selected+direction) % len(self.visible)
            self.choices()
        elif self.bounds:
            lo, hi = self.bounds
            text = self.field.get()
            value = int(text) if text.isdecimal() and len(text) <= 6 else int(self.initial)
            self.field.delete(0, "end")
            self.field.insert(0, str(min(hi, max(lo, value+direction))))
        elif len(self.lines) > 13:
            self.page = max(0, min((len(self.lines)-1)//13, self.page+direction))
            self.content()
        return "break"

    def choices(self, changed=False):
        if changed:
            self.selected = 0
        query = search_key(self.field.get().strip()) if self.field else ""
        self.visible = [i for i, name in enumerate(self.options) if query in search_key(name)]
        self.c.delete("choices")
        self.app.actions = self.app.actions[:self.fixed]
        self.app.selected = -1
        self.c.delete("focus")
        y = self.top + (133 if self.search else 86)
        if not self.visible:
            self.app.text(self.dx+540, y, "No results", 13, SOFT, anchor="center", tags="choices")
        for row, index in enumerate(self.visible):
            cy = y+row*43
            if row == self.selected:
                self.c.addtag_withtag("choices", self.app.art(self.dx+540, cy, "choice"))
                self.app.text(self.dx+723, cy, "✓", 14, MINT, tags="choices")
            self.app.text(self.dx+354, cy, self.options[index], 13, MINT if row == self.selected else WHITE,
                          tags="choices", localize=False)
            self.app.action(self.dx+540, cy, 408, 39, lambda i=index: self.finish(i))

    def content(self):
        self.c.delete("body")
        self.prompt = self.c.create_text(self.dx+336, self.top+66, anchor="nw", font=self.font,
                                         text="\n".join(self.lines[self.page*13:self.page*13+13]),
                                         fill=SOFT, tags="body")
        if len(self.lines) > 13:
            self.app.text(self.dx+404, self.bottom-44, f"{self.page+1} / {(len(self.lines)+12)//13}",
                          12, SOFT, anchor="center", tags="body")

    def key(self, e):
        if e.keysym == "Escape":
            self.finish()
        elif e.keysym in ("Return", "KP_Enter", "space") and not (
                e.keysym == "space" and self.field and e.widget == self.field):
            if self.app.selected >= 0:
                self.app.activate(e)
            elif not self.confirm:
                self.accept()
            else:
                self.finish()
        elif e.keysym in ("Tab", "ISO_Left_Tab"):
            self.app.focus_next(-1 if e.state & 1 else 1)
        elif e.keysym in ("Up", "Down"):
            return self.move((1 if self.bounds else -1) * (1 if e.keysym == "Up" else -1))
        else:
            return None
        return "break"

    def recenter(self):
        c = self.c
        if c.winfo_width() < 2:
            return
        x = round(c.canvasx(c.winfo_width()/2))
        y = round(c.canvasy(c.winfo_height()/2))
        dx, dy = x-540-self.dx, y-(self.top+self.bottom)//2
        self.dx += dx
        self.top += dy
        self.bottom += dy
        self.app.clear_light()
        for item in c.find_all():
            if item > self.shade:
                c.move(item, dx, dy)
        self.app.actions = [(cx+dx, cy+dy, *args) for cx, cy, *args in self.app.actions]
        veil = self.app.image("veil")
        self.veil = stretch(stretch(veil, [(10, max(0, c.winfo_width()-veil.width()))]),
                            [(10, max(0, c.winfo_height()-veil.height()))], True)
        c.itemconfigure(self.shade, image=self.veil)
        c.coords(self.shade, c.canvasx(0), c.canvasy(0))

    def show(self):
        a = self.app
        if a.dialog:
            return None
        a.dialog = self
        a.motion.finish()
        a.motion.attach(None, None, None)
        a.actions.clear()
        a.selected = -1
        a.clear_light()
        self.c.delete("focus")
        self.dx = 0
        self.shade = a.art(0, 0, "veil", "nw")
        size = 584 if self.search or len(self.lines) > 6 else 320
        if size == 320 and (len(self.lines)>2 or self.bounds):
            size = 420
        if self.options is not None and not self.search:
            # Leave every option row clear of the bottom buttons.
            rows = len(self.options)
            size = max(size, 320 if rows <= 2 else 420 if rows <= 4 else 584)
        self.top, self.bottom = 337-size*3//8, 337+size*3//8
        a.art(self.dx+540, 337, "dialog"+str(size))
        a.art(345, self.top+36, "icon-"+("target" if self.search else "layers"))
        a.text(365, self.top+36, self.title, 18, WHITE, True)
        self.content()
        if self.initial is not None or self.search:
            y = self.top + (83 if self.search else 147)
            a.art(self.dx+540, y, "field")
            self.field = tk.Entry(self.c, relief="flat", bd=0, highlightthickness=0,
                                  background="#101c27", foreground=WHITE, insertbackground=MINT,
                                  selectbackground="#276051", selectforeground=WHITE,
                                  font=("Segoe UI", -14))
            self.c.create_window(self.dx+540, y, window=self.field, width=280 if self.bounds else 375)
            self.field.insert(0, str(self.initial if self.initial is not None else ""))
            self.field.selection_range(0, "end")
            if self.bounds:
                a.button(359, y, "−", lambda: self.move(-1), 36)
                a.button(721, y, "+", lambda: self.move(1), 36)
        y = self.bottom-43
        if self.confirm or (self.field and not self.search):
            a.button(557, y, "Cancel", self.finish, 144)
            title = "Confirm" if self.confirm else "Save" if self.bounds else "Continue"
            a.button(686, y, title, self.accept, 144, MINT)
        else:
            a.button(686, y, "Close", self.finish, 144)
        if len(self.lines)>13:
            a.button(351, y, "‹", lambda: self.move(-1), 36)
            a.button(457, y, "›", lambda: self.move(1), 36)
        self.fixed = len(a.actions)
        if self.options is not None:
            self.choices()
        if self.search:
            self.field.bind("<KeyRelease>", lambda e: self.choices(True)
                            if e.keysym not in ("Up", "Down", "Tab", "Return") else None)
        self.recenter()
        entry = self.field or self.c
        entry.focus_set()
        bindings = []
        for name in ("<KeyPress>", "<Tab>", "<Shift-Tab>", "<Return>", "<space>"):
            bindings.append((name, entry.bind(name), entry.bind(name, self.key)))
        try:
            self.c.wait_variable(self.done)
        finally:
            for name, old, token in bindings:
                entry.unbind(name, token)
                if old:
                    entry.tk.call("bind", entry._w, name, old)
            if self.field:
                self.field.destroy()
            # Release the Tcl variable here on the UI thread, even if callbacks form cycles.
            self.done = None
            a.dialog = None
            a.resize_window()
            a.draw()
            self.c.focus_set()
        return self.result
