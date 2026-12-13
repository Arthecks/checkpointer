"""User-facing dry runs. Hook hosts use the separate neutral entry point."""

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from ..adapters.common import InputError
from ..models import Thresholds
from ..simulation import demo_capture
from .preview import EVENT, Preview, Scenario, preview, supported
from .setup import configure


def add_commands(commands):
    check = commands.add_parser("hook-check", help="Inspect disabled protection or run a synthetic prompt")
    config = commands.add_parser("hook-config", help="Rehearse setup on disposable JSON fixtures only")
    for parser in (check, config):
        parser.add_argument("--provider", required=True, choices=("claude", "codex"))
        parser.add_argument("--client-version", required=True, help="Exact version to check")
    check.add_argument("--simulate-used", type=int, help="Synthetic quota percentage from 0 to 100")
    check.add_argument("--age-seconds", type=int, default=0, help="Synthetic sample age (default 0)")
    check.add_argument("--warning-percent", default="80")
    check.add_argument("--safety-margin-percent", default="0")
    config.add_argument("--fixture-dir", required=True, help="Directory containing the named test fixture")
    actions = config.add_mutually_exclusive_group()
    actions.add_argument("--stage", action="store_const", dest="action", const="stage")
    actions.add_argument("--rollback", action="store_const", dest="action", const="rollback")
    config.set_defaults(action="preview")


def _check(args):
    provider, version = args.provider, args.client_version
    if not supported(provider, version):
        return Preview("unverified_version")
    if args.simulate_used is None:
        return Preview("no_verified_binding")
    if not 0 <= args.simulate_used <= 100 or not 0 <= args.age_seconds <= 86400:
        raise ValueError("Invalid simulated usage or age")
    thresholds = Thresholds(Decimal(args.warning_percent), Decimal(args.safety_margin_percent))
    now = datetime.now(timezone.utc)
    observed = now - timedelta(seconds=args.age_seconds)
    windows, capture = demo_capture(provider, args.simulate_used, observed, now)
    event = {"hook_event_name": EVENT, "session_id": "fixture", "cwd": "/fixture", "prompt": ""}
    if provider == "codex":
        event["turn_id"] = "fixture-turn"
    scenario = Scenario(provider, version, "fixture", "/fixture", event.get("turn_id"), windows, capture)
    return preview(provider, version, json.dumps(event).encode(), scenario,
                   now=now, thresholds=thresholds)


def show(args):
    pinned = supported(args.provider, args.client_version)
    result = {"provider": args.provider, "version_pinned": pinned, "protection": "disabled",
              "enforced": False, "live_verified": False}
    if args.command == "hook-check":
        result.update(_check(args).summary())
        result["origin"] = "none" if args.simulate_used is None else "simulation"
    else:
        result["mode"] = "fixture"
        try:
            result["action"] = configure(args.fixture_dir, args.provider,
                                         args.client_version, args.action)
        except InputError as error:
            result["error"] = str(error)
        except FileExistsError:
            result["error"] = "busy_or_existing_backup"
        except (OSError, ValueError):
            result["error"] = "fixture_unavailable"
    print(json.dumps(result))
    return 1 if "error" in result else 0
