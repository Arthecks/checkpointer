"""The six native views share the approved 1080 x 675 V3.2 surfaces."""
from datetime import datetime, timedelta
from .language import LANGUAGES, date_label
from .sheets import Sheet

from .data import usage
from .glass import BLUE, Glass, LINE, MINT, SOFT, WHITE

PROVIDERS = ("claude", "codex")
ORANGE, RED, GREY = "#ffb27a", "#ff7a7a", "#8796a4"
TITLE = {"claude": "Claude Code", "codex": "Codex"}


def duration(value, lang="en"):
    if value is None:
        return "—"
    if lang == "tr":
        if value < 60:
            return f"{value:.1f} sn".replace(".", ",")
        m, s = divmod(round(value), 60)
        return f"{m} dk {s} sn" if m < 60 else f"{m//60} sa {m%60} dk"
    if value < 60:
        return f"{value:.1f}s"
    m, s = divmod(round(value), 60)
    return f"{m}m {s}s" if m < 60 else f"{m//60}h {m%60}m"


def short(value, limit=26):
    return value if len(value) <= limit else value[:limit-1]+"…"


class Views(Glass):
    last_tab = None

    def percent(self, amount):
        number = f"{amount:.1f}".removesuffix(".0")
        return "%"+number.replace(".", ",") if self.prefs.language == "tr" else number+"%"

    def heading(self, x, y, symbol, title):
        self.art(x+8, y, "icon-"+symbol)
        self.text(x+23, y, title, 14, WHITE, True)

    def button(self, x, y, title, callback, width=120, color=SOFT):
        tag = f"control{len(self.actions)}"
        label = self.tr(title)
        pixels = max(28 if width == 36 else 66, self.font(12).measure(label)+24)
        shape = self.c.create_image(x, y, image=self.capsule("pill120", pixels), tags=tag)
        self.faces[tag] = shape, pixels
        self.text(x, y, label, 12, color, anchor="center", tags=tag, localize=False)
        self.action(x, y, pixels, 27, callback, tag)

    def tabs(self, y, values, selected):
        widths = [max(38, self.font(12, True).measure(self.tr(v))+18) for v in values]
        total = sum(widths)+4*(len(values)-1)
        if self.page >= 2:
            left = 1030+self.layout.extra-total
        elif self.page == 1:
            left = 1043+self.layout.extra-total
        else:
            left = 982+self.layout.extra-total
        self.c.create_image(left+total/2, y, image=self.capsule("pill120", total+6))

        def choose(value, goal, width):
            if value == selected:
                return
            self.last_tab = goal, width
            if self.page < 2:
                self.window = value
            else:
                self.filters[self.page] = value
                self.offset = 0
                self.selected_frame = None
            self.draw()

        labels = []
        centers = []
        for width in widths:
            centers.append(left+width/2)
            left += width+4
        index = values.index(selected)
        goal, span = centers[index], widths[index]
        for value, cx, width in zip(values, centers, widths):
            item = self.text(cx, y, value, 12, WHITE if selected == value else SOFT,
                             selected == value, "center")
            labels.append((item, cx, selected == value))
            self.action(cx, y, width, 28, lambda v=value: choose(v, goal, span))
        start, old_width = self.last_tab or (goal, span)
        marker = self.glide("lens", "x", start, goal, y, labels, span, old_width)
        self.c.tag_lower(marker, labels[0][0])
        self.last_tab = None

    def quota_look(self, key, row, color):
        """(kind, colour, state label, value) for one provider's selected window.

        kind: limit (red, "!"), warn (orange), ok (provider colour), stale (grey, last
        value and its time), none (grey dash). A stale value is never drawn as current.
        """
        capture = self.captures.get(key)
        value = float(row["value"]) if row and row.get("value") is not None else None
        now = datetime.now().astimezone()

        def stamp(when):
            when = when.astimezone()
            text = when.strftime("%H:%M")
            return text if when.date() == now.date() else date_label(when, self.prefs.language)+" "+text
        reported = getattr(capture, "limit_reached", None)
        if reported:
            # A client stops sending usage while blocked: date the report and age it like any measurement.
            at = getattr(capture, "limit_at", None) or capture.observed_at
            if at and now-at > timedelta(hours=5):
                return "none", GREY, self.tr("Limit reported {time} · not current", time=stamp(at)), None
            if at and now-at > timedelta(minutes=5):
                return "limit", RED, self.tr("Limit reached · {time}", time=stamp(at)), value
        if reported or (row and row["state"] in ("ok", "warn", "stop") and value is not None and value >= 100):
            return "limit", RED, "Limit reached", value
        if row and row["state"] in ("warn", "stop") and value is not None:
            return "warn", ORANGE, row["state"].title(), value
        if row and row["state"] == "ok" and value is not None:
            return "ok", color, "Ok", value
        if row and row["state"] == "stale" and value is not None and capture and capture.observed_at:
            return "stale", GREY, self.tr("Stale · updated {time}", time=stamp(capture.observed_at)), value
        if not row and key == "claude" and getattr(capture, "surface", None) == "desktop":
            return "none", GREY, "No quota in desktop app", None
        return "none", GREY, row["state"].title() if row else "Unavailable", None

    def ring(self, x, y, r, look):
        kind, color, _, value = look
        box = (x-r, y-r, x+r, y+r)
        self.c.create_oval(*box, outline="#303c46", width=5)
        self.c.create_oval(x-r+5, y-r+5, x+r-5, y+r-5, outline="#415160")
        if kind == "none":
            self.text(x, y, "—", 21, GREY, True, "center")
            return
        size = 16 if r > 35 else 15
        if kind == "limit":
            value = max(value or 100, 100)
        arc = self.c.create_arc(*box, start=90, extent=0, outline=color, width=4, style="arc")
        label = self.text(x, y, "", size, WHITE if kind != "stale" else GREY, True, "center")
        def paint(t):
            amount = value * (1 - (1-t)**3)
            self.c.itemconfigure(arc, extent=-min(359.99, amount*3.6))
            self.c.itemconfigure(label, text="!" if kind == "limit" else self.percent(amount))
        if self.animate_data and kind != "stale":
            self.motion.tween(("usage", x, y), 620, paint)
        else:
            paint(1)
        if kind == "limit":
            self.c.itemconfigure(label, fill=RED, font=self.font(24, True))

    def provider_card(self, index, detail):
        extra, split = self.layout.extra, self.layout.split
        growth = split if not index else extra-split
        key = PROVIDERS[index]
        color = BLUE if index else MINT
        row, rows = usage(self.captures.get(key), self.prefs, self.window)
        look = self.quota_look(key, row, color)
        kind, tint, state, _ = look
        reset = row.get("resets_at") if row else None
        note = "No reset time"
        if reset:
            when = datetime.fromisoformat(reset).astimezone()
            note = self.tr("Resets {time}", time=date_label(when, self.prefs.language)+when.strftime(" %H:%M"))
        quota = self.tr("{window} quota", window=self.tr(self.window))
        if not detail:
            y = 158+103*index
            self.heading(720+split, y, key, TITLE[key])
            self.text(720+split, y+23, self.sources[key], 11, SOFT)
            self.text(720+split, y+46, quota+"   ·   "+self.tr(state), 12, color if kind == "ok" else tint,
                      localize=False, limit=228+extra)
            self.ring(990+extra, y+18, 32, look)
            return
        x = 436+(322+split)*index
        self.heading(x, 157, key, TITLE[key])
        self.button(x+236+growth, 157, "Import", lambda: self.provider(key, True), 96)
        self.line(x, 182, x+277+growth)
        self.ring(x+48, 242, 42, look)
        self.text(x+110, 216, quota, 11, SOFT)
        self.text(x+110, 239, self.tr(state), 16, color if kind == "ok" else tint, True, limit=166+growth,
                  localize=False)
        self.text(x+110, 262, note, 11, SOFT)
        self.line(x, 301, x+277+growth)
        self.text(x, 324, self.sources[key], 12, SOFT)
        self.button(x+61, 352, "Usage details", lambda: self.details(key), 144)
        self.button(x+214+growth, 352, "Read local", lambda: self.provider(key), 144)

    def details(self, key):
        _, rows = usage(self.captures.get(key), self.prefs, self.window)
        lines = [self.tr(self.sources[key]), self.tr("Account ownership unverified. Billing unknown."), ""]
        capture = self.captures.get(key)
        if capture and capture.observed_at:
            lines.append(self.tr("Observed UTC") + "  " + capture.observed_at.strftime("%Y-%m-%d %H:%M:%S"))
        for r in rows[:20]:
            value = str(r["value"]) if r["value"] is not None else "—"
            period = "/".join(self.tr(part) for part in r["window"].split("/"))
            if self.prefs.language == "tr" and period.endswith("m") and "/" in period:
                period = period[:-1]+" dk"
            bucket = self.tr(r["bucket"]).replace("other-", self.tr("other-"))
            lines.append(f"{period} / {bucket}   {short(value)} {self.tr(r['unit'])}   ·   {self.tr(r['state'].title())}")
        if capture and capture.desktop_history:
            history = capture.desktop_history
            when = datetime.fromisoformat(history["observed_at"])
            lines.extend(["", self.tr("Desktop history · unverified · no reset times"),
                          self.tr("Observed UTC")+"  "+when.strftime("%Y-%m-%d %H:%M:%S")])
            for window, label in (("five_hour", "5h"), ("seven_day", "7d")):
                if window in history:
                    lines.append(self.tr(label)+"   ·   "+self.percent(history[window]))
        elif not rows:
            lines.append(self.tr("No measurements available."))
        self.inform(TITLE[key], "\n".join(lines))

    def stage(self, detail=False):
        grow = self.layout.split
        self.heading(218, 108, "cube", "Render Guard")
        if not detail:
            self.button(660+grow, 108, "↗", lambda: self.goto(2), 36)
        info = self.render[1] if self.render else {}
        total = info.get("completed", 0)+info.get("remaining", 0)
        label = short(self.log.name, 19) if self.log else "No render log"
        self.text(218, 151, label, 17, WHITE, True, localize=not self.log, limit=203)
        self.text(218, 176, info.get("status", "Select a local event log").replace("_", " ").capitalize(), 12, SOFT)
        y = 281 if detail else 299
        if total:
            percent = info["completed"]*100/total
            self.text(218, y-72, self.percent(percent), 39, WHITE, True)
            self.text(218, y-39, self.tr("{done} of {total} frames", done=info["completed"], total=total), 12, SOFT)
        else:
            self.button(270, y-65, "Open log…", self.open_log, 144, MINT)
        self.text(218, y-19, self.tr("Layers" if detail else "Knot")+"   ·   "+self.tr("Decorative"), 10, SOFT)
        for i in range(106+int(grow/4.18)):
            self.c.create_rectangle(220+i*4.18, y+13, 222+i*4.18, y+19, outline="",
                                    fill=MINT if total and i+1 <= percent*(106+int(grow/4.18))/100 else LINE)
        for i, (title, value) in enumerate([
                ("Frames left", info.get("remaining", "—")),
                ("Avg. frame time", duration(info.get("average_seconds"), self.prefs.language)),
                ("Time left", duration(info.get("eta_seconds"), self.prefs.language))]):
            x = 220+i*(150+grow/3)
            self.text(x, y+38, title, 11, SOFT)
            self.text(x, y+58, value, 14, WHITE, True)

    def overview(self):
        extra, split = self.layout.extra, self.layout.split
        self.stage()
        self.heading(720+split, 108, "shield", "AI Guard")
        self.tabs(108, ["5h", "7d"], self.window)
        self.button(1019+extra, 108, "↗", lambda: self.goto(1), 36)
        for i in range(2):
            self.provider_card(i, False)
            self.line(720+split, 236+103*i, 1030+extra)
        self.text(720+split, 362, self.tr("Warning at {warn}%         ·         {margin}% safety margin", warn=self.prefs.warning, margin=self.prefs.margin), 11, SOFT)
        self.heading(218, 430, "layers", "Recent checkpoints")
        self.button(973+extra, 430, "View timeline  →", lambda: self.goto(3), 144)
        self.line(218, 456, 1030+extra)
        self.timeline(self.history_rows[:3+self.layout.down//53], 483)

    def ai(self):
        self.text(199, 101, "Usage by provider   /   Local snapshots only", 12, SOFT)
        self.tabs(101, ["5h", "7d"], self.window)
        self.text(214, 354, "Orbit", 13, WHITE, True)
        self.text(391, 354, "Decorative", 10, SOFT, anchor="e")
        for i in range(2):
            self.provider_card(i, True)
        self.heading(218, 424, "shield", "Integration status")
        self.text(1030+self.layout.extra, 424, "Automatic intervention off", 11, SOFT, anchor="e")
        for i, (title, note, status) in enumerate([
            ("Codex session matching", "An ID match cannot establish billing account ownership.",
             "ID matched" if getattr(self.captures.get("codex"), "session_match", False) else "Unverified"),
            ("Claude local usage", "Quotas come from the Checkpointer mod or the status line bridge.", self.sources["claude"]),
            ("Quota freshness", "Measurements expire after five minutes. Imported times are unverified.", "Advisory only")]):
            y = 451+(59+self.layout.down/3)*i
            self.line(218, y, 1030+self.layout.extra)
            self.text(218, y+19, title, 12, WHITE, True)
            self.text(218, y+39, note, 11, SOFT)
            self.text(1030+self.layout.extra, y+28, status, 12, BLUE, anchor="e")

    def pager(self, count, limit, y):
        self.offset = min(self.offset, max(0, (count-1)//limit*limit))
        if count <= limit:
            return
        def move(delta):
            self.offset += delta
            self.draw()
        if self.offset:
            self.button(920+self.layout.extra, y, "‹", lambda: move(-limit), 36)
        self.text(965+self.layout.extra, y, f"{self.offset//limit+1}/{(count-1)//limit+1}", 11, SOFT, anchor="center")
        if self.offset+limit < count:
            self.button(1012+self.layout.extra, y, "›", lambda: move(limit), 36)

    def render_view(self):
        extra, split, down = self.layout.extra, self.layout.split, self.layout.down
        self.stage(True)
        self.heading(720+split, 108, "clock", "Timing & output")
        if self.log:
            self.button(978+extra, 108, "Change log…", self.open_log, 120)
        info = self.render[1] if self.render else {}
        finish = info.get("estimated_finish_utc")
        frames = self.render[2] if self.render else None
        for i, (title, val) in enumerate([
            ("Status", info.get("status","—").replace("_"," ").capitalize()),
            ("Estimated finish", datetime.fromisoformat(finish).astimezone().strftime("%H:%M:%S") if finish else "—"),
            ("Format", short(str(info.get("format", "—")), 15)),
            ("Frame range", f"{frames[0]} – {frames[-1]}" if frames else "—"),
            ("Frame integrity", "Not checked")]):
            y = 136+38*i
            self.line(720+split, y, 1030+extra)
            self.text(720+split, y+19, title, 12, SOFT)
            self.text(1030+extra, y+19, val, 12, WHITE, anchor="e")
        if self.log:
            self.button(976+extra, 344, "Refresh", self.refresh, 120)
        self.heading(218, 410, "picture", "Frame sequence")
        self.tabs(410, ["All", "Written", "Pending"], self.filters[2])
        self.line(218, 433, 1030+extra)
        if not frames:
            self.text(625+split, 510+down/2, "No frame data available", 15, SOFT, anchor="center")
            return
        records = self.render[3]
        self.pager(len(frames), 240, 568+down)
        for i, n in enumerate(frames[self.offset:self.offset+240]):
            x, y = 219+i%60*(13.5+extra/60), 450+i//60*(22+down/4)
            done = n in records
            state = "Written" if done else "Pending"
            colour = MINT if done else "#485567"
            if self.filters[2] not in ("All", state):
                colour = "#263039"
            self.c.create_rectangle(x, y, x+9+extra/60, y+16+down/4, fill=colour,
                                    outline=WHITE if n==self.selected_frame else "")
            self.action(x+5+extra/120, y+8+down/8, 13+extra/60, 21+down/4, lambda n=n: self.select_frame(n))
        n = self.selected_frame
        note = "Select a frame" if n is None else self.tr("Frame {n}", n=n)+"   ·   "+self.tr("Written" if n in records else "Pending")
        self.text(219, 569+down, note, 12, SOFT)
        self.text(200, 618+down, "Event log only   ·   No render or recovery is started.", 11, SOFT)

    def select_frame(self, n):
        self.selected_frame = n
        self.draw()

    def timeline(self, rows, top):
        if not rows:
            y = top+30+self.layout.down/2
            self.text(625+self.layout.split, y, "No checkpoints in this view" if self.store else "No project selected",
                      15, WHITE, True, "center")
            if self.store:
                self.text(625+self.layout.split, y+29, "Select a different filter or save a milestone.", 12, SOFT, anchor="center")
            else:
                self.button(625+self.layout.split, y+39, "Choose project…", self.choose, 168, MINT)
            return
        for i, (when, kind, size, state) in enumerate(rows):
            y = top+53*i
            color = BLUE if kind == "Milestone" else MINT
            self.text(218, y, when.strftime("%H:%M"), 12, SOFT)
            self.text(218, y+17, date_label(when, self.prefs.language), 10, SOFT)
            if i:
                self.c.create_line(288, y-53, 288, y, fill=LINE)
            self.c.create_oval(284,y-4,292,y+4,fill=color,outline=LINE)
            self.art(326, y, "icon-file")
            self.text(347, y, short(self.store.source.name), 12, WHITE, True, localize=False, limit=229)
            self.text(591+self.layout.extra*0.459, y, kind, 12, color)
            self.text(762+self.layout.extra*0.670, y, f"{size/1048576:.2f} MiB" if size is not None else "—", 12, SOFT)
            self.text(933+self.layout.extra*0.881, y, state.title(), 12, MINT if state=="verified" else SOFT)

    def checkpoints(self):
        for i,(title,val) in enumerate([
            ("Saved checkpoints",len(self.history_rows)),
            ("Milestones",sum(row[1]=="Milestone" for row in self.history_rows)),
            ("Storage used",f"{sum(row[2] or 0 for row in self.history_rows)/1048576:.2f} MiB")]):
            self.text(218+(165+self.layout.extra/4)*i, 107, title, 11, SOFT)
            self.text(218+(165+self.layout.extra/4)*i, 133, val if self.store else "—", 17, WHITE, True)
        if self.store:
            self.button(928+self.layout.extra, 111, "Change project…", self.choose, 168)
            self.text(928+self.layout.extra, 143, short(self.store.source.name), 11, SOFT, anchor="center", localize=False, limit=210)
        self.heading(218, 212, "layers", "Checkpoint timeline")
        self.tabs(212, ["All","Periodic","Milestone"],self.filters[3])
        self.line(218, 241, 1030+self.layout.extra)
        rows = [r for r in self.history_rows if self.filters[3] in ("All",r[1])]
        count = 6+max(0, self.layout.down-10)//53
        self.pager(len(rows), count, 573+self.layout.down)
        self.timeline(rows[self.offset:self.offset+count], 270)
        if self.store:
            self.button(281, 573+self.layout.down, "Save milestone", self.milestone, 168, MINT)
            self.button(427, 573+self.layout.down, "Stop periodic" if self.period else "Enable periodic", self.periodic, 168)
            self.button(563, 573+self.layout.down, "Verify again", self.refresh, 144)
        self.text(199, 620+self.layout.down, "Saved files only   ·   Rotation applies to verified periodic copies. Milestones are retained.", 11, SOFT)

    def activity(self):
        self.heading(218,108,"activity","This session")
        self.tabs(108,["All","AI Guard","Render Guard","Checkpoints","Settings"],self.filters[4])
        self.line(218,136,1030+self.layout.extra)
        rows = [r for r in self.events if self.filters[4] in ("All",r[1])]
        count = 10+self.layout.down//44
        self.pager(len(rows), count, 607+self.layout.down)
        if not rows:
            self.text(625+self.layout.split,340+self.layout.down/2,"No matching activity",14,SOFT,anchor="center")
        for i,(when,kind,note) in enumerate(rows[self.offset:self.offset+count]):
            y=162+44*i
            self.text(218,y,when.strftime("%H:%M:%S"),11,SOFT)
            self.text(323,y,kind,12,BLUE)
            self.text(492,y,self.message(note),12,limit=530)
            self.line(323,y+21,1030+self.layout.extra)
        self.text(218,607+self.layout.down,"Local only   ·   Cleared on exit",11,SOFT)

    def settings(self):
        self.heading(218,107,"monitor","Appearance")
        self.heading(650+self.layout.split,107,"layers","Checkpoints")
        self.heading(218,363,"shield","AI Guard")
        self.button(983+self.layout.extra,363,"Integrations",self.integrations,120,MINT)
        def row(x, y, end, title, desc, label=None, key=None, limit=0):
            if y < 400:
                if x == 650:
                    x += self.layout.split
                    end += self.layout.extra
                else:
                    end += self.layout.split
            else:
                end += self.layout.extra
                y += (y-418)*self.layout.down/180
            self.line(x,y-29,end)
            self.text(x,y-7,title,12,WHITE,True)
            self.text(x,y+13,desc,11,SOFT)
            if key:
                self.button(end-47,y,label,lambda:self.edit(key,title,limit),120)
            elif label:
                self.text(end,y,label,12,SOFT,anchor="e")
        row(218,161,598,"Language","Interface language")
        self.button(551+self.layout.split,161,LANGUAGES[self.prefs.language]+"  ▾",self.choose_language,120,MINT)
        row(218,223,598,"Theme","Desktop colors","Graphite")
        row(218,285,598,"Motion","Controls and 3D signature")
        self.toggle(577+self.layout.split,285,self.toggle_motion)
        row(650,161,1030,"Save interval","Changed files only",self.tr("{n} min", n=self.prefs.minutes),"minutes",1440)
        row(650,223,1030,"Periodic copies","Maximum per project",str(self.prefs.keep),"keep",1000)
        row(650,285,1030,"Schedule","Enable in Checkpoints","On" if self.period else "Off")
        row(218,418,1030,"Warning threshold","Advisory usage level",self.percent(self.prefs.warning),"warning",99)
        row(218,480,1030,"Safety margin","Reserve before a stop recommendation",self.percent(self.prefs.margin),"margin",99)
        row(218,542,1030,"Checkpoint on alert","AI intervention disabled · one local copy only")
        self.button(983+self.layout.extra,542+124*self.layout.down/180,
                    "On" if self.protected else "Off",self.protect,120,MINT)
        self.text(199,608+self.layout.down,"Preferences are local. Project paths and usage data are not saved.",11,SOFT)
