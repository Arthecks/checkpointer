"""Read Codex exec events and App Server v2 captures without starting a client."""

from dataclasses import dataclass, field
from io import BytesIO
import re

from .common import MAX_BYTES, MAX_EVENTS, Capture, InputError, decode, mapping, session_id, timestamp
from ..workspaces import plan


@dataclass
class RolloutCapture(Capture):
    quota_plan: str = "unknown"
    workspace_key: bytes | None = field(default=None, repr=False)
    # Codex's own enum when it reports an exhausted limit and sends no window values.
    limit_reached: str | None = None


_SNAKE = {"input": "input_tokens", "output": "output_tokens", "cached_input": "cached_input_tokens",
          "reasoning_output": "reasoning_output_tokens", "total": "total_tokens",
          "cache_write": "cache_write_input_tokens"}
_CAMEL = {"input": "inputTokens", "output": "outputTokens", "cached_input": "cachedInputTokens",
          "reasoning_output": "reasoningOutputTokens", "total": "totalTokens",
          "cache_write": "cacheWriteInputTokens"}


def _windows(result, data, bucket, *, rollout=False):
    source = "rollout" if rollout else "app-server"
    used, minutes, reset = (("used_percent", "window_minutes", "resets_at") if rollout else
                            ("usedPercent", "windowDurationMins", "resetsAt"))
    for slot in ("primary", "secondary"):
        if data.get(slot) is None:
            continue
        item = mapping(data[slot])
        duration = item.get(minutes)
        window = slot
        if duration is None:
            result.issue("missing_duration")
        elif type(duration) is int and 0 < duration <= 10**8:
            window = f"{slot}/{duration}m"
        else:
            raise InputError("invalid_duration")
        result.add(source, "quota", "account", window, bucket, item.get(used), item.get(reset))


def _rates(result, data):
    # The compatibility view can repeat the first bucket. Never add both.
    buckets = data.get("rateLimitsByLimitId")
    if buckets is not None:
        buckets = mapping(buckets)
        if len(buckets) > 32:
            raise InputError("too_many_buckets")
        for index, (name, value) in enumerate(buckets.items(), 1):
            entry = mapping(value)
            if entry.get("primary") is None and entry.get("secondary") is None:
                result.issue("missing_bucket")
            if entry.get("limitId") not in (None, name):
                raise InputError("conflicting_bucket")
            # Never echo arbitrary identifiers from the provider.
            _windows(result, entry, "codex" if name == "codex" else f"other-{index}")
    else:
        entry = mapping(data.get("rateLimits"))
        bucket = "codex" if entry.get("limitId") == "codex" else "default"
        _windows(result, entry, bucket)


def _events(raw):
    if len(raw) > MAX_BYTES:
        raise InputError("oversized")
    # A single formatted RPC object is also valid input.
    try:
        yield decode(raw)
    except InputError as error:
        if str(error) != "invalid_json" or b"\n" not in raw:
            raise
        count = 0
        for line in BytesIO(raw):
            if line.strip():
                count += 1
                if count > MAX_EVENTS:
                    raise InputError("too_many_events")
                yield decode(line)


def _rate_event(event):
    if event.get("method") == "account/rateLimits/updated":
        return mapping(event.get("params"))
    for obj in (event, event.get("result")):
        if isinstance(obj, dict) and ("rateLimits" in obj or "rateLimitsByLimitId" in obj):
            return obj
    return None


def parse(raw, *, observed_at=None, simulation=False):
    result = Capture("codex", "simulation" if simulation else "imported", observed_at)
    rates = tokens = None
    rate_events = 0
    for event in _events(raw):
        if event.get("jsonrpc", "2.0") != "2.0":
            raise InputError("unsupported_version")
        kind, method = event.get("type"), event.get("method")
        if (method == "account/updated" or isinstance(method, str)
                and method.startswith(("accountSession/", "workspace/"))):
            raise InputError("account_changed")
        snapshot = _rate_event(event)
        if snapshot is not None:
            rates = snapshot
            rate_events += 1
        if kind == "turn.completed":
            tokens = ("exec", "turn", event.get("usage"), _SNAKE)
        elif kind in ("turn.started", "turn.failed", "thread.started", "error"):
            tokens = ("exec", "turn", None, _SNAKE)
        elif method == "thread/tokenUsage/updated":
            usage = mapping(mapping(event.get("params")).get("tokenUsage"))
            tokens = ("app-server", "thread", usage.get("total"), _CAMEL)
    if rates is None and tokens is None:
        raise InputError("unsupported_format")
    if rates is not None:
        _rates(result, rates)
        if rate_events > 1:
            result.issue("last_rate_event_only")
    if tokens is not None:
        result.tokens(*tokens)
    return result


def _workspace(identity, account_id):
    """Compare an experimental accountSession/list projection in memory only."""
    identity = mapping(identity)
    keys = {"activeSessionId", "sessions", "userId"}
    if set(identity) != keys or not isinstance(identity["sessions"], list):
        raise InputError("invalid_account_projection")
    for value in (identity["activeSessionId"], identity["userId"], account_id):
        if not isinstance(value, str) or not value.strip() or len(value) > 256:
            raise InputError("incomplete_account_evidence")
    active = []
    seen = set()
    for item in identity["sessions"]:
        if set(mapping(item)) != {"sessionId", "userId", "isActive", "selectedWorkspaceAccountId"}:
            raise InputError("invalid_account_projection")
        login = item["sessionId"]
        if (not isinstance(login, str) or not login.strip() or login in seen
                or type(item["isActive"]) is not bool):
            raise InputError("ambiguous_login")
        seen.add(login)
        if item["isActive"]:
            active.append(item)
    if len(active) != 1 or active[0]["sessionId"] != identity["activeSessionId"]:
        raise InputError("ambiguous_login")
    if (active[0]["userId"] != identity["userId"]
            or active[0]["selectedWorkspaceAccountId"] != account_id):
        raise InputError("workspace_mismatch")


def context(raw, *, expected, observed_at, simulation=False):
    """Inspect allowlisted fields from a host's existing App Server v2 replies.

    The caller correlates replies on one connection and discards them on account
    changes. Payloads cannot establish identity or connection provenance.
    """
    if not expected:
        raise InputError("missing_host_thread")
    session_id(expected)
    data = decode(raw)
    if set(data) - {"identity"} != {"account", "thread", "limits"}:
        raise InputError("invalid_context")
    account = mapping(data["account"])
    if account != {"type": "chatgpt"}:
        raise InputError("unsupported_account_projection")
    thread = mapping(data["thread"])
    if set(thread) != {"id", "sessionId", "parentThreadId", "status"}:
        raise InputError("invalid_thread_projection")
    if (thread["id"] != expected or thread["sessionId"] != expected
            or thread["parentThreadId"] is not None):
        raise InputError("session_mismatch")
    if thread["status"] != {"type": "active"}:
        raise InputError("thread_not_active")
    limits = mapping(data["limits"])
    if "identity" in data:
        _workspace(data["identity"], limits.get("accountId"))
    allowed = {"rateLimits", "rateLimitsByLimitId", "accountId", "ordinaryUsageAllowed"}
    if not limits or not set(limits) <= allowed:
        raise InputError("invalid_limit_projection")
    if "ordinaryUsageAllowed" in limits and limits["ordinaryUsageAllowed"] is not True:
        raise InputError("ordinary_usage_unconfirmed")
    buckets = mapping(limits.get("rateLimitsByLimitId"))
    for entry in [limits.get("rateLimits"), *buckets.values()]:
        entry = mapping(entry)
        if not set(entry) <= {"limitId", "primary", "secondary"}:
            raise InputError("invalid_limit_projection")
        for name in ("primary", "secondary"):
            window = mapping(entry.get(name))
            if not set(window) <= {"usedPercent", "windowDurationMins", "resetsAt"}:
                raise InputError("invalid_limit_projection")
    result = Capture("codex", "simulation" if simulation else "imported", observed_at)
    _rates(result, limits)
    if not result.observations:
        raise InputError("missing_quota")
    result.session_match = True
    result.workspace_match = "identity" in data
    result.issue("account_ownership_unverified")
    return result


def rollout_event(raw: bytes, *, simulation: bool, thread=None) -> Capture:
    """Decode one preselected local protocol event. No envelope identifiers survive."""
    data = decode(raw)
    payload = mapping(data.get("payload"))
    if data.get("type") != "event_msg" or payload.get("type") != "token_count":
        raise InputError("unsupported_format")
    rates = mapping(payload.get("rate_limits"))
    if thread is not None and any(
            obj[key] != thread for obj in (data, payload, rates, mapping(payload.get("info")))
            for key in ("session_id", "sessionId", "thread_id", "threadId") if key in obj):
        raise InputError("session_mismatch")
    observed = timestamp(data.get("timestamp"))
    result = RolloutCapture("codex", "simulation" if simulation else "local", observed,
                            quota_plan=plan(rates.get("plan_type")))
    counts = mapping(payload.get("info")).get("total_token_usage")
    if counts is not None:
        result.tokens("rollout", "thread", counts, _SNAKE)
    limit_id = rates.get("limit_id")
    bucket = "codex" if limit_id == "codex" else "default" if limit_id is None else "other-1"
    _windows(result, rates, bucket, rollout=True)
    reached = rates.get("rate_limit_reached_type")
    if isinstance(reached, str) and re.fullmatch(r"[a-z_]{1,64}", reached):
        result.limit_reached = reached
    return result
