"""Bounded latest-reply counters and an optional numeric status-line bridge."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from . import desktop_history
from .claude import _USAGE, parse
from .common import (Capture, InputError, MAX_BYTES, decode, mapping, open_regular,
                     session_id, timestamp)
from .local import _plain
from ...render.lease import lease

WINDOWS = ("five_hour", "seven_day")


def _latest(home, requested=None):
    expected = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if requested is not None:
        if expected is not None and requested != expected:
            raise InputError("session_mismatch")
        expected = session_id(requested)
    if expected is not None:
        session_id(expected)
    root = home / "projects"
    _plain(home, True)
    _plain(root, True)
    latest = None
    tied = False
    budget = 1024
    with os.scandir(root) as projects:
        for project in projects:
            budget -= 1
            if budget < 0:
                raise InputError("scan_limit")
            if not project.is_dir(follow_symlinks=False):
                continue
            _plain(Path(project.path), True)
            with os.scandir(project.path) as files:
                for entry in files:
                    budget -= 1
                    if budget < 0:
                        raise InputError("scan_limit")
                    if not entry.name.endswith(".jsonl") or (expected and entry.name != expected+".jsonl"):
                        continue
                    path = Path(entry.path)
                    try:
                        session_id(path.stem)
                    except InputError:
                        continue
                    if expected and latest:
                        raise InputError("duplicate_session")
                    # Windows supplies timestamps via directory enumeration.
                    # Revalidate the selected file and handle before reading.
                    info = entry.stat(follow_symlinks=False)
                    if latest is None or info.st_mtime_ns > latest[1].st_mtime_ns:
                        latest = path, info
                        tied = False
                    elif info.st_mtime_ns == latest[1].st_mtime_ns:
                        tied = True
    if latest is None or tied:
        raise InputError("no_unique_transcript")
    path, sample = latest
    checked = _plain(path)
    if checked.st_mtime_ns != sample.st_mtime_ns or checked.st_size != sample.st_size:
        raise InputError("changing_reply")
    return path, checked


def _reply(path, info):
    with open_regular(path, expected=info) as stream:
        start = max(0, info.st_size-131072)
        stream.seek(start)
        tail = stream.read(131072)
        after = os.fstat(stream.fileno())
        if (after.st_size != info.st_size or after.st_mtime_ns != info.st_mtime_ns
                or not tail.endswith(b"\n")):
            raise InputError("changing_reply")
    if start:
        tail = tail.partition(b"\n")[2]
    for line in reversed(tail.split(b"\n")):
        if b'"assistant"' not in line or b'"type"' not in line:
            continue
        event = decode(line)
        if event.get("type") != "assistant":
            continue
        message = mapping(event.get("message"))
        if (event.get("sessionId") != path.stem or event.get("isSidechain") is not False
                or message.get("role") != "assistant" or event.get("isApiErrorMessage")
                or event.get("agentId") or event.get("parentSessionId")
                or event.get("session_id", path.stem) != path.stem):
            raise InputError("ambiguous_reply")
        result = Capture("claude", "local", timestamp(event.get("timestamp")))
        entry = event.get("entrypoint")
        if isinstance(entry, str):
            result.surface = {"claude-desktop": "desktop", "claude-vscode": "vscode",
                              "cli": "terminal"}.get(entry)
        result.tokens("reply", "reply", mapping(message.get("usage")), _USAGE)
        if result.issues:
            raise InputError("invalid_reply_usage")
        return result
    raise InputError("no_recent_reply")


def _home():
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home()/".claude")
    if not root.is_absolute():
        raise InputError("unsafe_path")
    return root


def _binding(path, observed):
    # A per-reply association, never a reusable session or account identifier.
    material = os.fsencode(path) + b"|" + observed.isoformat().encode("ascii")
    return hashlib.sha256(material).hexdigest()


def _records(feed, meta):
    _plain(feed.parent, True)
    with open_regular(feed, expected=meta) as stream:
        data = decode(stream.read(4097))
    if meta.st_size > 4096:
        raise InputError("oversized_feed")
    if data.get("schema") == 1 and set(data) == {"schema", "observed", "limits"}:
        return {}  # A timestamp alone cannot identify a session.
    if set(data) != {"schema", "replies"} or data["schema"] != 2:
        raise InputError("foreign_feed")
    if not isinstance(data["replies"], dict):
        raise InputError("invalid_feed")
    records = data["replies"]
    if len(records) > 8:
        raise InputError("oversized_feed")
    for key, record in records.items():
        if (not re.fullmatch("[a-f0-9]{64}", key) or not isinstance(record, dict)
                or set(record) - set(WINDOWS)):
            raise InputError("invalid_feed")
        for item in record.values():
            if (set(mapping(item)) != {"used_percentage", "resets_at"}
                    or type(item["resets_at"]) is not int
                    or not isinstance(item["used_percentage"], str)
                    or not re.fullmatch(r"[0-9.Ee+-]{1,72}", item["used_percentage"])):
                raise InputError("invalid_feed")
    return records


def read_claude(feed, cache):
    history = desktop_history.read(cache.setdefault("desktop", {}))
    try:
        reply = _read_reply(feed, cache)
    except (OSError, ValueError):
        if not history:
            raise
        reply = Capture("claude", "local", issues=["reply_unavailable"])
    return replace(reply, desktop_history=history) if history else reply


def _read_reply(feed, cache):
    path, info = _latest(_home())
    try:
        meta = _plain(feed)
    except FileNotFoundError:
        meta = None
    stamp = tuple((s.st_dev, s.st_ino, s.st_mtime_ns, s.st_size, s.st_nlink)
                  for s in (info, meta) if s)
    stamp += (hash(path), "CLAUDE_CODE_SESSION_ID" in os.environ)
    if cache.get("stamp") == stamp:
        return cache["capture"]
    result = _reply(path, info)
    result.session_match = os.environ.get("CLAUDE_CODE_SESSION_ID") == path.stem
    if meta:
        try:
            limits = _records(feed, meta).get(_binding(path, result.observed_at), {})
        except (InputError, OSError):
            limits = {}
            result.issue("invalid_feed")
        for window, row in limits.items():
            try:
                value = Decimal(row["used_percentage"])
            except InvalidOperation:
                value = None
            result.add("statusline", "quota", "account", window, "default",
                       value, row["resets_at"])
    cache.update(stamp=stamp, capture=result)
    return result


def publish(raw, feed):
    """Project status-line stdin to time and two numeric windows. No raw spool."""
    event = decode(raw)
    path, info = _latest(_home(), session_id(event.get("session_id")))
    if not isinstance(event.get("transcript_path"), str) or Path(event["transcript_path"]) != path:
        raise InputError("session_mismatch")
    reply = _reply(path, info)
    now = datetime.now(timezone.utc)
    if not timedelta(0) <= now-reply.observed_at < timedelta(minutes=5):
        return {}
    result = parse(raw, expected_session=path.stem, observed_at=reply.observed_at)
    limits = {}
    for item in result.observations:
        if (item.signal.window in WINDOWS and item.value is not None and item.resets_at
                and now < item.resets_at
                and item.resets_at-reply.observed_at <= timedelta(
                    hours=5 if item.signal.window == "five_hour" else 168, minutes=1)):
            limits[item.signal.window] = dict(used_percentage=str(item.value),
                                              resets_at=int(item.resets_at.timestamp()))
    feed.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    _plain(feed.parent, True)
    key = _binding(path, reply.observed_at)
    with lease(feed.with_suffix(".lock")):
        try:
            records = _records(feed, _plain(feed))
        except FileNotFoundError:
            records = {}
        if records.get(key) == limits:
            return limits
        records.pop(key, None)
        records[key] = limits
        if len(records) > 8:
            del records[next(iter(records))]
        data = json.dumps(dict(schema=2, replies=records), separators=(",", ":")).encode("ascii")
        if len(data) > 4096:
            raise InputError("oversized_feed")
        with NamedTemporaryFile(dir=feed.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                out.write(data)
                out.close()
                tmp.replace(feed)
            finally:
                tmp.unlink(missing_ok=True)
    return limits


def main():
    from ...desktop.data import config_path
    try:
        publish(sys.stdin.buffer.read(MAX_BYTES+1), config_path().with_name("claude-limits.json"))
    except (ValueError, OSError, OverflowError, TypeError):
        pass


if __name__ == "__main__":
    main()
