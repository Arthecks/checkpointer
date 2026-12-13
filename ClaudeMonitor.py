"""Opt-in terminal session paired with a new, read-only Checkpointer window."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent


def terminal():
    # Do not search the working directory or launch the Desktop GUI as a CLI.
    paths = [p for p in os.get_exec_path() if os.path.isabs(p)
             and Path(p).resolve() != Path.cwd().resolve()]
    found = shutil.which("claude", path=os.pathsep.join(paths))
    if found and (os.name != "nt" or Path(found).parent == Path.home()/".local"/"bin"):
        return Path(found)
    if os.name == "nt":
        candidates = list((Path.home()/".vscode/extensions").glob(
            "anthropic.claude-code-*-win32-x64/resources/native-binary/claude.exe"))
        if len(candidates) == 1:
            return candidates[0]
    return None


def arguments(client, session):
    # Claude runs statusLine through a shell. Limit interpolated values to plain paths.
    paths = [Path(sys.executable).as_posix(), Path(__file__).resolve().as_posix()]
    if not all(re.fullmatch(r"[\w .:/-]+", p) for p in paths):
        raise ValueError("Unsupported shell characters in the Python or checkout path")
    command = f'"{paths[0]}" -I -B "{paths[1]}" --status'
    settings = {"statusLine": {"type": "command", "command": command}}
    return [str(client), "--session-id", session, "--settings", json.dumps(settings)]


def status():
    from checkpointer_guard.ai.adapters.claude_local import publish
    from checkpointer_guard.ai.adapters.common import MAX_BYTES
    from checkpointer_guard.desktop.data import config_path

    try:
        limits = publish(sys.stdin.buffer.read(MAX_BYTES+1), config_path().with_name("claude-limits.json"))
        print("  ".join(label+" "+limits[key]["used_percentage"]+"%"
                        for key, label in (("five_hour", "5h"), ("seven_day", "7d")) if key in limits)
              or "Quota unavailable")
    except (ValueError, OSError, OverflowError, TypeError):
        print("Quota unavailable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client", type=Path, help="Absolute path to the Claude Code CLI")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--status", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--start", action="store_true", help="Start a new paired interactive session")
    args = parser.parse_args()
    if args.status:
        sys.path.insert(0, str(ROOT/"src"))
        status()
        return 0
    client = args.client or terminal()
    if (not client or not client.is_absolute() or not client.is_file()
            or (os.name == "nt" and client.suffix.lower() != ".exe")):
        parser.error("Specify the absolute Claude Code executable with --client.")
    session = str(uuid.uuid4())
    cmd = arguments(client, session)
    if not args.start:
        print("Detected:", client)
        print("Preview only. --start opens a new Claude Code session and Checkpointer.")
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("An interactive terminal is required. Piped prompts are not accepted.")
    env = dict(os.environ, CLAUDE_CODE_SESSION_ID=session)
    subprocess.Popen([sys.executable, "-I", "-B", str(ROOT/"Checkpointer.pyw")],
                     env=env, stdin=subprocess.DEVNULL)
    return subprocess.call(cmd)


if __name__ == "__main__":
    raise SystemExit(main())
