"""Render Guard CLI. No render launch or restart operations."""
import json
from pathlib import Path

from .checkpoints import Manager
from .discovery import discover
from .monitor import read
from .recovery import plan


def add_commands(sub):
    def command(name, help_text):
        parser = sub.add_parser(name, help=help_text)
        parser.set_defaults(render_command=True)
        return parser

    cp = command("checkpoint", "Copy a saved project into a managed store")
    cp.add_argument("source", type=Path)
    cp.add_argument("destination", type=Path)
    cp.add_argument("--keep", type=int, default=5)
    modes = cp.add_mutually_exclusive_group()
    modes.add_argument("--interval", type=int, metavar="SECONDS")
    modes.add_argument("--milestone", action="store_true")
    modes.add_argument("--audit", action="store_true")
    detect = command("blender-detect", "List executable candidates without launching them")
    detect.add_argument("--root", type=Path, action="append", default=[])
    status = command("render-status", "Summarize a local render event stream")
    status.add_argument("events", type=Path)
    recover = command("render-plan", "Preview recovery of a closed PNG sequence")
    recover.add_argument("folder", type=Path)
    recover.add_argument("events", type=Path)
    recover.add_argument("--fingerprint", help="Freshly computed settings and project hash")
    recover.add_argument("--stage", type=Path, help="Copy verified frames to a NEW directory")


def show(args):
    if args.command == "blender-detect":
        result = discover(args.root)
    elif args.command == "render-status":
        result = read(args.events)[0]
    elif args.command == "render-plan":
        result = plan(args.folder, args.events, args.fingerprint, args.stage)
    else:
        manager = Manager(args.source, args.destination, args.keep, audit_only=args.audit)
        if args.audit:
            result = manager.audit()
            print(json.dumps(result))
            return 0 if result and set(result.values()) == {"verified"} else 2
        if args.interval is not None:
            try:
                for checkpoint in manager.watch(args.interval):
                    print(checkpoint, flush=True)
            except KeyboardInterrupt:
                return 0
        result = str(manager.save(args.milestone))
    print(json.dumps(result))
    return 0
