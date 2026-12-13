"""Shared synthetic evidence for prompt and interruption rehearsals."""

import json

from .adapters import claude, codex
from .models import Rule
from .policy import evaluate


def demo_capture(provider, used, observed, now):
    reset = int(now.timestamp()) + 3600
    if provider == "claude":
        adapter, windows = claude, ("five_hour",)
        data = {"rate_limits": {"five_hour": {
            "used_percentage": used, "resets_at": reset}}}
    else:
        adapter, windows = codex, ("primary/300m",)
        data = {"rateLimits": {"limitId": "codex", "primary": {
            "usedPercent": used, "windowDurationMins": 300, "resetsAt": reset}}}
    capture = adapter.parse(json.dumps(data).encode(), observed_at=observed, simulation=True)
    return windows, capture


def assess_capture(provider, capture, windows, *, now, max_age, thresholds):
    source, bucket = {
        "codex": ("simulation/app-server", "codex"),
        "claude": ("simulation/statusline", "default"),
    }[provider]
    if capture.origin != "simulation" or capture.provider != provider:
        return "unknown", "unverified_source"
    if capture.issues:
        return "unknown", "incomplete_capture"
    quotas = [o for o in capture.observations if o.signal.metric == "quota"]
    if not quotas or {o.signal.window for o in quotas} != set(windows):
        return "unknown", "missing_or_unexpected_window"
    if len(quotas) != len(set(windows)):
        return "unknown", "ambiguous_snapshot"
    if any(o.signal.source != source or o.signal.scope != "account"
           or o.signal.bucket != bucket or o.resets_at is None
           or o.observed_at != capture.observed_at for o in quotas):
        return "unknown", "unverified_source"
    rules = [Rule(o.signal, 100, max_age, thresholds) for o in quotas]
    decision = evaluate(rules, quotas, now=now)
    # A valid stop in one window cannot certify an incomplete simulated binding.
    for state in ("unknown", "stale"):
        if any(item.state == state for item in decision.findings):
            return state, "unverified_quota"
    return decision.state, None
