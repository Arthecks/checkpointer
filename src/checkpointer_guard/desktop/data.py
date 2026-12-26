"""Read local evidence through the same parsers and policies as the CLI."""
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from ..ai.adapters import claude, claude_hook, claude_local, claude_mod, codex, local
from ..ai.adapters.common import MAX_BYTES, Capture, open_regular
from ..ai.models import Thresholds
from ..ai.report import report
from ..render import monitor
from ..render.checkpoints import Manager, inspect, plain, stamp


def config_path():
    if sys.platform == "win32":
        base = os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "Checkpointer" / "desktop.json"


@dataclass(frozen=True)
class Settings:
    motion: bool = True
    warning: int = 80
    margin: int = 10
    minutes: int = 5
    keep: int = 5
    language: str = "en"
    width: int = 1080
    height: int = 675
    maximized: bool = False
    setup_done: bool = False
    blender: str = ""

    def __post_init__(self):
        if type(self.motion) is not bool or any(type(x) is not int for x in
                                               (self.warning, self.margin, self.minutes, self.keep)):
            raise ValueError("Invalid setting type")
        if self.language not in ("en", "tr"):
            raise ValueError("Unsupported language")
        if (type(self.width) is not int or type(self.height) is not int
                or not 480 <= self.width <= 16384 or not 400 <= self.height <= 16384
                or type(self.maximized) is not bool):
            raise ValueError("Invalid window state")
        if type(self.setup_done) is not bool or type(self.blender) is not str or len(self.blender) > 1024:
            raise ValueError("Invalid integration settings")
        if self.blender and not Path(self.blender).is_absolute():
            raise ValueError("Blender path must be absolute")
        Thresholds(self.warning, self.margin)
        if not (1 <= self.minutes <= 1440 and 1 <= self.keep <= 1000):
            raise ValueError("Invalid checkpoint settings")

    @classmethod
    def load(cls, path):
        try:
            with open_regular(path) as f:
                raw = f.read(4097)
        except FileNotFoundError:
            return cls()
        if len(raw) > 4096:
            raise ValueError("Oversized configuration")
        return cls(**json.loads(raw))

    def save(self, path):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink() or (path.exists() and not plain(path)):
            raise ValueError("Unsafe configuration")
        out = NamedTemporaryFile(dir=path.parent, delete=False)
        temp = Path(out.name)
        try:
            with out:
                fields = asdict(self)
                if (self.width, self.height, self.maximized) == (1080, 675, False):
                    for field in ("width", "height", "maximized"):
                        fields.pop(field)
                if self.language == "en":
                    fields.pop("language")  # Existing preference files default to English.
                for key, default in (("setup_done", False), ("blender", "")):
                    if fields[key] == default:
                        fields.pop(key)
                out.write(json.dumps(fields, indent=2).encode())
                out.flush()
                os.fsync(out.fileno())
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def read_provider(provider, path=None, observed=None, *, cache=None, feed=None):
    if path is None:
        if provider == "claude":
            feed = feed or config_path().with_name("claude-limits.json")
            stopped = claude_hook.limit_reached_at(feed.with_name("claude-events.json"))
            measured = claude_mod.read(feed.with_name("claude-usage.json"))
            try:
                capture = claude_local.read_claude(feed, cache if cache is not None else {})
            except (OSError, ValueError):
                if measured is not None:
                    capture = measured
                elif stopped is None:
                    raise
                else:
                    capture = Capture("claude", "local", issues=["reply_unavailable"])
            if (measured is not None and capture is not measured
                    and not any(o.signal.metric == "quota" for o in capture.observations)):
                # Dated by the mod's own measurement, so the usual 5-minute check marks an old one stale.
                # The engine measures after each turn and whenever a window moves a whole point.
                # Build a new capture: the reply reader keeps the original in its cache.
                capture = replace(capture, observations=capture.observations + measured.observations,
                                  observed_at=measured.observed_at, measured_by_mod=True)
            # A later reply means the limit no longer stops Claude; never show an old stop as current.
            if stopped is not None and (capture.observed_at is None or capture.observed_at <= stopped):
                capture = replace(capture, limit_reached="rate_limit", limit_at=stopped)
            return capture
        if provider != "codex":
            raise ValueError("Select an export")
        return local.read_codex(datetime.now(timezone.utc), cache=cache)
    with open_regular(path) as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Export too large")
    return (claude if provider == "claude" else codex).parse(raw, observed_at=observed)


def usage(capture, prefs, window, now=None):
    if capture is None or capture.origin not in ("local", "imported"):
        return None, []
    data = report(capture, now=now or datetime.now(timezone.utc),
                  max_age=timedelta(minutes=5), thresholds=Thresholds(prefs.warning, prefs.margin))
    windows = ("five_hour", "/300m") if window == "5h" else ("seven_day", "/10080m")
    rows = data["observations"]
    candidates = [r for r in rows if r["metric"] == "quota" and r["scope"] == "account"
                  and r["window"].endswith(windows)]
    for row in rows:
        if row["metric"] != "quota" or row["scope"] != "account":
            continue
        reset = row["resets_at"]
        duration = timedelta(hours=5 if row["window"].endswith(("five_hour", "/300m")) else 168)
        if (not reset or row["bucket"] not in ("default", "codex")
                or (capture.observed_at and
                    datetime.fromisoformat(reset)-capture.observed_at > duration+timedelta(minutes=1))):
            row.update(state="unknown", reason="unverified_window", resets_at=None)
    return (candidates[0] if len(candidates) == 1 else None), rows


class LogChanged(ValueError):
    """The renderer wrote to the log while it was being read."""


def read_log(path, previous=None):
    for _ in range(2):
        try:
            return _read_log(path, previous)
        except LogChanged:
            continue
    return _read_log(path, previous)


def _read_log(path, previous):
    if not plain(path) or path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Unsupported log")
    before = stamp(path)
    if previous and previous[0] == before and previous[1]["status"] == monitor.owner(path):
        return previous
    summary, frames, _, records = monitor.read(path)
    if summary["format"] not in ("PNG", "JPEG", "OPEN_EXR", "OPEN_EXR_MULTILAYER", "TIFF", "BMP", "WEBP"):
        summary["format"] = "Other"
    if stamp(path) != before:
        raise LogChanged("Log changed during read")
    return before, summary, frames, records


def history(source, destination):
    store = Manager(source, destination, audit_only=True)
    entries = store.entries() if store.root.exists() else []
    rows = []
    for folder in reversed(entries):
        kind, ns, _ = folder.name.split("-")
        when = datetime.fromtimestamp(int(ns) / 1e9)
        state = inspect(folder)
        size = (folder / "project").stat().st_size if state in ("verified", "corrupt") else None
        rows.append((when, kind.title(), size, state))
    return rows


class Store:
    """One explicitly chosen pair per session. Selecting it creates nothing."""

    def __init__(self, source, folder):
        if not plain(source) or not folder.is_dir() or folder.is_symlink():
            raise ValueError("Invalid selection")
        self.source, self.folder = source.resolve(), folder.resolve()
        self.last = None

    def audit(self):
        return history(self.source, self.folder)

    def save(self, keep, milestone):
        if not plain(self.source) or not self.folder.is_dir():
            raise ValueError("Unavailable project")
        manager = Manager(self.source, self.folder, keep)
        manager.last = self.last
        if not milestone:
            manager.resume()
        saved = manager.save(milestone)
        self.last = manager.last
        return self.audit() if saved else None
