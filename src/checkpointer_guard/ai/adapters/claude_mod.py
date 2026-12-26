"""Read the Claude Code usage mod's feed: two account windows and when they were measured.

The mod (``checkpointer_guard/claude_mod``) runs inside Claude Code, also in the desktop
app, and copies the engine's own ``session.measure`` rate-limit windows. This reader
accepts only that small shape and returns a capture dated at the measurement, so the
normal 5-minute freshness check decides whether it is current. Nothing is inferred.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json

from .claude import parse
from .common import InputError, decode, open_regular
from .local import _plain

MAX_FEED = 1024
WINDOWS = ("five_hour", "seven_day")


def read(feed, now=None):
    """Capture with quota observations, or None when the feed is absent or invalid."""
    now = now or datetime.now(timezone.utc)
    try:
        meta = _plain(feed)
        if meta.st_size > MAX_FEED:
            return None
        with open_regular(feed, expected=meta) as stream:
            data = decode(stream.read(MAX_FEED + 1))
    except (OSError, ValueError):
        return None
    observed, windows = data.get("observed_at"), data.get("windows")
    if (set(data) != {"schema", "source", "observed_at", "windows"} or data["schema"] != 1
            or data["source"] != "claude-code-mod" or type(observed) is not int
            or not isinstance(windows, dict) or not windows or set(windows) - set(WINDOWS)):
        return None
    try:
        when = datetime.fromtimestamp(observed, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if when > now + timedelta(minutes=1):
        return None
    limits = {}
    for name, item in windows.items():
        if not isinstance(item, dict) or set(item) != {"used_percentage", "resets_at"}:
            return None
        used, reset = item["used_percentage"], item["resets_at"]
        if not isinstance(used, (int, Decimal)) or isinstance(used, bool) or not 0 <= used <= 1000:
            return None
        if reset is not None and type(reset) is not int:
            return None
        used = min(used, 100)  # Usage beyond the limit is an exhausted window, not invalid data.
        limits[name] = {"used_percentage": used if type(used) is int else float(used), "resets_at": reset}
    try:
        capture = parse(json.dumps({"rate_limits": limits}).encode(), observed_at=when)
    except InputError:
        return None
    capture.origin = "local"
    capture.surface = "mod"
    return capture
