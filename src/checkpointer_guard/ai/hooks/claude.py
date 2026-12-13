"""Claude Code command hook contract for the observed binary versions."""

VERSIONS = frozenset({"2.1.330", "2.1.345"})


def matches_turn(event, expected):
    # No documented turn_id on this surface. Do not accept a Codex event.
    return expected is None and "turn_id" not in event and "model" not in event


def refusal():
    return {
        "decision": "block",
        "reason": "Checkpointer reached the local quota threshold.",
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "suppressOriginalPrompt": True,
        },
    }


def command(executable, args):
    return {"type": "command", "command": executable, "args": args, "timeout": 3}
