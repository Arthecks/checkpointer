"""Claude Code status line snapshots and SDK result messages."""

import re
from decimal import Decimal

from ..models import valid_number
from .common import Capture, InputError, decode, mapping, session_id

_USAGE = {"input": "input_tokens", "output": "output_tokens",
          "cache_read": "cache_read_input_tokens", "cache_creation": "cache_creation_input_tokens"}


def parse(raw, *, observed_at=None, simulation=False, expected_session=None):
    data = decode(raw)
    if "resourceMetrics" in data:
        from . import claude_metrics
        if observed_at is not None or expected_session is not None:
            raise InputError("metrics_require_embedded_scope")
        return claude_metrics.parse(data, simulation=simulation)
    if expected_session is not None:
        if data.get("session_id") != session_id(expected_session) or data.get("type") == "result":
            raise InputError("session_mismatch")
    version = data.get("version")
    if version is not None and (not isinstance(version, str) or
                                not re.fullmatch(r"[12]\.\d+\.\d+(?:[-+][\w.-]+)?", version)):
        raise InputError("unsupported_version")
    result = Capture("claude", "simulation" if simulation else "imported", observed_at)
    if data.get("type") == "result":
        result.tokens("sdk-result", "main_loop", data.get("usage"), _USAGE)
        result.add("sdk-result", "estimated_cost", "session", "session", "estimate",
                   data.get("total_cost_usd"))
        return result
    if not any(key in data for key in ("rate_limits", "context_window", "cost")):
        raise InputError("unsupported_format")

    source = "statusline"
    result.session_match = expected_session is not None
    limits = mapping(data.get("rate_limits"))
    supported = ("five_hour", "seven_day", "spend_limit")
    if any(key not in supported and isinstance(value, dict) for key, value in limits.items()):
        result.issue("unsupported_window")
    for name in supported:
        if limits.get(name) is None:
            continue
        window = mapping(limits[name])
        scope = "gateway" if name == "spend_limit" else "account"
        result.add(source, "quota", scope, name, "default",
                   window.get("used_percentage"), window.get("resets_at"))
        if scope == "gateway":
            if "used_usd" in window:
                result.add(source, "estimated_cost", scope, name, "estimate",
                           window["used_usd"], window.get("resets_at"))
            if "limit_usd" in window:
                limit = window["limit_usd"]
                if valid_number(limit) and limit > 0:
                    result.gateway_limit_usd = Decimal(limit)
                else:
                    result.issue("invalid_gateway_limit")

    context = mapping(data.get("context_window"))
    current = mapping(context.get("current_usage"))
    empty_components = "current_usage" in context and not any(current.get(k) for k in _USAGE.values())
    empty_totals = context.get("total_input_tokens") == context.get("total_output_tokens") == 0
    if empty_components or empty_totals:
        result.issue("empty_context")
    elif "total_input_tokens" in context or "total_output_tokens" in context:
        # Combined input already includes cache reads and writes.
        result.tokens(source, "context", context,
                      {"input": "total_input_tokens", "output": "total_output_tokens"})
    elif current:
        result.tokens(source, "context_components", current, _USAGE)

    if data.get("cost") is not None:
        result.add(source, "estimated_cost", "session", "session", "estimate",
                   mapping(data["cost"]).get("total_cost_usd"))
    return result
