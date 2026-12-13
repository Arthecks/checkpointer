"""One attempt per owned, synthetic turn. No endpoint, signal or retry loop."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic

from ..adapters.common import Capture
from ..models import Thresholds
from ..simulation import assess_capture
from . import claude, codex


@dataclass(frozen=True, repr=False)
class Target:
    """A new process or controller gets a new instance. Never persist this binding."""

    provider: str
    surface: str
    account: str
    session: str
    turn: str
    pid: int
    instance: object = field(default_factory=object)

    def matches(self, other):
        return (isinstance(other, Target) and other.valid() and self == other
                and self.instance is other.instance)

    def valid(self):
        labels = (self.account, self.session, self.turn)
        return (self.provider in ("claude", "codex") and type(self.pid) is int
                and self.pid > 0 and type(self.instance) is object
                and all(isinstance(v, str) and v.strip() for v in labels))


@dataclass(frozen=True, repr=False)
class Reading:
    """Active owner and quota attribution are independent mock observations."""

    active: Target | None
    measured_for: Target | None
    quota: Capture | None
    exclusive: bool
    boundary: dict | None = None


def _utc_now():
    return datetime.now(timezone.utc)


class Rehearsal:
    """Event-driven simulator. Each instance owns one synthetic process generation."""

    def __init__(self, owner: Target, windows: tuple[str, ...], *, thresholds=Thresholds(),
                 now=_utc_now, clock=monotonic):
        self._owner = owner
        self._windows = tuple(windows)
        self._thresholds = thresholds
        self._adapter = claude if owner.provider == "claude" else codex
        self._now, self._clock = now, clock
        self._lock = Lock()
        self._state = "idle"
        self._ack = self._terminal = False
        self._checkpoint = "not_requested"

    def _check(self, reading, now):
        if (not self._owner.valid() or not isinstance(reading, Reading)
                or reading.exclusive is not True or not self._owner.matches(reading.active)
                or not self._owner.matches(reading.measured_for)
                or not isinstance(reading.quota, Capture)):
            return "unverified_binding"
        state, reason = assess_capture(self._owner.provider, reading.quota, self._windows,
                                       now=now, max_age=timedelta(minutes=5),
                                       thresholds=self._thresholds)
        if state != "stop":
            return "stale" if state == "stale" else reason or "below_ceiling"
        if not self._adapter.supports(self._owner, reading.boundary):
            return "unsupported"
        return None

    def _expire(self):
        if self._state in ("preparing", "pending"):
            elapsed = self._clock() - self._start
            if not 0 <= elapsed < 3:
                self._state = "unconfirmed" if self._state == "pending" else "expired"

    def request(self, read, *, checkpoint=None):
        """Reserve once, check twice, return at most one inert provider specimen.

        The caller supplies immediate mock readings and an optional local checkpoint
        returning True on success. Never run a provider command from this method.
        """
        with self._lock:
            if self._state != "idle":
                return None
            self._state = "preparing"
            self._start = self._clock()
        try:
            first = read()
            initial_time = self._now()
            reason = self._check(first, initial_time)
            if not reason and checkpoint is not None:
                with self._lock:
                    self._expire()
                    if self._state != "preparing":
                        return None
                    self._checkpoint = "pending"
                try:
                    saved = checkpoint() is True
                except (OSError, ValueError):
                    saved = False
                with self._lock:
                    self._checkpoint = "saved" if saved else "failed"
                if not saved:
                    reason = "checkpoint_failed"
            if not reason:
                current = read()
                now = self._now()
                reason = "clock_reversed" if now < initial_time else self._check(current, now)
        except (OSError, EOFError, ValueError, TypeError, OverflowError):
            reason = "preparation_failed"

        with self._lock:
            self._expire()
            if self._state != "preparing":
                return None
            if reason:
                self._state = reason
                return None
            specimen = self._adapter.request(self._owner)
            self._state = "boundary_only" if self._owner.surface == "post-tool-batch" else "pending"
            return specimen

    def receive(self, sender, event):
        """Consume one simulated notification. No waits or retry on ambiguous input."""
        with self._lock:
            self._expire()
            if not self._owner.matches(sender) or self._state not in ("preparing", "pending"):
                return
            if not isinstance(event, dict):
                self._state = "unconfirmed"
                return
            outcome = self._adapter.outcome(self._owner, event)
            if outcome is None:
                return
            if self._state == "preparing":
                self._state = "changed_before_request"
            elif outcome == "acknowledged":
                self._ack = True
            elif outcome == "interrupted":
                self._terminal = True
            else:
                self._state = outcome
            if self._state == "pending" and self._terminal and (self._ack or self._adapter is claude):
                self._state = "interrupted"

    def summary(self):
        with self._lock:
            self._expire()
            return {"mode": "dry-run", "origin": "simulation", "enforced": False,
                    "outcome": self._state, "checkpoint": self._checkpoint,
                    "acknowledged": self._ack, "terminal_abort": self._terminal}
