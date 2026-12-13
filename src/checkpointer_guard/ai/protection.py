"""Optional one-turn gate for an exclusive, embedding client.

Only the host can attest account ownership and serialize final delivery with
turn/account changes. No file, environment variable or desktop reader can arm it.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic

from .hooks.preview import ADAPTERS, inspect_event, supported
from .interrupt import claude, codex
from .interrupt.rehearsal import Target
from .models import Observation, Rule, Signal, Thresholds, valid_number
from .policy import evaluate


@dataclass(frozen=True, repr=False)
class OwnedLimits:
    """From a trusted host connection only. Never deserialize an adapter capture."""
    owner: Target
    observed: datetime
    five_hour: Observation
    seven_day: Observation


class TurnGuard:
    """One guard per owned turn, no process lookup, retries or restart."""

    def __init__(self, owner, version, *, enabled=False, thresholds=Thresholds(), clock=monotonic,
                 ceiling=100):
        if not valid_number(ceiling) or not 0 < ceiling <= 100:
            raise ValueError("Invalid quota ceiling")
        self.ceiling = ceiling
        self.owner = owner
        self.version = version
        self.enabled = enabled is True
        self.thresholds = thresholds
        self.clock = clock
        self.lock = Lock()
        self.spent = False

    def _eligible(self):
        target = self.owner
        return (self.enabled and isinstance(target, Target) and target.valid()
                and supported(target.provider, self.version)
                and target.surface == {"codex": "app-server-v2",
                                       "claude": "python-sdk-stream"}[target.provider])

    def permits(self, reading):
        """Check both windows again at dispatch, including the absolute reset."""
        try:
            return self._eligible() and self._stop(reading)
        except (ValueError, TypeError, AttributeError, OverflowError):
            return False

    def _stop(self, reading):
        if not isinstance(reading, OwnedLimits) or not self.owner.matches(reading.owner):
            return False
        rules = []
        observations = (reading.five_hour, reading.seven_day)
        for obs, name, hours in zip(observations, ("five_hour", "seven_day"), (5, 168)):
            signal = Signal(self.owner.provider, "account", "owned-connection", "quota", "%", name)
            if (not isinstance(obs, Observation) or obs.signal != signal or not obs.resets_at
                    or obs.observed_at != reading.observed
                    or obs.resets_at-reading.observed > timedelta(hours=hours, minutes=1)):
                return False
            rules.append(Rule(signal, self.ceiling, timedelta(minutes=5), self.thresholds))
        decision = evaluate(rules, observations, now=datetime.now(timezone.utc))
        return decision.state == "stop" and all(
            item.state in ("ok", "warn", "stop") for item in decision.findings)

    def attempt(self, host, *, prompt=None):
        """Host owns a single serialized stream and a verified checkpoint routine.

        host.commit must atomically compare the active target (including its
        instance), account and latest reading again before dispatch. A True
        result means submitted only. Terminal confirmation is separate.
        """
        target = self.owner
        if not self._eligible():
            return False
        if not self.lock.acquire(blocking=False):
            return False
        try:
            if self.spent:
                return False
            started = self.clock()
            if prompt is not None:
                event = inspect_event(target.provider, self.version, prompt)
                adapter = ADAPTERS[target.provider]
                turn = target.turn if target.provider == "codex" else None
                if (event["session_id"] != target.session or event["cwd"] != host.cwd
                        or not adapter.matches_turn(event, turn)):
                    return False
                command = adapter.refusal()
            else:
                command = (codex if target.provider == "codex" else claude).request(target)
            reading = host.read_owned()
            if not self._stop(reading):
                return False
            self.spent = True
            if host.checkpoint(target) is not True:
                return False
            current = host.read_owned()
            if current != reading or not self._stop(current) or not 0 <= self.clock()-started < 3:
                return False
            return host.commit(target, current, command) is True
        except (ValueError, TypeError, AttributeError, OSError, OverflowError, EOFError):
            return False
        finally:
            self.lock.release()
