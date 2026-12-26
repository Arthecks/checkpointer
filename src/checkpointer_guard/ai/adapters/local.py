"""Bounded Codex metadata lookup."""

import os
import re
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .codex import rollout_event
from .common import MAX_BYTES, InputError, decode, mapping, open_regular, session_id
from ..workspaces import creator

# Match the serialized envelope before decoding anything. Ignore all other lines.
_PREFIX = re.compile(
    rb'^\{"timestamp"\s*:\s*"[0-9T:.Z+\-]{10,40}"\s*,\s*'
    rb'(?:"[a-z_]{1,32}"\s*:\s*[0-9]{1,20}\s*,\s*)?"type"\s*:\s*"event_msg"'
    rb'\s*,\s*"payload"\s*:\s*\{\s*"type"\s*:\s*"token_count"\s*[,}]'
)


def _plain(path, directory=False):
    info = path.lstat()
    linked = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if linked or not expected(info.st_mode):
        raise InputError("unsafe_path")
    return info


_CHILD_KEYS = ("parentThreadId", "parent_thread_id", "agent_id", "attachedToThreadId")
_PRIMARY_CHECKS = 32


def _child(path, info):
    """True only for a rollout whose session header marks it as a subagent or attached child.
    Other files stay candidates so the normal checks report their exact problem."""
    try:
        with open_regular(path, expected=info) as stream:
            header = decode(stream.readline(MAX_BYTES + 1))
    except (InputError, OSError, ValueError):
        return False
    if header.get("type") != "session_meta":
        return False
    meta = mapping(header.get("payload"))
    source = meta.get("source")
    return any(meta.get(k) is not None for k in _CHILD_KEYS) or (isinstance(source, dict) and "subagent" in source)


def _local_date(now):
    return now.astimezone().date()


def _latest(home, now, thread=None):
    """Newest rollout. Without a host thread, skip subagent and attached child rollouts:
    Codex writes them beside the primary session, often later than its last quota event."""
    _plain(home, directory=True)
    root = home / "sessions"
    _plain(root, directory=True)
    latest = None
    tied = False
    seen = 0
    found = []
    # Codex names the folders by local date, which can be a day ahead of or behind UTC.
    dates = [day - timedelta(days=back) for day in (_local_date(now), now.date()) for back in (0, 1)]
    # Long-running UUIDv7 threads may live outside the two recent partitions.
    if thread and thread[14] == "7":
        milliseconds = int(thread[:13].replace("-", ""), 16)
        if 10**12 <= milliseconds < 10**13:
            created = datetime.fromtimestamp(milliseconds/1000, timezone.utc).date()
            if created < now.date():
                dates.extend(created+timedelta(days=offset) for offset in (0, -1, 1))
    for date in dict.fromkeys(dates):
        folder = root
        try:
            for part in date.strftime("%Y/%m/%d").split("/"):
                folder = folder / part
                _plain(folder, directory=True)
        except FileNotFoundError:
            continue
        with os.scandir(folder) as entries:
            for entry in entries:
                seen += 1
                if seen > 512:
                    raise InputError("scan_limit")
                if entry.name.startswith("rollout-") and entry.name.endswith(".jsonl"):
                    if thread is not None and not entry.name.endswith("-" + thread + ".jsonl"):
                        continue
                    path = Path(entry.path)
                    info = _plain(path)
                    if thread is None:
                        found.append((info.st_mtime_ns, path, info))
                        continue
                    if latest is not None:
                        raise InputError("ambiguous_rollout")
                    if latest is None or info.st_mtime_ns > latest[1].st_mtime_ns:
                        latest = (path, info)
                        tied = False
                    elif info.st_mtime_ns == latest[1].st_mtime_ns:
                        tied = True
    if thread is None:
        found.sort(key=lambda item: item[0], reverse=True)
        primary = []
        for mtime, path, info in found[:_PRIMARY_CHECKS]:
            if primary and mtime < primary[0][0]:
                break
            if not _child(path, info):
                primary.append((mtime, path, info))
        if not primary:
            raise InputError("no_recent_rollout")
        if len(primary) > 1:
            raise InputError("ambiguous_rollout")
        return primary[0][1], primary[0][2]
    if latest is None:
        raise InputError("no_recent_rollout")
    if tied:
        raise InputError("ambiguous_rollout")
    return latest


def _token_line(stream, size):
    # Fast path for the common case. Read the remaining budget only on a miss.
    start = max(0, size - 16384)
    stream.seek(start)
    tail = stream.read(size - start)
    if not tail.endswith(b"\n"):
        raise InputError("incomplete_rollout")
    floor = max(0, size - MAX_BYTES)
    while True:
        complete = tail.partition(b"\n")[2] if start else tail
        for line in reversed(complete.split(b"\n")):
            if _PREFIX.match(line[:256]):
                return line
            head = line[:256]
            if b'"account_' in head or b'"account/' in head or b'"workspace_changed"' in head:
                event = decode(line)
                if (event.get("method") == "account/updated"
                        or event.get("type") == "event_msg" and mapping(event.get("payload")).get("type") in (
                            "account_updated", "account/updated", "workspace_changed")):
                    raise InputError("account_changed")
        if start == floor:
            raise InputError("no_recent_usage_event")
        stream.seek(floor)
        tail = stream.read(start - floor) + tail
        start = floor


def _read(home, now, *, simulation, thread=None, cache=None):
    if thread is not None:
        session_id(thread)
    path, info = _latest(home, now, thread)
    stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink,
             hash((thread, simulation, path.name)))
    if cache is not None and cache.get("stamp") == stamp:
        return cache["capture"]
    # Even without a host binding reject internal conflicts in named rollouts.
    expected = thread
    if expected is None and len(path.stem) > 36 and path.stem[-37] == "-":
        try:
            expected = session_id(path.stem[-36:])
        except InputError:
            pass
    workspace = None
    with open_regular(path, expected=info) as stream:
        if expected is not None:
            header = decode(stream.readline(MAX_BYTES + 1))
            meta = mapping(header.get("payload"))
            if (header.get("type") != "session_meta" or meta.get("id") != expected
                    or any(meta.get(k, expected) != expected for k in
                           ("session_id", "sessionId", "thread_id", "threadId"))
                    or any(meta.get(k) is not None for k in
                           ("parentThreadId", "parent_thread_id", "agent_id", "attachedToThreadId"))
                    or (isinstance(meta.get("source"), dict) and "subagent" in meta["source"])):
                raise InputError("session_mismatch")
            if meta.get("account_scoped") is True:
                workspace = creator(meta)
        size = stream.seek(0, os.SEEK_END)
        line = _token_line(stream, size)
        after = os.fstat(stream.fileno())
        if after.st_size != size or after.st_mtime_ns != info.st_mtime_ns:
            raise InputError("changing_rollout")
    result = rollout_event(line, simulation=simulation, thread=expected)
    result.workspace_key = workspace
    if workspace:
        if result.quota_plan == "unknown" or any(
                item.signal.bucket != "codex" for item in result.observations
                if item.signal.metric == "quota"):
            result.issue("unverified_quota_source")
        elif cache is not None:
            key, tier, observed = cache.get("binding", (None, None, None))
            if key == workspace and tier != result.quota_plan:
                result.issue("workspace_plan_changed")
            elif observed and (result.observed_at < observed or
                               key != workspace and result.observed_at == observed):
                result.issue("older_workspace_sample")
            else:
                cache["binding"] = workspace, result.quota_plan, result.observed_at
        if result.issues:
            result.observations = [item for item in result.observations if item.signal.metric != "quota"]
    result.session_match = thread is not None
    if cache is not None:
        cache.update(stamp=stamp, capture=result)
    return result


def read_codex(now, *, cache=None):
    """Use only the standard client location. A supplied import cannot become local."""
    configured = os.environ.get("CODEX_HOME")
    home = Path(configured) if configured else Path.home() / ".codex"
    if not home.is_absolute():
        raise InputError("unsafe_path")
    return _read(home, now, simulation=False, thread=os.environ.get("CODEX_THREAD_ID"),
                 cache=cache)
