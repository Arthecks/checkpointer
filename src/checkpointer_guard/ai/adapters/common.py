"""Bounded JSON input and a numeric-only adapter result."""

import json
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Literal

from ..models import Observation, Signal, valid_number

MAX_BYTES = 512 * 1024
MAX_EVENTS = 2048
Origin = Literal["imported", "simulation", "local"]


class InputError(ValueError):
    """Only fixed, non-sensitive reason codes may cross the adapter boundary."""


def session_id(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", value):
        raise InputError("invalid_host_session")
    return value


@contextmanager
def open_regular(path, *, expected=None, reason="unsafe_path"):
    """Check both the selected file and the descriptor before reading any bytes."""
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (expected is not None and not os.path.samestat(expected, info))):
        raise InputError(reason)

    def opener(name, flags):
        flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        return os.open(name, flags)

    with open(path, "rb", opener=opener) as stream:
        actual = os.fstat(stream.fileno())
        if not os.path.samestat(info, actual) or actual.st_nlink != 1:
            raise InputError(reason)
        yield stream


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InputError("duplicate_field")
        result[key] = value
    return result


def _reject(_):
    raise InputError("invalid_number")


def _integer(text):
    if len(text) > 65:
        raise InputError("invalid_number")
    return int(text)


def decode(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise InputError("oversized")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_float=Decimal, parse_int=_integer, parse_constant=_reject)
    except InputError:
        raise
    except (ValueError, RecursionError, InvalidOperation):
        raise InputError("invalid_json") from None
    if not isinstance(data, dict):
        raise InputError("invalid_shape")
    return data


def timestamp(value: str) -> datetime:
    """Require an explicit offset. Never assign import time to old data."""
    try:
        if isinstance(value, str) and len(value) <= 40:
            iso = value[:-1] + "+00:00" if value.endswith("Z") else value
            dt = datetime.fromisoformat(iso)
            if dt.utcoffset() is not None:
                return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        pass
    raise InputError("invalid_time")


def mapping(value) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise InputError("invalid_shape")
    return value


@dataclass
class Capture:
    provider: str
    origin: Origin
    observed_at: datetime | None = None
    observations: list[Observation] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    gateway_limit_usd: Decimal | None = None
    session_match: bool = False
    workspace_match: bool = False
    surface: str | None = None
    desktop_history: dict | None = None
    # Fields, not loose attributes: the desktop compares captures to detect changes.
    limit_reached: str | None = None
    limit_at: datetime | None = None
    measured_by_mod: bool = False

    def issue(self, reason):
        if reason not in self.issues:
            self.issues.append(reason)

    def add(self, source, metric, scope, window, bucket, value, reset=None):
        unit = {"quota": "%", "tokens": "tokens", "estimated_cost": "USD"}[metric]
        signal = Signal(self.provider, scope, f"{self.origin}/{source}", metric,
                        unit, window, bucket)
        valid = valid_number(value) and value >= 0
        if valid and metric == "quota":
            valid = value <= 100
        if valid and metric == "tokens":
            valid = value == int(value)
        if not valid:
            self.issue(f"missing_{metric}" if value is None else f"invalid_{metric}")
            value = None
        expires = None
        if reset is not None:
            if type(reset) is int and 0 < reset <= 253402300799:
                expires = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=reset)
            else:
                self.issue("invalid_reset")
                value = None
        elif metric == "quota":
            self.issue("missing_reset")
        self.observations.append(Observation(signal, value, self.observed_at, expires))

    def tokens(self, source, scope, counts, keys):
        data = mapping(counts)
        for bucket, key in keys.items():
            if key in data or bucket in ("input", "output"):
                self.add(source, "tokens", scope, scope, bucket, data.get(key))
