"""Neutral command-hook entry point. Never emit decisions or model context."""

import sys

from ..adapters.common import MAX_BYTES
from .preview import inspect_event


def observe(argv, stream):
    # No CLI parser here. Usage errors must never become hook exit code 2.
    if len(argv) != 2:
        return 0
    try:
        inspect_event(argv[0], argv[1], stream.read(MAX_BYTES + 1))
    except (OSError, ValueError):
        pass
    # Even an apparently valid event has no trusted live quota binding.
    return 0


if __name__ == "__main__":
    raise SystemExit(observe(sys.argv[1:], sys.stdin.buffer))
