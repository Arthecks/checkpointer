"""Codex CLI command hook contract for the observed binary version."""

import re

VERSIONS = frozenset({"0.177.1"})


def matches_turn(event, expected):
    return (isinstance(expected, str) and bool(expected.strip())
            and event.get("turn_id") == expected)


def refusal():
    return {"decision": "block", "reason": "Checkpointer reached the local quota threshold."}


def command(executable, args):
    # Codex accepts a command string. Reject shell expansion in executable paths.
    if not re.fullmatch(r"[\w .:/\\-]+", executable):
        raise ValueError("Unsupported executable path")
    return {"type": "command", "command": " ".join([f'"{executable}"', *args]), "timeout": 3}
