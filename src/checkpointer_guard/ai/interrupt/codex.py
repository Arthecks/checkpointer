"""Codex App Server v2 specimens for one isolated mock connection per turn."""


def supports(target, boundary):
    return target.surface == "app-server-v2" and boundary is None


def request(target):
    return {"method": "turn/interrupt", "id": 1,
            "params": {"threadId": target.session, "turnId": target.turn}}


def outcome(target, event):
    if "id" in event:
        if type(event["id"]) is not int or event["id"] != 1:
            return None
        if event.get("result") == {} and "error" not in event and "method" not in event:
            return "acknowledged"
        return "unconfirmed"
    params = event.get("params")
    if event.get("method") != "turn/completed" or not isinstance(params, dict):
        return None
    turn = params.get("turn")
    if (params.get("threadId") != target.session or not isinstance(turn, dict)
            or turn.get("id") != target.turn):
        return None
    status = turn.get("status")
    return status if status in ("completed", "failed", "interrupted") else "unconfirmed"
