"""Claude Code StopFailure hook: record only when a claude.ai usage limit stopped a reply.

Hooks also run in the Claude desktop app, which never runs status line commands. The
documented StopFailure input has no percentage or reset time, so this keeps a single
timestamp. Message text, session ids and paths are never stored. Readers treat the
event as current only until a later reply or for at most one 5-hour window.
"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from .common import InputError, decode, open_regular, session_id
from .local import _plain

MAX_INPUT = 64 * 1024
MAX_AGE = timedelta(hours=5)


def record(raw, feed, now=None):
    """Store the time of a rate_limit StopFailure. Returns the stored record or None."""
    if len(raw) > MAX_INPUT:
        raise InputError("oversized")
    event = decode(raw)
    if event.get("hook_event_name") != "StopFailure" or event.get("error") != "rate_limit":
        return None
    session_id(event.get("session_id"))
    now = now or datetime.now(timezone.utc)
    data = {"schema": 1, "limit_reached_at": int(now.timestamp())}
    feed.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _plain(feed.parent, True)
    with NamedTemporaryFile(dir=feed.parent, delete=False, suffix=".tmp") as out:
        tmp = Path(out.name)
        out.write(json.dumps(data, separators=(",", ":")).encode("ascii"))
    try:
        os.replace(tmp, feed)
    finally:
        tmp.unlink(missing_ok=True)
    return data


def limit_reached_at(feed, now=None):
    """Time of the last recorded limit stop if it is at most 5 hours old, else None."""
    now = now or datetime.now(timezone.utc)
    try:
        meta = _plain(feed)
        if meta.st_size > 256:
            return None
        with open_regular(feed, expected=meta) as stream:
            data = decode(stream.read(257))
    except (OSError, ValueError):
        return None
    stamp = data.get("limit_reached_at")
    if set(data) != {"schema", "limit_reached_at"} or data["schema"] != 1 or type(stamp) is not int:
        return None
    try:
        when = datetime.fromtimestamp(stamp, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if not timedelta(0) <= now - when <= MAX_AGE:
        return None
    return when


def main():
    from ...desktop.data import config_path
    try:
        record(sys.stdin.buffer.read(MAX_INPUT + 1), config_path().with_name("claude-events.json"))
    except (ValueError, OSError, OverflowError, TypeError):
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
