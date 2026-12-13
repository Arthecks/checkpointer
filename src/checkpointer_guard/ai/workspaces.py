"""Compare minimal provider evidence. No identity is persisted."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from secrets import token_bytes

from .adapters.common import InputError, mapping, timestamp

_KEY = token_bytes(32)


def _id(value):
    if not isinstance(value, str) or not value or value != value.strip() or len(value) > 512:
        raise InputError("missing_identity")
    return value


def _key(*values):
    raw = json.dumps([_id(v) for v in values], ensure_ascii=True).encode()
    return hashlib.blake2s(raw, key=_KEY).digest()


def plan(value):
    if value == "plus":
        return "plus"
    if value in ("team", "business"):
        return "business"
    return "unknown"


@dataclass(frozen=True)
class Scope:
    provider: str
    plan: str
    principal: bytes = field(repr=False)
    login: bytes = field(repr=False)
    expires_at: datetime | None = field(default=None, repr=False)


def codex_scope(account, listing):
    """Correlate account/read with one active accountSession/list response."""
    user = _id(account.get("userId"))
    profile = mapping(account.get("account"))
    tier = plan(profile.get("planType"))
    if profile.get("type") != "chatgpt" or tier == "unknown":
        raise InputError("unsupported_account")
    login = _id(listing.get("activeSessionId"))
    sessions = listing.get("sessions")
    if not isinstance(sessions, list) or not 1 <= len(sessions) <= 64:
        raise InputError("ambiguous_login")
    active, seen = [], set()
    for item in sessions:
        key = _id(mapping(item).get("sessionId"))
        if key in seen or type(item.get("isActive")) is not bool:
            raise InputError("ambiguous_login")
        seen.add(key)
        if item["isActive"]:
            active.append(item)
    if (len(active) != 1 or active[0]["sessionId"] != login or active[0].get("userId") != user):
        raise InputError("login_mismatch")
    selected = active[0]
    workspace = _id(selected.get("selectedWorkspaceAccountId"))
    routing = mapping(account.get("workspaceRouting"))
    if routing.get("chatgptAccountId", workspace) != workspace:
        raise InputError("routing_mismatch")
    spaces = selected.get("workspaces")
    if not isinstance(spaces, list) or not 1 <= len(spaces) <= 512:
        raise InputError("missing_workspace")
    matches = [row for row in spaces if _id(mapping(row).get("accountId")) == workspace]
    expected = "personal" if tier == "plus" else "workspace"
    if len(matches) != 1 or matches[0].get("kind") not in (None, expected):
        raise InputError("workspace_mismatch")
    return Scope("codex", tier, _key(user, workspace), _key(login))


def creator(meta):
    if meta.get("account_scoped") is not True:
        raise InputError("unscoped_thread")
    return _key(meta.get("creator_user_id"), meta.get("creator_account_id"))


def codex_windows(scope, account, limits):
    """Only the standard Codex bucket. Never use credit balances or fallback buckets."""
    if (scope.provider != "codex" or scope.principal != _key(account.get("userId"), limits.get("accountId"))
            or limits.get("ordinaryUsageAllowed") is not True):
        raise InputError("unverified_quota_owner")
    legacy = mapping(limits.get("rateLimits"))
    buckets = limits.get("rateLimitsByLimitId")
    bucket = legacy if buckets is None else mapping(mapping(buckets).get("codex"))
    spend = bucket.get("spendControlReached")
    if (bucket.get("limitId") != "codex" or plan(bucket.get("planType")) != scope.plan
            or (spend is not False and spend is not None)
            or bucket.get("individualLimit") is not None):
        raise InputError("unsupported_quota")
    if legacy.get("limitId") == "codex" and any(
            legacy.get(k) != bucket.get(k) for k in (
                "primary", "secondary", "planType", "individualLimit", "spendControlReached")):
        raise InputError("conflicting_quota")
    result = []
    for key, duration in (("primary", 300), ("secondary", 10080)):
        row = mapping(bucket.get(key))
        minutes = row.get("windowDurationMins")
        if type(minutes) is not int or minutes != duration:
            raise InputError("invalid_duration")
        result.append((row.get("usedPercent"), row.get("resetsAt")))
    return result


def claude_scope(status):
    """A first-party subscription login, independent of the quota owner check."""
    tier = status.get("subscriptionType")
    expiry = timestamp(status.get("loginExpiresAt"))
    if (status.get("loggedIn") is not True or status.get("authMethod") != "claude.ai"
            or status.get("apiProvider") != "firstParty" or status.get("apiKeySource")
            or tier not in ("pro", "max", "ultra", "team", "enterprise")
            or expiry <= datetime.now(timezone.utc)):
        raise InputError("unsupported_login")
    return Scope("claude", tier, _key(status.get("email"), status.get("orgId")),
                 _key(status.get("configDirectory")), expiry)


def claude_windows(scope, quota):
    # The owner fields must come from a trusted host. A status line alone lacks them.
    if (scope.provider != "claude" or scope.principal != _key(quota.get("email"), quota.get("orgId"))
            or scope.plan != quota.get("subscriptionType") or quota.get("extraUsage") is not False):
        raise InputError("unverified_quota_owner")
    limits = mapping(quota.get("rate_limits"))
    if set(limits) != {"five_hour", "seven_day"}:
        raise InputError("unsupported_quota")
    return [(mapping(limits[key]).get("used_percentage"), limits[key].get("resets_at"))
            for key in ("five_hour", "seven_day")]
