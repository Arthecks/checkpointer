"""Read the versioned, append-only event stream without touching the renderer."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .lease import lease


def valid_hash(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{64}", value))


def _fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Ambiguous render event")
    return fields


_decoder = json.JSONDecoder(object_pairs_hook=_fields)


def _event(line):
    try:
        value = _decoder.decode(line.decode("utf8"))
    except (RecursionError, ValueError):
        raise ValueError("Invalid render event") from None
    if not isinstance(value, dict):
        raise ValueError("Invalid render event")
    return value


def owner(path):
    try:
        with lease(Path(str(path) + ".lock"), create=False):
            return "unexpected_exit"
    except BlockingIOError:
        return "running"
    except OSError:
        return "unknown"


def read(path):
    activity = owner(path)
    status = None
    records = {}
    seconds = 0.0
    with path.open("rb") as stream:
        line = stream.readline(4097)
        if len(line) > 4096 or not line.endswith(b"\n"):
            raise ValueError("Incomplete render header")
        header = _event(line)
        if type(header.get("version")) is not int or header["version"] != 1:
            raise ValueError("Unsupported render log")
        a, b, step = (header.get(k) for k in ("start", "end", "step"))
        if not (all(type(n) is int for n in (a, b, step))
                and 0 <= a <= b <= 1048574 and step > 0):
            raise ValueError("Invalid render range")
        frames = range(a, b + 1, step)
        for _ in range(len(frames) + 2):
            line = stream.readline(4097)
            if len(line) > 4096 or (line and status):
                raise ValueError("Malformed render log")
            if not line.endswith(b"\n"):
                break
            event = _event(line)
            if event.get("status") in ("complete", "cancelled"):
                if len(event) != 1:
                    raise ValueError("Mixed terminal and frame event")
                status = event["status"]
                continue
            n, duration = event.get("frame"), event.get("seconds")
            if ("status" in event or type(n) is not int or n not in frames or n in records
                    or type(duration) not in (int, float) or not 0 <= duration <= 31536000):
                raise ValueError("Invalid frame event")
            seconds += duration
            records[n] = event.get("sha256")
    status = status or activity
    left = len(frames) - len(records)
    if status == "complete" and left:
        status = "incomplete"
    average = seconds / len(records) if records else None
    eta = average * left if average is not None and status == "running" else None
    finish = None
    if eta is not None and eta < 1e10:
        finish = (datetime.now(timezone.utc) + timedelta(seconds=eta)).isoformat()
    summary = dict(status=status, format=header.get("format", "PNG"),
                   completed=len(records), remaining=left,
                   average_seconds=average, eta_seconds=eta, estimated_finish_utc=finish)
    return summary, frames, header.get("fingerprint"), records
