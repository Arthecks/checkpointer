"""Explicitly approved, single-turn clients. Never used by local monitoring."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from time import monotonic
from typing import Protocol

from .clients import Claude, Codex
from .authority import WorkspaceAuthority
from ..adapters.common import MAX_BYTES, decode
from ..interrupt.rehearsal import Target
from ..models import valid_number
from ..protection import OwnedLimits, TurnGuard
from ...render.checkpoints import Manager, inspect, plain, stamp


class Authority(Protocol):
    """Trusted embedding host, exclusive to this run and serialized on this loop.

    Use an opaque account generation. Signal every change, including loss of
    verification. Return an immutable current snapshot or None immediately.
    Never manufacture an attestation from the requested target or a local log.
    """
    account: str
    changed: asyncio.Event

    def read_owned(self, target: Target) -> OwnedLimits | None: ...


@dataclass(frozen=True, repr=False)
class Protection:
    source: Path
    destination: Path
    ceiling: int | Decimal
    enabled: bool = False

    def __post_init__(self):
        if not valid_number(self.ceiling) or not 0 < self.ceiling <= 100:
            raise ValueError("Invalid quota ceiling")
        if (not self.source.is_absolute() or not self.destination.is_absolute()
                or self.source.resolve() != self.source
                or self.destination.resolve() != self.destination):
            raise ValueError("Use absolute, direct checkpoint paths")


@dataclass
class Result:
    outcome: str = "unconfirmed"
    protection: str = "disabled"
    checkpoint: Path | None = field(default=None, repr=False)
    submitted: bool = False
    acknowledged: bool = False
    terminal_abort: bool = False

    @property
    def manual_resume_required(self):
        """Even ambiguous delivery must never trigger an automatic retry."""
        return self.submitted


def _save(policy):
    source = policy.source
    if (source.resolve(strict=True) != source or not plain(source)
            or policy.destination.resolve() != policy.destination):
        raise ValueError("Unsafe checkpoint path")
    before = stamp(source)
    folder = Manager(source, policy.destination).save(milestone=True)
    if inspect(folder) != "verified" or stamp(source) != before:
        raise ValueError("Checkpoint verification failed")
    return folder, before, stamp(folder / "project"), stamp(folder / "sha256")


class _Session:
    """All lifecycle transitions and pipe writes occur on the owning event loop."""

    def __init__(self, client, process, policy, authority, account):
        self.client, self.process = client, process
        self.policy, self.authority = policy, authority
        self.account = account
        self.result = Result()
        self.watcher = None
        self.invalid = self.finished = self.inactive = self.expired = False
        self.launched = datetime.now(timezone.utc)
        self.sent_at = None
        self.deadline = None
        if policy is not None and policy.enabled is True:
            self.result.protection = "unverified"

    def send(self, command):
        payload = json.dumps(command, separators=(",", ":")).encode("ascii")
        if len(payload) > MAX_BYTES or self.process.returncode is not None:
            raise ValueError("Unavailable client")
        self.process.stdin.write(payload + b"\n")

    def active(self, owner):
        client, process = self.client, self.process
        return (not self.invalid and not self.inactive and not self.finished and not self.result.submitted
                and process.pid == owner.pid and process.returncode is None
                and not process.stdin.is_closing() and not process.stdout.at_eof()
                and self.authority.account == owner.account
                and client.session == owner.session and client.turn == owner.turn)

    async def protect(self):
        client, authority, policy = self.client, self.authority, self.policy
        result = self.result
        try:
            owner = Target(client.provider, client.surface, self.account, client.session,
                           client.turn, self.process.pid)
            if not owner.valid() or not isinstance(authority.changed, asyncio.Event):
                return
            gate = TurnGuard(owner, client.version, enabled=policy.enabled, ceiling=policy.ceiling)
            previous = None
            while self.active(owner):
                authority.changed.clear()
                reading = authority.read_owned(owner)
                if isinstance(reading, OwnedLimits) and owner.matches(reading.owner):
                    if previous is not None and (reading.observed < previous.observed
                            or reading.observed == previous.observed and reading != previous):
                        result.protection = "withheld"
                        return
                    previous = reading
                if authority.changed.is_set():
                    return
                if gate.permits(reading) and reading.observed >= self.launched:
                    break
                await authority.changed.wait()
            else:
                return
            if not self.active(owner):
                return
            result.protection = "preparing"
            started, wall = monotonic(), datetime.now(timezone.utc)
            try:
                folder, original, data, checksum = await asyncio.to_thread(_save, policy)
            except (OSError, ValueError, RuntimeError):
                result.protection = "checkpoint_failed"
                return
            result.checkpoint = folder
            result.protection = "withheld"
            # Allow queued completions and revocations to reach the reader first.
            await asyncio.sleep(0)
            if not self.active(owner) or authority.changed.is_set():
                return
            if (not plain(policy.source) or policy.source.resolve() != policy.source
                    or stamp(policy.source) != original or folder.resolve() != folder
                    or not plain(folder / "project") or stamp(folder / "project") != data
                    or not plain(folder / "sha256") or stamp(folder / "sha256") != checksum):
                return
            current = authority.read_owned(owner)
            if (not gate.permits(current) or current != reading or authority.changed.is_set()
                    or datetime.now(timezone.utc) < wall or not 0 <= monotonic()-started < 3
                    or not self.active(owner)):
                return
            # No await between revalidation and the sole control write.
            self.send(client.interrupt())
            self.sent_at = monotonic()
            result.submitted = True
            result.protection = "submitted"
            self.deadline = asyncio.get_running_loop().call_later(3, self.expire)
            await asyncio.wait_for(self.process.stdin.drain(), 3)
        except Exception:
            # A failed host or ambiguous delivery cannot authorize a retry.
            result.protection = "unconfirmed" if result.submitted else "withheld"

    def expire(self):
        if not self.reader.done():
            self.invalid = self.expired = True
            self.reader.cancel()

    def accept(self, event):
        result = self.result
        try:
            state = self.client.receive(event, self.send)
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            state = "invalid"
        if state == "quota_update":
            # Notifications without a quota owner cannot refresh a prior reading.
            if self.watcher and not result.submitted:
                if isinstance(self.authority, WorkspaceAuthority):
                    self.authority.invalidate_quota()
                else:
                    self.invalid = True
        elif state == "active" and not self.invalid and not self.finished:
            if result.protection == "unverified" and self.authority is not None:
                self.watcher = asyncio.create_task(self.protect())
        elif state == "acknowledged" and result.submitted and not result.acknowledged:
            result.acknowledged = True
        elif state == "inactive":
            self.inactive = True
        elif state == "other_user" and result.submitted:
            # Claude can emit a synthetic user interruption notice before its result.
            return
        elif state in ("completed", "failed", "interrupted", "unconfirmed"):
            self.finished = True
            result.terminal_abort = state == "interrupted"
            if not result.terminal_abort:
                result.outcome = state
        elif state is not None:
            self.invalid = True
        if self.invalid or self.inactive or self.finished:
            if isinstance(self.authority, WorkspaceAuthority):
                self.authority.revoke()
            if self.watcher and not self.watcher.done() and result.protection == "unverified":
                self.watcher.cancel()
        if (self.finished and not self.invalid and result.terminal_abort and result.acknowledged
                and 0 <= monotonic()-self.sent_at < 3):
            result.protection = result.outcome = "interrupted"

    async def drive(self, prompt):
        self.client.begin(prompt, self.send)
        await self.process.stdin.drain()
        await self.monitor()

    async def monitor(self):
        """Drain this owned stream through terminal confirmation without sending a prompt."""
        result = self.result
        while True:
            raw = await self.process.stdout.readline()
            if not raw or not raw.endswith(b"\n"):
                break
            self.accept(decode(raw))
            if self.finished and (not result.submitted or not result.terminal_abort
                                  or result.acknowledged or self.invalid):
                break
            if self.invalid and not self.client.turn:
                break


async def run(provider, executable, prompt, *, cwd, env, policy=None, authority=None,
              approve_request=False):
    """Start one client for one explicitly authorized request, never attach or restart.

    The caller supplies a trusted executable, working directory and dedicated
    environment. Approving a request and enabling protection are separate choices.
    """
    if approve_request is not True:
        raise PermissionError("Separate approval required for this request")
    if (provider not in ("claude", "codex") or not isinstance(prompt, str) or not prompt.strip()
            or not executable.is_absolute() or not executable.is_file()
            or (os.name == "nt" and executable.suffix.lower() != ".exe")
            or not cwd.is_absolute() or cwd.resolve(strict=True) != cwd or not cwd.is_dir()
            or not isinstance(env, dict) or not env
            or (policy is not None and not isinstance(policy, Protection))):
        raise ValueError("Invalid managed launch")
    account = None
    if policy is not None and policy.enabled is True and authority is not None:
        account = getattr(authority, "account", None)
    else:
        authority = None
    client = (Claude if provider == "claude" else Codex)(cwd)
    proc = await asyncio.create_subprocess_exec(
        str(executable), *client.arguments(), env=dict(env), cwd=cwd,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL, limit=MAX_BYTES)
    session = _Session(client, proc, policy, authority, account)
    session.reader = asyncio.create_task(session.drive(prompt))
    try:
        await session.reader
    except asyncio.CancelledError:
        if not session.expired:
            raise
    except (OSError, EOFError, ValueError, asyncio.TimeoutError):
        session.invalid = True
    finally:
        if isinstance(authority, WorkspaceAuthority):
            authority.revoke()
        if session.deadline:
            session.deadline.cancel()
        session.finished = True
        if session.watcher:
            if session.result.protection == "unverified":
                session.watcher.cancel()
            await asyncio.gather(session.watcher, return_exceptions=True)
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except asyncio.TimeoutError:
            session.invalid = True
    if session.invalid:
        session.result.outcome = "unconfirmed"
    if session.result.protection == "submitted" or (session.invalid and session.result.submitted):
        session.result.protection = "unconfirmed"
    return session.result
