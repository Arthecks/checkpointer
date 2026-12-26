"""Desktop controller. File access stays off the Tk thread."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gc
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

from .language import LANGUAGES
from .sheets import Sheet

from ..ai.adapters.common import timestamp
from .data import Settings, Store, config_path, read_log, read_provider
from .views import Views
from .integrations_ui import IntegrationsUI
from .watch import Monitor, Toast
from .glass import PAGES, SOFT
from .motion import ASSETS


class Desktop(IntegrationsUI, Views):
    def __init__(self, root, config=None):
        self.root = root
        self.config = config or config_path()
        self.events = []
        self.config_error = False
        try:
            self.prefs = Settings.load(self.config)
        except (OSError, TypeError, ValueError, RecursionError):
            self.prefs = Settings()
            self.config_error = True
            self.record("Settings", "Invalid configuration · defaults in memory")
        super().__init__(root, self.prefs.motion)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = self.store = self.log = self.render = self.period = None
        self.period_failed = False
        self.log_misses = 0
        self.history_rows = []
        self.monitor = Monitor(self.config)
        self.toast = Toast(root)
        self.poll_id = self.protected = self.monitor_future = None
        self.captures = {}
        self.sources = {"claude": "No export selected", "codex": "Not checked"}
        self.page, self.window = 0, "5h"
        self.filters = {2: "All", 3: "All", 4: "All"}
        self.offset = 0
        self.selected_frame = None
        self.notice = ""
        self.watch_id = self.age_id = self.collect_id = None
        self.root.title("Checkpointer")
        self.set_icon()
        root.resizable(True, True)
        root.minsize(560, 460)
        self.normal_size = (self.prefs.width, self.prefs.height)
        self.maximized = self.prefs.maximized
        if self.normal_size != (1080, 675):
            root.geometry(f"{min(self.prefs.width,root.winfo_screenwidth())}x"
                          f"{min(self.prefs.height,root.winfo_screenheight()-70)}")
        if self.maximized:
            try:
                root.state("zoomed")
            except tk.TclError:
                root.attributes("-zoomed", True)
        self.resize_id = None
        root.bind("<Configure>", self.configure_window)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.bind("<Control-k>", self.jump)
        if root.tk.call("tk", "windowingsystem") == "aqua":
            self.root.bind("<Command-k>", self.jump)
        self.root.bind("<F5>", lambda e: self.refresh())
        self.record("System", "Desktop opened · observation only")
        self.draw()
        self.poll_usage(initial=True)
        # First run only for the real preferences file. Explicit configs (tests, self-test) skip it.
        if config is None and not self.prefs.setup_done and not self.config_error:
            self.root.after(700, self.setup_wizard)

    def set_icon(self):
        """Window and taskbar icon from the approved knot logo."""
        try:
            self.icons = [tk.PhotoImage(master=self.root, file=str(ASSETS / f"app-icon-{size}.png"))
                          for size in (256, 48, 32, 16)]
            self.root.iconphoto(True, *self.icons)
        except tk.TclError:
            self.icons = []

    def configure_window(self, event):
        if event.widget is not self.root or self.root.state() in ("withdrawn", "iconic"):
            return
        if self.resize_id:
            self.after_cancel(self.resize_id)
        self.resize_id = self.after(80, self.resize_window)

    def resize_window(self):
        self.resize_id = None
        state = self.root.state()
        if state in ("withdrawn", "iconic"):
            return
        maximized = state == "zoomed"
        if self.root.tk.call("tk", "windowingsystem") == "x11":
            maximized = bool(self.root.attributes("-zoomed"))
        w, h = self.root.winfo_width(), self.root.winfo_height()
        if w < 480 or h < 400:
            return
        self.maximized = maximized
        if not maximized:
            self.normal_size = w, h
        if self.dialog:
            self.dialog.recenter()
        elif self.viewport(w, h):
            self.draw()

    def record(self, kind, text):
        self.events.insert(0, (datetime.now(), kind, text))
        del self.events[200:]

    def draw(self, previous=None, animate=False):
        if self.dialog:
            return
        self.face(self.page, self.page if previous is None else previous,
                  self.goto, self.toggle_motion, animate)
        self.animate_data = previous is not None or self.last_tab is not None
        self.action(873+self.layout.extra, 41, 146, 33, self.jump)
        (self.overview, self.ai, self.render_view, self.checkpoints,
         self.activity, self.settings)[self.page]()
        status = self.message(self.notice)
        if self.config_error:
            status = self.tr("Settings file invalid · changes are temporary")
        if self.period:
            status = self.tr("Periodic copies on")+"    ·    " + status
        if self.page < 3 and (not self.motion.exe or self.motion.bad):
            status = self.tr("Static signature")+"   ·   " + status
        self.text(1050+self.layout.extra, 654+self.layout.down, status, 12, SOFT, anchor="e", limit=525+self.layout.extra)

    def goto(self, index):
        old = self.page
        self.page, self.offset = index, 0
        self.draw(old)

    def message(self, note):
        if note.endswith("…"):
            return self.tr(note[:-1]) + "…"
        translated = self.tr(note)
        if translated != note:
            return translated
        return " · ".join(self.tr(part) for part in note.split(" · "))

    def jump(self, event=None):
        page = Sheet(self, "Jump to", options=[self.tr(p) for p in PAGES], search=True).show()
        if page is not None:
            self.goto(page)
        return "break"

    def choose_language(self):
        languages = list(LANGUAGES)
        selection = Sheet(self, "Language", options=[self.tr(name) for name in LANGUAGES.values()],
                          selected=languages.index(self.prefs.language)).show()
        if selection is not None:
            self.change(language=languages[selection])

    def inform(self, title, body):
        Sheet(self, title, self.tr(body)).show()

    def submit(self, kind, label, work, done, quiet=False, error=None):
        if self.job:
            if not quiet:
                self.root.bell()
            return False
        self.job = self.pool.submit(work)
        if not quiet:
            self.notice = label + "…"
            self.draw()

        def poll():
            if not self.job.done():
                self.root.after(60, poll)
                return
            future, self.job = self.job, None
            try:
                result = future.result()
            except Exception:
                # Never print paths, account details or parser input in the UI.
                self.notice = label + " · unavailable or invalid input"
                if error:
                    error()
                self.record(kind, self.notice)
            else:
                message = done(result)
                if not message and quiet:
                    return
                self.notice = message or label
                self.record(kind, self.notice)
            self.draw()
        self.root.after(50, poll)
        return True

    def poll_usage(self, initial=False):
        self.poll_id = self.root.after(5000, self.poll_usage)
        if self.job or self.dialog or self.monitor_future:
            return
        names = [k for k in self.sources if getattr(self.captures.get(k), "origin", None) != "imported"]
        if not names:
            return

        def received(updates):
            changed = False
            for name, entry in updates.items():
                if entry is not None and self.captures.get(name) == entry:
                    continue
                if entry is None:
                    if self.sources[name] == "No readable local data":
                        continue
                    self.captures.pop(name, None)
                    self.sources[name] = "No readable local data"
                else:
                    self.captures[name] = entry
                    self.sources[name] = "Local · unverified"
                changed = True
            if changed:
                self.schedule_expiry()
                self.check_alerts()
                if self.page in (0, 1, 4):
                    self.draw()

        def work():
            return self.monitor.poll(read_provider, names)

        if initial:
            self.submit("AI Guard", "Read local", work, received, quiet=True)
            return

        # Background observation must not occupy the interactive job slot.
        self.monitor_future = self.pool.submit(work)

        def collect():
            if not self.monitor_future.done():
                self.collect_id = self.root.after(60, collect)
                return
            future, self.monitor_future = self.monitor_future, None
            self.collect_id = None
            if not self.job and not self.dialog and not future.exception():
                received({name: entry for name, entry in future.result().items()
                          if getattr(self.captures.get(name), "origin", None) != "imported"})

        self.collect_id = self.root.after(60, collect)

    def check_alerts(self):
        now = datetime.now(timezone.utc)
        alerts = [item for entry in self.captures.values()
                  for item in self.monitor.alerts(entry, self.prefs, now)]
        if not alerts:
            return
        lines = ["Checkpointer  ·  " + self.tr("Local · unverified")]
        for provider, window, level in alerts:
            message = " · ".join([provider.title(), window, level.title()])
            self.record("AI Guard", message)
            lines.append(self.message(message))
        self.toast.show("\n".join(lines))
        if self.protected and not self.job and any(level == "stop" for _, _, level in alerts):
            store, self.protected = self.protected, None
            if store is self.store:
                self.save_copy(True)

    def protect(self):
        if self.protected:
            self.protected = None
        elif not self.store:
            self.inform("Checkpoint on alert", "Choose a saved project in Checkpoints first.")
        elif not self.job:
            store = self.store
            if Sheet(self, "Checkpoint on alert", self.tr(
                    "Save {file} to {folder} once at the next local stop alert from either provider? "
                    "The account is unverified. No AI session will be stopped.",
                    file=store.source.name, folder=store.folder), confirm=True).show():
                if store is self.store:
                    self.protected = store
        self.draw()

    def provider(self, name, imported=False):
        path = observed = None
        if imported:
            chosen = filedialog.askopenfilename(parent=self.root, title=self.tr("Choose usage JSON or JSONL"))
            if not chosen:
                return
            path = Path(chosen)
            when = Sheet(self, "Original observation time", self.tr(
                "ISO 8601 time including offset. Leave blank for embedded or unknown time."), entry="").show()
            if when is None:
                return
            if when.strip():
                try:
                    observed = timestamp(when.strip())
                except ValueError:
                    self.inform("Invalid timestamp", "Include the original UTC offset.")
                    return

        def received(capture):
            self.captures[name] = capture
            self.sources[name] = "Imported · unverified" if imported else "Local · unverified"
            self.schedule_expiry()
            self.check_alerts()
            return name.title() + " · snapshot read"
        def failed():
            self.captures.pop(name, None)
            self.sources[name] = "Import unavailable" if imported else "No readable local data"
        self.submit("AI Guard", name.title(), lambda: read_provider(name, path, observed, feed=self.monitor.feed),
                    received, error=failed)

    def schedule_expiry(self):
        """Redraw only at actual freshness boundaries, even if the window is hidden."""
        if self.age_id:
            self.root.after_cancel(self.age_id)
        now = datetime.now(timezone.utc)
        delays = []
        for capture in self.captures.values():
            if capture.observed_at is None or capture.observed_at > now:
                continue
            expires = capture.observed_at + timedelta(minutes=5)
            if expires > now:
                delays.append(expires - now)
                delays.extend(o.resets_at - now for o in capture.observations
                              if o.resets_at and now < o.resets_at < expires)
        self.age_id = None
        if delays:
            delay = int(min(delays).total_seconds()*1000) + 1
            self.age_id = self.root.after(delay, self.age)

    def age(self):
        self.age_id = None
        if self.page < 2:
            self.draw()
        self.schedule_expiry()

    def open_log(self):
        chosen = filedialog.askopenfilename(parent=self.root, title=self.tr("Choose Checkpointer render event log"))
        if not chosen or self.job:
            return
        self.log, self.render = Path(chosen), None
        self.filters[2], self.offset, self.selected_frame = "All", 0, None
        self.read_render()

    def read_render(self, quiet=False):
        if self.watch_id:
            self.root.after_cancel(self.watch_id)
            self.watch_id = None
        def watch():
            self.watch_id = self.root.after(5000, lambda: self.read_render(True))
        if quiet and (self.job or not self.motion.visible):
            watch()
            return
        path, last = self.log, self.render
        def work():
            try:
                return read_log(path, last)
            except (OSError, ValueError):
                # A busy log must not end the watch. Give up after three failed refreshes in a row.
                if quiet and last and self.log_misses < 2:
                    return None
                raise
        def done(value):
            if value is None:
                self.log_misses += 1
                watch()
                return
            self.log_misses = 0
            self.render = value
            if value[1]["status"] in ("running", "unknown"):
                watch()
            if value is not last:
                return "Render log · " + value[1]["status"].replace("_", " ").capitalize()
        def failed():
            self.render = None
            self.log_misses = 0
        self.submit("Render Guard", "Read log", work, done, quiet=quiet, error=failed)

    def choose(self):
        if self.job or self.period:
            self.inform("Project", "Finish the current task or disable periodic copies first.")
            return
        file = filedialog.askopenfilename(parent=self.root, title=self.tr("Choose a saved project"))
        if not file:
            return
        folder = filedialog.askdirectory(parent=self.root, title=self.tr("Choose checkpoint destination"), mustexist=True)
        if not folder:
            return
        def load():
            store = Store(Path(file), Path(folder))
            return store, store.audit()
        def done(result):
            self.protected = None
            self.store, self.history_rows = result
            self.offset = 0
            return "Project selected · history checked"
        self.submit("Checkpoints", "Select project", load, done)

    def milestone(self):
        if self.store and Sheet(self, "Milestone", self.tr(
                "Save a verified copy of {file} in {folder}?",
                file=self.store.source.name, folder=self.store.folder), confirm=True).show():
            self.save_copy(True)

    def save_copy(self, milestone):
        store, keep = self.store, self.prefs.keep
        def done(rows):
            if not milestone:
                self.period_failed = False
            if rows is not None:
                self.history_rows = rows
                self.offset = 0
                return "Milestone verified" if milestone else "Periodic copy verified"
        def failed():
            # One failure, e.g. while the project is being saved, must not end the protection.
            if milestone or not self.period:
                return
            self.notice = "Periodic copy failed · will try again"
            if not self.period_failed:
                self.period_failed = True
                self.schedule(1)
                self.toast.show("Checkpointer\n" + self.message(self.notice))
        self.submit("Checkpoints", "Save checkpoint", lambda: store.save(keep, milestone),
                    done, quiet=not milestone, error=failed)

    def stop_period(self):
        if self.period:
            self.root.after_cancel(self.period)
            self.period = None

    def schedule(self, minutes=None):
        self.stop_period()
        def tick():
            self.schedule()
            if not self.job:
                self.save_copy(False)
        self.period = self.root.after((minutes or self.prefs.minutes) * 60000, tick)

    def periodic(self):
        if self.period:
            self.stop_period()
            self.notice = "Periodic copies stopped"
        elif self.store and Sheet(self, "Periodic copies", self.tr(
                "Copy changes to {file} every {minutes} minutes to {folder}? Keep {keep} verified "
                "periodic copies until rotation. Scheduling stops when disabled or on exit.",
                file=self.store.source.name, minutes=self.prefs.minutes,
                folder=self.store.folder, keep=self.prefs.keep), confirm=True).show():
            self.period_failed = False
            self.schedule()
            self.notice = "Periodic copies scheduled"
        else:
            return
        self.record("Checkpoints", self.notice)
        self.draw()

    def refresh(self):
        if self.dialog or self.job:
            return
        if self.page == 3 and self.store:
            def done(rows):
                self.history_rows = rows
                self.offset = 0
                return "Integrity audit complete"
            self.submit("Checkpoints", "Check integrity", self.store.audit, done,
                        error=self.history_rows.clear)
        elif self.page in (0, 2) and self.log:
            self.read_render()
        elif self.page in (0, 1):
            self.provider("codex")

    def toggle_motion(self):
        self.change(motion=not self.motion.enabled)

    def edit(self, key, title, limit):
        low = 0 if key == "margin" else 1
        value = Sheet(self, title, self.tr("Choose a value from {lo} to {hi}.", lo=low, hi=limit),
                      entry=getattr(self.prefs, key), bounds=(low, limit)).show()
        if value is not None:
            self.change(**{key: value})

    def change(self, **values):
        try:
            updated = replace(self.prefs, **values)
        except ValueError:
            self.inform("Thresholds", "Warning plus safety margin must be below 100%.")
            return
        if not self.config_error:
            try:
                updated.save(self.config)
            except (ValueError, OSError):
                self.config_error = True
        self.prefs = updated
        if "warning" in values or "margin" in values:
            self.check_alerts()
        self.motion.enabled = updated.motion
        if "motion" in values:
            self.motion.map_changed(self.motion.mapped)
        if self.period and ("minutes" in values or "keep" in values):
            self.stop_period()
            self.notice = "Schedule changed · periodic copies stopped"
        else:
            self.notice = "Session settings" if self.config_error else "Settings saved locally"
        self.record("Settings", self.notice)
        self.draw(animate="motion" in values)

    def close(self):
        if self.dialog:
            self.dialog.finish()
            return
        if self.job and not self.job.done():
            self.notice = "Finishing local task · close again when ready"
            self.draw()
            return
        if self.resize_id:
            self.after_cancel(self.resize_id)
            self.resize_window()
        width, height = self.normal_size
        if not self.config_error:
            try:
                updated = replace(self.prefs, width=width, height=height, maximized=self.maximized)
                if updated != self.prefs:
                    updated.save(self.config)
            except (ValueError, OSError):
                self.config_error = True
        self.motion.map_changed(False)
        self.stop_period()
        self.toast.close()
        for timer in (self.age_id, self.watch_id, self.poll_id, self.collect_id):
            if timer:
                self.root.after_cancel(timer)
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.actions.clear()
        self.root.destroy()
        # Finalize unreachable Tk cycles on the owner thread before a new client
        # can start background work in this interpreter.
        gc.collect()


def app_identity():
    """Group the window under Checkpointer on the Windows taskbar, not Python."""
    import sys
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Checkpointer.Desktop")
        except (AttributeError, OSError):
            pass


def main():
    app_identity()
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
