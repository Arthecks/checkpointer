"""Claude Agent SDK and PostToolBatch contracts, represented only in memory."""


def supports(target, boundary):
    if target.surface == "python-sdk-stream":
        return boundary is None
    return (target.surface == "post-tool-batch" and isinstance(boundary, dict)
            and boundary.get("hook_event_name") == "PostToolBatch"
            and boundary.get("session_id") == target.session
            and "agent_id" not in boundary and "agent_type" not in boundary)


def request(target):
    if target.surface == "post-tool-batch":
        return {"continue": False, "stopReason": "Local quota ceiling reached."}
    # The SDK method takes no process, session or turn argument.
    return "interrupt()"


def outcome(target, event):
    # Only valid on the one exclusive stream that owns this turn.
    if event.get("type") != "result" or event.get("session_id") != target.session:
        return None
    reason = event.get("terminal_reason")
    if reason in ("aborted_streaming", "aborted_tools"):
        return "interrupted"
    if reason == "completed":
        return "completed"
    return "unconfirmed"
