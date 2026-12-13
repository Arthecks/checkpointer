import argparse
import json
from pathlib import Path
from decimal import Decimal, InvalidOperation
from .ai import Thresholds, assess_budget
from .ai import status
from .ai.hooks import cli as hooks_cli
from .ai.interrupt import cli as interrupt_cli
from .core import snapshot, scan_frames

def main(argv=None):
    p = argparse.ArgumentParser(prog="checkpointer")
    sub = p.add_subparsers(dest="command", required=True)
    ai = sub.add_parser("ai-check", help="Evaluate manually supplied usage and limit")
    ai.add_argument("--used", required=True)
    ai.add_argument("--limit", required=True)
    ai.add_argument("--warning-percent", default="80",
                    help="Warn at this percentage of the original limit (default 80)")
    ai.add_argument("--safety-margin-percent", default="0",
                    help="Reserve this percentage of the original limit (default 0)")
    status.add_arguments(sub.add_parser("ai-status", help="Report read-only Claude and Codex usage"))
    hooks_cli.add_commands(sub)
    interrupt_cli.add_arguments(sub.add_parser(
        "interrupt-check", help="Preview a simulated interruption without contacting any client"))
    from .render import cli as render_cli
    render_cli.add_commands(sub)
    cp = sub.add_parser("snapshot", help="Copy a saved project file without overwriting")
    cp.add_argument("source", type=Path)
    cp.add_argument("destination", type=Path)
    fr = sub.add_parser("render-scan", help="Find missing and empty numbered frames")
    fr.add_argument("folder", type=Path)
    fr.add_argument("--start", type=int, required=True)
    fr.add_argument("--end", type=int, required=True)
    fr.add_argument("--pattern", default="{frame:04d}.png")
    args = p.parse_args(argv)
    try:
        if getattr(args, "render_command", False):
            return render_cli.show(args)
        if args.command == "interrupt-check":
            return interrupt_cli.show(args)
        if args.command in ("hook-check", "hook-config"):
            return hooks_cli.show(args)
        if args.command == "ai-status":
            return status.show(args)
        if args.command == "ai-check":
            thresholds = Thresholds(Decimal(args.warning_percent),
                                    Decimal(args.safety_margin_percent))
            state = assess_budget(Decimal(args.used), Decimal(args.limit), thresholds)
            print(json.dumps({"state": state, "source": "manual", "enforced": False}))
            return 2 if state == "stop" else 0
        if args.command == "snapshot":
            print(snapshot(args.source, args.destination))
        else:
            result = scan_frames(args.folder, args.start, args.end, args.pattern)
            print(json.dumps(result))
            return 2 if result["missing"] or result["empty"] else 0
    except InvalidOperation:
        p.exit(1, "checkpointer: Invalid decimal input\n")
    except (OSError, ValueError, KeyError, IndexError) as exc:
        p.exit(1, f"checkpointer: {exc}\n")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
