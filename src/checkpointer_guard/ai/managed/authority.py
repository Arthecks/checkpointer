"""One account generation, one authenticated host connection and one turn."""
import asyncio
from datetime import datetime, timedelta, timezone
from secrets import token_hex

from ..adapters.common import InputError
from ..models import Observation, Signal, valid_number
from ..protection import OwnedLimits
from ..workspaces import claude_scope, claude_windows, codex_scope, codex_windows
from ..interrupt.rehearsal import Target


class WorkspaceAuthority:
    """Called only by the trusted host, serialized on the manager's event loop.

    No API for importing logs or attaching to a running client. The host must
    verify the process and operation independently before publishing evidence.
    """

    def __init__(self, scope):
        self._scope = scope
        self._generation = token_hex(16)
        self._reading = None
        self._after = None
        self._target = None
        self.changed = asyncio.Event()
        self.ready = asyncio.Event()

    @classmethod
    def codex(cls, account, sessions):
        return cls(codex_scope(account, sessions))

    @classmethod
    def claude(cls, status):
        return cls(claude_scope(status))

    @property
    def account(self):
        return self._generation

    @property
    def target(self):
        return self._target

    def revoke(self):
        """Permanent even after switching back to the same workspace."""
        self._generation = self._reading = self._target = self._scope = None
        self.changed.set()
        self.ready.set()

    def invalidate_quota(self):
        self._reading = None
        self._after = datetime.now(timezone.utc)
        self.changed.set()

    def read_owned(self, target):
        if (self._scope is None or not isinstance(target, Target) or not target.valid()
                or self._scope.expires_at is not None and self._scope.expires_at <= datetime.now(timezone.utc)
                or target.provider != self._scope.provider or target.account != self.account
                or self._target is not None and not self._target.matches(target)):
            self.revoke()
            return None
        if self._target is None:
            self._target = target
            self.ready.set()
        return self._reading

    def publish(self, owner, *, observed, account, quota, sessions=None):
        """Publish a correlated snapshot, never an unscoped notification.

        For Codex, account and sessions are fresh App Server results. For Claude,
        account is first-party login status and quota includes independently
        attested owner, subscription and extra-usage state from the same host.
        """
        try:
            if (self._target is None or not self._target.matches(owner)
                    or not isinstance(observed, datetime) or observed.utcoffset() != timedelta(0)
                    or self._after is not None and observed <= self._after
                    or not timedelta(0) <= datetime.now(timezone.utc)-observed < timedelta(minutes=5)):
                raise InputError("invalid_target_or_time")
            if owner.provider == "codex":
                scope = codex_scope(account, sessions)
                if (quota.get("threadId", owner.session) != owner.session
                        or quota.get("turnId", owner.turn) != owner.turn):
                    raise InputError("operation_mismatch")
                values = codex_windows(scope, account, quota)
            else:
                scope = claude_scope(account)
                if quota.get("session_id") != owner.session or quota.get("command_uuid") != owner.turn:
                    raise InputError("operation_mismatch")
                values = claude_windows(scope, quota)
            if scope != self._scope:
                raise InputError("workspace_changed")
            samples = []
            now = datetime.now(timezone.utc)
            for (value, reset), name, hours in zip(values, ("five_hour", "seven_day"), (5, 168)):
                if not valid_number(value) or not 0 <= value <= 100 or type(reset) is not int:
                    raise InputError("invalid_quota")
                until = datetime.fromtimestamp(reset, timezone.utc)
                if until <= now or until-observed > timedelta(hours=hours, minutes=1):
                    raise InputError("invalid_reset")
                signal = Signal(owner.provider, "account", "owned-connection", "quota", "%", name)
                samples.append(Observation(signal, value, observed, until))
            reading = OwnedLimits(owner, observed, *samples)
            if self._reading == reading:
                return True
            if self._reading and observed <= self._reading.observed:
                raise InputError("ambiguous_snapshot")
        except (TypeError, ValueError, AttributeError, OverflowError, KeyError, OSError):
            self.revoke()
            return False
        self._reading = reading
        self.changed.set()
        return True
