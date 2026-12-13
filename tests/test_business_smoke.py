"""Offline protocol checks. No executable, account access or shell command."""
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from checkpointer_guard.ai.workspaces import codex_scope

if __package__:
    from .business_smoke import COMMAND, Trial
    from .test_workspaces import SESSION, TURN, codex
else:
    from business_smoke import COMMAND, Trial
    from test_workspaces import SESSION, TURN, codex


class Wire:
    def __init__(self, root):
        self.stdin = self
        self.stdout = asyncio.StreamReader()
        self.calls = []
        self.data = codex()
        self.thread = dict(id=SESSION, sessionId=SESSION, ephemeral=True, parentThreadId=None,
                           cwd=str(root), status={"type": "idle"}, modelProvider="openai",
                           cliVersion="0.177.1")
        self.late = True

    def feed(self, event):
        self.stdout.feed_data(json.dumps(event).encode()+b"\n")

    def write(self, data):
        req = json.loads(data)
        self.calls.append(req)
        method = req["method"]
        if method == "initialized":
            return
        account, sessions, limits = self.data
        thread = dict(thread=self.thread)
        result = {"initialize": dict(userAgent="checkpointer/0.177.1"),
                  "account/read": account, "accountSession/list": sessions,
                  "account/rateLimits/read": limits, "thread/start": thread,
                  "thread/read": thread, "thread/shellCommand": {}}[method]
        notice = None
        if method == "account/read" and len(self.calls) == 3:
            notice = dict(method="account/updated", params={})
        if method == "thread/start":
            notice = dict(method="thread/started", params=thread)
        if notice and not self.late:
            self.feed(notice)
        self.feed(dict(id=req["id"], result=result))
        if notice and self.late:
            asyncio.get_running_loop().call_soon(self.feed, notice)

    async def drain(self):
        pass


class BusinessTrial(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    async def prepare(self, *, late=True, excluded=TURN, data=None, principal=None):
        self.wire = Wire(self.root)
        self.wire.late = late
        if data:
            self.wire.data = data
        self.trial = Trial(self.wire, self.root, excluded, {})
        principal = principal or codex_scope(*self.wire.data[:2]).principal
        await asyncio.wait_for(self.trial.prepare(principal), 2)

    async def test_response_and_notification_in_either_order(self):
        for late in (True, False):
            await self.prepare(late=late)
            self.assertEqual(self.trial.report["stage"], "ready")
            self.assertEqual(self.trial.ceiling, 89)
            self.assertFalse(self.trial.shell_sent)
            limits = [c["params"] for c in self.wire.calls if c["method"] == "account/rateLimits/read"]
            self.assertEqual(limits, [dict(threadId=SESSION, supportsLunaReserve=False,
                                           excludeResetCreditDetails=True)])

    async def test_wrong_principal_or_plus_cannot_open_thread(self):
        for args in (dict(data=codex("plus", "personal")), dict(principal=b"elsewhere")):
            with self.assertRaises(ValueError):
                await self.prepare(**args)
            self.assertNotIn("thread/start", [c["method"] for c in self.wire.calls])

    async def test_excluded_development_id_never_addressed(self):
        with self.assertRaises(ValueError):
            await self.prepare(excluded=SESSION)
        self.assertFalse(any("threadId" in c.get("params", {}) for c in self.wire.calls))

    async def test_no_threshold_without_positive_five_hour_usage(self):
        data = codex()
        for bucket in (data[2]["rateLimits"], data[2]["rateLimitsByLimitId"]["codex"]):
            bucket["primary"]["usedPercent"] = 0
        with self.assertRaises(ValueError):
            await self.prepare(data=data)
        self.assertFalse(self.trial.shell_sent)

    async def test_account_change_and_duplicate_root_block_progress(self):
        await self.prepare()
        for method in ("account/updated", "accountSession/updated", "workspace/updated", "thread/started"):
            with self.assertRaises(ValueError):
                self.trial.notify(dict(method=method))
        self.assertFalse(self.trial.shell_sent)

    async def test_only_one_fixed_shell_turn_no_prompt_or_reattach(self):
        await self.prepare()
        before = len(self.wire.calls)
        for method, thread, command in (("turn/start", SESSION, COMMAND),
                                        ("thread/resume", SESSION, COMMAND),
                                        ("thread/shellCommand", TURN, COMMAND),
                                        ("thread/shellCommand", SESSION, "other")):
            with self.assertRaises(ValueError):
                await self.trial.rpc(method, threadId=thread, command=command)
        with self.assertRaises(ValueError):
            self.trial.client.begin("no", self.wire.write)
        await self.trial.rpc("thread/shellCommand", threadId=SESSION, command=COMMAND)
        with self.assertRaises(ValueError):
            await self.trial.rpc("thread/shellCommand", threadId=SESSION, command=COMMAND)
        self.assertEqual(len(self.wire.calls), before+1)

    async def test_unrelated_command_cannot_confirm_stop(self):
        await self.prepare()
        client = self.trial.client
        client.turn, client.item = TURN, "owned"
        item = dict(id="other", type="commandExecution", source="userShell", status="failed", exitCode=-1)
        event = dict(method="item/completed", params=dict(threadId=SESSION, turnId=TURN, item=item))
        client.receive(event, None)
        self.assertFalse(client.stopped)
        item["id"] = "owned"
        client.receive(event, None)
        self.assertTrue(client.stopped)
