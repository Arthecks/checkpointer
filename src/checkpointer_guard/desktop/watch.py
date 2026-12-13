"""Local quota polling, one advisory per level/window and short non-modal notices."""
from datetime import datetime

from .data import usage


class Monitor:
    def __init__(self, config):
        self.feed = config.with_name("claude-limits.json")
        self.cache = {"claude": {}, "codex": {}}
        self.sent = {}
        self.scope = {}

    def poll(self, reader, names):
        updates = {}
        for name in names:
            try:
                updates[name] = reader(name, cache=self.cache[name], feed=self.feed)
            except (OSError, ValueError, OverflowError, TypeError):
                self.cache[name].clear()
                updates[name] = None
        return updates

    def alerts(self, capture, prefs, now):
        if capture is None or capture.origin != "local":
            return []
        scope = getattr(capture, "workspace_key", None), getattr(capture, "quota_plan", None)
        if self.scope.get(capture.provider) != scope:
            self.scope[capture.provider] = scope
            for window in ("5h", "7d"):
                self.sent.pop((capture.provider, window), None)
        result = []
        for window in ("5h", "7d"):
            row, _ = usage(capture, prefs, window, now)
            if not row or row["state"] not in ("warn", "stop") or not row["resets_at"]:
                continue
            key = capture.provider, window
            reset, level = row["resets_at"], row["state"]
            old_reset, old_level = self.sent.get(key, (None, None))
            if old_reset and now < datetime.fromisoformat(old_reset):
                if old_level == "stop" or old_level == level:
                    continue
            self.sent[key] = reset, level
            result.append((capture.provider, window, level))
        return result


class Toast:
    """One bounded desktop popup, including when the main window is minimized."""
    def __init__(self, root):
        self.root = root
        self.window = None

    def show(self, text):
        import tkinter as tk
        self.close()
        win = self.window = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#527b7c")
        label = tk.Label(win, text=text, font=("Segoe UI", -14), justify="left",
                         padx=18, pady=14, fg="#e5f6f4", bg="#17252e", wraplength=370)
        label.pack(padx=1, pady=1)
        label.bind("<Button-1>", lambda _: self.close())
        win.geometry("-20-70")
        win.deiconify()
        self.timer = win.after(8000, self.close)

    def close(self):
        if self.window:
            self.window.after_cancel(self.timer)
            self.window.destroy()
            self.window = None
