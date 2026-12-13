"""CLI orchestration. No provider execution, account requests or persistent state."""

import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from .adapters import claude, codex, local
from .adapters.common import MAX_BYTES, Capture, InputError, open_regular, timestamp
from .models import Thresholds
from .report import report


def add_arguments(parser):
    claude_source = parser.add_mutually_exclusive_group()
    claude_source.add_argument("--claude-input", metavar="FILE",
                               help="Status line, SDK or OTLP metrics JSON, or - for stdin")
    claude_source.add_argument("--claude-local", action="store_true",
                               help="Read latest local reply counters and optional quota bridge")
    claude_source.add_argument("--claude-session", action="store_true",
                               help="Compare status line stdin with the host Claude session")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--codex-input", metavar="FILE", help="Exec JSONL or App Server JSON, or - for stdin")
    source.add_argument("--codex-context", action="store_true",
                        help="Compare a minimal App Server snapshot on stdin with the host root thread")
    source.add_argument("--codex-local", action="store_true",
                        help="Prefer exact host thread, otherwise report unbound recent usage")
    for name in ("claude", "codex"):
        parser.add_argument(f"--{name}-observed-at", metavar="TIME",
                            help="Original measurement time with UTC offset for the supplied input")
    parser.add_argument("--simulate", action="store_true", help="Label all supplied inputs as simulations")
    parser.add_argument("--max-age-seconds", type=int, default=300, help="Expiry in seconds (default 300)")
    parser.add_argument("--warning-percent", default="80")
    parser.add_argument("--safety-margin-percent", default="0")


def _read(path):
    if path == "-":
        return sys.stdin.buffer.read(MAX_BYTES + 1)
    with open_regular(Path(path)) as stream:
        return stream.read(MAX_BYTES + 1)


def _capture(name, path, time, simulate, use_local, now, compare=False):
    origin = "local" if use_local else ("simulation" if simulate else "imported")
    try:
        if use_local and name == "claude":
            from .adapters.claude_local import read_claude
            from ..desktop.data import config_path
            return read_claude(config_path().with_name("claude-limits.json"), {})
        if use_local:
            return local.read_codex(now)
        if path is None:
            raise InputError("no_input")
        observed = timestamp(time) if time is not None else None
        if compare and name == "codex":
            expected = os.environ.get("CODEX_THREAD_ID")
            if not expected:
                raise InputError("missing_host_thread")
            return codex.context(_read(path), expected=expected, observed_at=observed)
        if compare:
            expected = os.environ.get("CLAUDE_CODE_SESSION_ID")
            if not expected:
                raise InputError("missing_host_session")
            return claude.parse(_read(path), observed_at=observed, expected_session=expected)
        adapter = claude if name == "claude" else codex
        return adapter.parse(_read(path), observed_at=observed, simulation=simulate)
    except InputError as exc:
        reason = str(exc)
    except (OSError, RuntimeError):
        reason = "unavailable"
    except (ValueError, OverflowError, RecursionError):
        reason = "invalid_input"
    return Capture(name, origin, issues=[reason])


def show(args):
    if args.codex_context:
        if args.simulate:
            raise ValueError("Host comparison cannot use simulation inputs")
        args.codex_input = "-"
    if args.claude_session:
        if args.simulate:
            raise ValueError("Session comparison cannot use simulation inputs")
        args.claude_input = "-"
    if args.claude_input == args.codex_input == "-":
        raise ValueError("Standard input can supply only one provider")
    if args.simulate and (args.codex_local or args.claude_local or not (args.claude_input or args.codex_input)):
        raise ValueError("Simulation requires supplied inputs and cannot read local sessions")
    if not 1 <= args.max_age_seconds <= 86400 * 365:
        raise ValueError("Maximum age must be between 1 second and 365 days")
    thresholds = Thresholds(Decimal(args.warning_percent), Decimal(args.safety_margin_percent))
    max_age = timedelta(seconds=args.max_age_seconds)
    now = datetime.now(timezone.utc)
    providers = {}
    for name in ("claude", "codex"):
        path = getattr(args, f"{name}_input")
        time = getattr(args, f"{name}_observed_at")
        use_local = args.claude_local if name == "claude" else args.codex_local
        if time is not None and path is None:
            raise ValueError("An observation time requires a provider input")
        compare = args.claude_session if name == "claude" else args.codex_context
        capture = _capture(name, path, time, args.simulate, use_local, now, compare)
        entry = report(capture, now=now, max_age=max_age, thresholds=thresholds)
        if path is None and not use_local:
            entry["origin"] = "none"
        entry["on_path"] = None if args.simulate else shutil.which(name) is not None
        entry["protection"] = "disabled"
        entry["session_evidence"] = "id_match" if capture.session_match else "unverified"
        entry["account_verified"] = False
        entry["active_owner_verified"] = False
        if capture.surface:
            entry["reply_surface"] = capture.surface
        if capture.desktop_history:
            entry["experimental_desktop_history"] = capture.desktop_history
        if capture.workspace_match:
            entry["workspace_evidence"] = "imported_id_match"
        if hasattr(capture, "quota_plan"):
            entry["quota_plan_hint"] = capture.quota_plan
            entry["workspace_evidence"] = ("creator_only" if capture.workspace_key else "unverified")
        entry["protection_reason"] = "no_verified_session_binding"
        providers[name] = entry
    print(json.dumps({
        "schema_version": 1, "enforced": False, "max_age_seconds": args.max_age_seconds,
        "warning_percent": str(thresholds.warning_percent),
        "stop_percent": str(thresholds.stop_percent), "providers": providers,
    }, indent=2))
    return 0
