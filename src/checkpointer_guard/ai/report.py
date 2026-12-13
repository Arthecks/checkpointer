"""Advisory reports. Quota decisions never represent token or billing limits."""

from datetime import timedelta
from decimal import Decimal

from .models import Rule
from .policy import evaluate

_ACTION = {"ok": "monitor", "warn": "review_usage", "stop": "stop_recommended",
           "unknown": "verify_usage", "stale": "refresh_usage"}


def _number(value):
    # Preserve every decimal digit in JSON without a binary float round trip.
    return str(value) if isinstance(value, Decimal) else value


def _summary(states):
    for state in ("stop", "unknown", "stale", "warn", "ok"):
        if state in states:
            return state
    return "unknown"


def report(capture, *, now, max_age: timedelta, thresholds):
    issues = list(capture.issues)
    observed = capture.observed_at
    age = None
    if observed is None or observed > now:
        if capture.observations:
            issues.append("missing_time" if observed is None else "future_time")
    else:
        age = int((now - observed).total_seconds())

    rows = []
    for item in capture.observations:
        signal = item.signal
        row = dict(metric=signal.metric, unit=signal.unit, scope=signal.scope,
                   source=signal.source, window=signal.window, bucket=signal.bucket,
                   value=_number(item.value),
                   resets_at=item.resets_at.isoformat() if item.resets_at else None)
        if signal.metric == "quota":
            rule = Rule(signal, 100, max_age, thresholds)
            finding = evaluate([rule], [item], now=now).findings[0]
            row.update(state=finding.state, reason=finding.reason, limit=100)
        elif item.value is None or age is None:
            row["state"] = "unknown"
        elif age >= max_age.total_seconds() or (item.resets_at and now >= item.resets_at):
            row["state"] = "stale"
        else:
            row["state"] = "available"
        rows.append(row)

    quotas = [r for r in rows if r["metric"] == "quota"]
    states = [r["state"] for r in quotas]
    incomplete = {"missing_bucket", "unsupported_window", "missing_reset",
                  "missing_duration", "last_rate_event_only"}
    if incomplete.intersection(issues):
        states.append("unknown")
    state = _summary(states)
    limiting = next((r for r in quotas if r["state"] == state), None)
    if not quotas:
        issues.append("missing_quota")
    if not any(r["metric"] == "tokens" for r in rows):
        issues.append("missing_tokens")
    if not any(r["metric"] == "estimated_cost" for r in rows):
        issues.append("unsupported_cost" if capture.provider == "codex" else "missing_cost")
    return {
        "origin": capture.origin, "observed_at": observed.isoformat() if observed else None,
        "age_seconds": age, "quota_state": state, "recommendation": _ACTION[state],
        "limiting_window": ({k: limiting[k] for k in ("bucket", "window", "scope")}
                            if limiting else None),
        "actual_charges": "unknown", "gateway_limit_usd": _number(capture.gateway_limit_usd),
        "observations": rows, "issues": list(dict.fromkeys(issues)), "enforced": False,
    }
