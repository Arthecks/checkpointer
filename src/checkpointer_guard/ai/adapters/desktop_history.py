"""Experimental Claude Desktop v2 plan history. Never an account quota source."""
from datetime import datetime, timezone
import os
from pathlib import Path
import sys

from .common import InputError, MAX_BYTES, decode, mapping, open_regular
from .local import _plain


def location():
    if os.environ.get("CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return None
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA", ""))
        if not root.is_absolute():
            return None
        root = root/"Claude-Data"/"claude_pzs8sxrjxfjjc"
    elif sys.platform == "darwin":
        root = Path.home()/"Library"/"Application Support"/"Claude"
    else:
        return None
    return root/"plan-usage-history.json"


def parse(raw):
    doc = decode(raw)
    samples = doc.get("samples")
    if (doc.get("version") != 2 or not isinstance(samples, list)
            or not 0 < len(samples) <= 4096):
        raise InputError("unknown_history")
    # Never retain organization identifiers, infer resets or combine tenants.
    previous = 0
    org = mapping(samples[-1]).get("org")
    if not isinstance(org, str) or not org.strip():
        raise InputError("unknown_organization")
    for sample in samples:
        t = mapping(sample).get("t")
        if sample.get("org") != org or type(t) is not int or not previous < t < 10**13:
            raise InputError("ambiguous_history")
        previous = t
    observed = datetime.fromtimestamp(previous/1000, timezone.utc)
    if observed > datetime.now(timezone.utc) or previous < 10**12:
        raise InputError("invalid_history_time")
    usage = mapping(samples[-1].get("u"))
    result = {"observed_at": observed.isoformat(), "verified": False}
    for key, window in (("fh", "five_hour"), ("sd", "seven_day")):
        if key in usage:
            if type(usage[key]) is not int or not 0 <= usage[key] <= 100:
                raise InputError("invalid_history_value")
            result[window] = usage[key]
    if len(result) == 2:
        raise InputError("missing_history")
    return result


def read(cache):
    path = location()
    if path is None:
        return None
    try:
        _plain(path.parent, True)
        meta = _plain(path)
        stamp = (meta.st_dev, meta.st_ino, meta.st_mtime_ns, meta.st_size, meta.st_nlink)
        if cache.get("stamp") == stamp:
            return cache["history"]
        cache.update(stamp=stamp, history=None)
        with open_regular(path, expected=meta) as stream:
            raw = stream.read(MAX_BYTES+1)
            current = os.fstat(stream.fileno())
        if current.st_size != len(raw) or current.st_mtime_ns != meta.st_mtime_ns:
            return None
        cache["history"] = parse(raw)
        return cache["history"]
    except (OSError, ValueError, OverflowError):
        return None
