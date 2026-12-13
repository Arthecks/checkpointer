"""Dry-run reports only. Never accept a real target or emit a provider command."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from ..models import Thresholds
from ..simulation import demo_capture
from .rehearsal import Reading, Rehearsal, Target


def add_arguments(parser):
    parser.add_argument("--provider", required=True, choices=("claude", "codex"))
    parser.add_argument("--surface", choices=("python-sdk-stream", "post-tool-batch",
                                              "app-server-v2", "external-cli"))
    parser.add_argument("--simulate-used", type=int, help="Run a synthetic quota check (0 to 100)")
    parser.add_argument("--age-seconds", type=int, default=0)
    parser.add_argument("--warning-percent", default="80")
    parser.add_argument("--safety-margin-percent", default="0")


def show(args):
    surface = args.surface or ("python-sdk-stream" if args.provider == "claude" else "app-server-v2")
    data = {"provider": args.provider, "surface": surface, "mode": "dry-run", "origin": "none",
            "outcome": "no_verified_controller", "enforced": False, "sent": False,
            "would_interrupt": False}
    if args.simulate_used is not None:
        if not 0 <= args.simulate_used <= 100 or not 0 <= args.age_seconds <= 86400:
            raise ValueError("Invalid simulated usage or age")
        thresholds = Thresholds(Decimal(args.warning_percent), Decimal(args.safety_margin_percent))
        now = datetime.now(timezone.utc)
        observed = now - timedelta(seconds=args.age_seconds)
        windows, capture = demo_capture(args.provider, args.simulate_used, observed, now)
        target = Target(args.provider, surface, "fixture", "session", "turn", 42)
        boundary = None
        if surface == "post-tool-batch":
            boundary = {"hook_event_name": "PostToolBatch", "session_id": target.session}
        view = Reading(target, target, capture, True, boundary)
        plan = Rehearsal(target, windows, thresholds=thresholds)
        plan.request(lambda: view)
        data.update(plan.summary())
        if data["outcome"] == "pending":
            data.update(outcome="would_request", would_interrupt=True)
    print(json.dumps(data))
    return 0
