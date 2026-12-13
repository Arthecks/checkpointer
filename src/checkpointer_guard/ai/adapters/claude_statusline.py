"""Claude Code status line command: record the quota bridge, then print one short line.

Claude Code passes its status JSON on stdin. The windows are stored exactly like the
silent ``claude_local`` sidecar does. Output never contains paths, account or session
details. Any failure still prints the product name so the status line stays tidy.
"""
from decimal import Decimal, InvalidOperation
import sys

from .claude_local import MAX_BYTES, publish

LABELS = (("five_hour", "5h"), ("seven_day", "7d"))


def line(limits):
    parts = ["Checkpointer"]
    for window, label in LABELS:
        row = (limits or {}).get(window)
        try:
            value = Decimal(row["used_percentage"])
        except (TypeError, KeyError, InvalidOperation):
            continue
        if value.is_finite():
            parts.append(f"{label} {value:.0f}%")
    return " · ".join(parts)


def main():
    from ...desktop.data import config_path
    limits = {}
    try:
        limits = publish(sys.stdin.buffer.read(MAX_BYTES + 1), config_path().with_name("claude-limits.json"))
    except (ValueError, OSError, OverflowError, TypeError):
        pass
    sys.stdout.buffer.write(line(limits).encode("utf-8") + b"\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
