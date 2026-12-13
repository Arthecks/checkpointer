"""One new root turn per private pipe. No attach, resume or approval handlers."""
from pathlib import Path
from uuid import uuid4

from ..adapters.common import session_id
from ..interrupt import claude, codex


class Claude:
    provider = "claude"
    surface = "python-sdk-stream"

    def __init__(self, cwd):
        self.cwd = cwd
        self.session, self.turn, self.request = (str(uuid4()) for _ in range(3))
        self.started = self.initialized = False
        self.version = None

    def arguments(self):
        return ["-p", "--verbose", "--input-format", "stream-json", "--output-format",
                "stream-json", "--session-id", self.session, "--no-session-persistence",
                "--replay-user-messages", "--tools", "", "--strict-mcp-config",
                "--setting-sources", "", "--disable-slash-commands"]

    def begin(self, prompt, send):
        send(dict(type="user", uuid=self.turn, session_id=self.session,
                  parent_tool_use_id=None, message=dict(role="user", content=prompt)))

    def interrupt(self):
        # Wire form of ClaudeSDKClient.interrupt() on this exclusive stream.
        return dict(type="control_request", request_id=self.request,
                    request=dict(subtype="interrupt"))

    def receive(self, event, send):
        kind = event.get("type")
        if kind == "control_response":
            result = event["response"]
            if (result.get("request_id") == self.request and result.get("subtype") == "success"
                    and "error" not in result):
                return "acknowledged"
            return "invalid"
        if (event.get("session_id") != self.session or event.get("parent_tool_use_id") is not None
                or event.get("agent_id") or event.get("parent_session_id")
                or event.get("sessionId", self.session) != self.session
                or event.get("user_message_uuid", self.turn) != self.turn
                or event.get("user_message_uuids", [self.turn]) != [self.turn]):
            return "invalid"
        if kind == "command_lifecycle":
            if event.get("command_uuid") != self.turn:
                return "invalid"
            if event.get("state") == "queued" and not self.started:
                return None
            if event.get("state") != "started" or self.started:
                return "invalid"
            self.started = True
        elif kind == "system" and event.get("subtype") == "init":
            self.version = event.get("claude_code_version")
            if (self.initialized or self.version != "2.1.330"
                    or Path(event["cwd"]) != self.cwd):
                return "invalid"
            self.initialized = True
        elif kind == "result":
            if (event.get("user_message_uuid") != self.turn
                    or event.get("user_message_uuids") != [self.turn]):
                return "invalid"
            return claude.outcome(self, event)
        elif kind == "user":
            return None if event.get("uuid") == self.turn else "other_user"
        elif kind == "system" and event.get("subtype") in ("ui_invalidate", "status"):
            return None
        elif kind == "rate_limit_event":
            return "quota_update"
        elif kind in ("assistant", "stream_event"):
            return None
        else:
            return "invalid"
        if self.initialized and self.started:
            return "active"


class Codex:
    provider = "codex"
    surface = "app-server-v2"

    def __init__(self, cwd):
        self.cwd = cwd
        self.version = self.session = self.turn = None
        self.thread_seen = self.turn_seen = False
        self.expected = 10

    def arguments(self):
        return ["app-server", "--stdio"]

    def begin(self, prompt, send):
        self.prompt = prompt
        send(dict(method="initialize", id=10, params=dict(
            clientInfo=dict(name="checkpointer", version="0.1"))))

    def interrupt(self):
        return codex.request(self)

    def _reply(self, event, send):
        key = event["id"]
        if type(key) is not int or "method" in event or "error" in event:
            return "invalid"
        if key == 1:
            return codex.outcome(self, event)
        if key != self.expected:
            return "invalid"
        result = event["result"]
        self.expected += 1
        if key == 10:
            agent = result["userAgent"].split()[0]
            if not agent.startswith("checkpointer/"):
                return "invalid"
            self.version = agent.removeprefix("checkpointer/")
            if self.version != "0.177.1":
                return "invalid"
            send(dict(method="initialized"))
            send(dict(method="thread/start", id=11, params=dict(
                ephemeral=True, approvalPolicy="never", sandbox="read-only", cwd=str(self.cwd))))
        elif key == 11:
            thread = result["thread"]
            self.session = session_id(thread["id"])
            if not self._root(thread):
                return "invalid"
            send(dict(method="turn/start", id=12, params=dict(
                threadId=self.session, input=[dict(type="text", text=self.prompt)])))
            self.prompt = None
        elif key == 12:
            turn = result["turn"]
            self.turn = session_id(turn["id"])
            if turn.get("status") != "inProgress":
                return "invalid"
        else:
            return "invalid"

    def _root(self, thread):
        return (thread["id"] == thread["sessionId"] == self.session
                and thread["parentThreadId"] is None and thread.get("forkedFromId") is None
                and thread.get("attachedToThreadId") is None and thread["ephemeral"] is True
                and not isinstance(thread.get("source"), dict) and not thread.get("agentRole")
                and thread["cliVersion"] == self.version and Path(thread["cwd"]) == self.cwd)

    def receive(self, event, send):
        if event.get("jsonrpc", "2.0") != "2.0":
            return "invalid"
        if "id" in event:
            return self._reply(event, send)
        method, params = event["method"], event["params"]
        if (not isinstance(params, dict)
                or "threadId" in params and params["threadId"] != self.session
                or "turnId" in params and params["turnId"] != self.turn):
            return "invalid"
        if method == "thread/started":
            if self.thread_seen or not self._root(params["thread"]):
                return "invalid"
            self.thread_seen = True
        elif method == "turn/started":
            turn = params["turn"]
            if (not self.thread_seen or self.turn_seen or not self.turn
                    or params["threadId"] != self.session or turn["id"] != self.turn
                    or turn["status"] != "inProgress"):
                return "invalid"
            self.turn_seen = True
            return "active"
        elif method == "turn/completed":
            return codex.outcome(self, event) or "invalid"
        elif method == "thread/status/changed" and self.turn_seen:
            if params["status"]["type"] != "active":
                return "inactive"
        elif method == "account/rateLimits/updated":
            return "quota_update"
        elif (method in ("error", "thread/closed", "thread/archived")
              or method.startswith(("account/", "accountSession/", "workspace/"))):
            return "invalid"
