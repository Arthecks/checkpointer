"""One-shot, simulation-only policy check. No I/O or cross-session cache."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..adapters.common import Capture, InputError, decode
from ..models import Thresholds
from ..simulation import assess_capture
from . import claude, codex

ADAPTERS = {"claude": claude, "codex": codex}
EVENT = "UserPromptSubmit"


@dataclass(frozen=True)
class Scenario:
    """Synthetic controller context supplied independently of the callback."""

    provider: str
    version: str
    session: str = field(repr=False)
    cwd: str = field(repr=False)
    turn: str | None = field(repr=False)
    windows: tuple[str, ...]
    capture: Capture = field(repr=False)


@dataclass(frozen=True)
class Preview:
    reason: str
    state: str = "unknown"
    simulated_response: dict | None = None

    def summary(self):
        # Never return the provider wire response on a command's stdout.
        return {"mode": "dry-run", "protection": "disabled", "enforced": False,
                "quota_state": self.state, "reason": self.reason,
                "would_block": self.simulated_response is not None}


def supported(provider, version):
    return (isinstance(provider, str) and provider in ADAPTERS and isinstance(version, str)
            and version in ADAPTERS[provider].VERSIONS)


def inspect_event(provider, version, raw):
    if not supported(provider, version):
        raise InputError("unverified_version")
    event = decode(raw)
    if event.get("hook_event_name") != EVENT:
        raise InputError("wrong_event")
    if any(key in event for key in ("agent_id", "agent_type", "subagent_id", "stop_hook_active",
                                    "scheduled_task_id", "background_task_id")):
        raise InputError("ambiguous_origin")
    if not isinstance(event.get("prompt"), str):
        raise InputError("invalid_prompt")
    for key in ("cwd", "session_id"):
        if not isinstance(event.get(key), str) or not event[key].strip():
            raise InputError("missing_scope")
    return event


def preview(provider: str, version: str, raw: bytes, scenario: Scenario | None = None, *,
            now: datetime, max_age=timedelta(minutes=5), thresholds=Thresholds()) -> Preview:
    """A refusal is an inert protocol specimen, never delivered to the host."""
    try:
        event = inspect_event(provider, version, raw)
    except InputError as error:
        return Preview(str(error))
    if scenario is None:
        return Preview("no_verified_binding")
    adapter = ADAPTERS[provider]
    if (provider != scenario.provider or version != scenario.version
            or event["session_id"] != scenario.session or event["cwd"] != scenario.cwd
            or not adapter.matches_turn(event, scenario.turn)):
        return Preview("scope_mismatch")
    state, reason = assess_capture(provider, scenario.capture, scenario.windows, now=now,
                                   max_age=max_age, thresholds=thresholds)
    if reason:
        return Preview(reason, state)
    if state == "stop":
        return Preview("simulated_ceiling", "stop", adapter.refusal())
    return Preview("simulated_pass", state)
