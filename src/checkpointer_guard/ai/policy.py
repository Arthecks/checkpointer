"""Pure usage evaluation. No I/O, implicit clock or enforcement."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext

from ..core import budget
from .models import (
    BUDGET_PRECISION, Decision, Finding, Number, Observation, Rule, Signal, State,
    Thresholds, valid_number,
)

_PRIORITY = ("ok", "warn", "stale", "unknown", "stop")


def assess_budget(used: Number, limit: Number, thresholds: Thresholds = Thresholds()) -> State:
    """Compare manual values exactly, independent of caller decimal settings."""
    if not valid_number(used) or not valid_number(limit) or used < 0 or limit <= 0:
        raise ValueError("Invalid budget values")
    with localcontext(Context(prec=BUDGET_PRECISION)):
        ceiling = Decimal(limit) * thresholds.stop_percent / 100
        if used >= ceiling:
            return "stop"
        return budget(Decimal(used), Decimal(limit), Decimal(thresholds.warning_percent) / 100)


def _utc(value: object) -> bool:
    if not isinstance(value, datetime):
        return False
    try:
        return value.utcoffset() == timedelta(0)
    except (TypeError, ValueError, OverflowError):
        return False


def _check(rule: Rule, samples: list[Observation], now: datetime) -> Finding:
    signal = rule.signal
    if signal.metric in ("actual_charge", "context"):
        return Finding(signal, "unknown", "unsupported_budget")
    if not samples:
        return Finding(signal, "unknown", "missing")
    if any(not _utc(item.observed_at) or item.observed_at > now for item in samples):
        return Finding(signal, "unknown", "invalid_time")

    # Replays and concurrent sessions may report the same shared snapshot.
    latest = max(item.observed_at for item in samples)
    current = [item for item in samples if item.observed_at == latest]
    for item in current:
        value, reset = item.value, item.resets_at
        if not valid_number(value) or value < 0:
            return Finding(signal, "unknown", "invalid_value")
        if signal.metric == "quota" and value > 100:
            return Finding(signal, "unknown", "invalid_percentage")
        if signal.metric == "tokens" and value != int(value):
            return Finding(signal, "unknown", "fractional_tokens")
        if reset is not None and (not _utc(reset) or reset <= latest):
            return Finding(signal, "unknown", "invalid_reset")
    if any(item != current[0] for item in current[1:]):
        return Finding(signal, "unknown", "conflict")

    sample = current[0]
    if sample.resets_at is not None and now >= sample.resets_at:
        return Finding(signal, "stale", "window_reset")
    if now - latest >= rule.max_age:
        return Finding(signal, "stale", "expired")
    state = assess_budget(sample.value, rule.limit, rule.thresholds)
    reasons = {"ok": "below_warning", "warn": "warning_reached", "stop": "ceiling_reached"}
    return Finding(signal, state, reasons[state])


def evaluate(rules: Iterable[Rule], observations: Iterable[Observation] | None, *,
             now: datetime) -> Decision:
    """Evaluate all required scopes, preserving individual results in rule order."""
    required = tuple(rules)
    if not required:
        return Decision("unknown", ())
    grouped: dict[Signal, list[Observation]] = defaultdict(list)
    malformed = not isinstance(observations, Iterable)
    for item in (() if malformed else observations):
        if not isinstance(item, Observation) or not isinstance(item.signal, Signal):
            malformed = True
            continue
        grouped[item.signal].append(item)

    findings = []
    for rule in required:
        if not _utc(now):
            result = Finding(rule.signal, "unknown", "invalid_clock")
        else:
            result = _check(rule, grouped[rule.signal], now)
        if malformed and result.state != "stop":
            result = Finding(rule.signal, "unknown", "unscoped_data")
        findings.append(result)
    state = max((result.state for result in findings), key=_PRIORITY.index)
    return Decision(state, tuple(findings))
