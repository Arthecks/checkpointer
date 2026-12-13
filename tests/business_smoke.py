"""Manual Windows check of one ephemeral Codex Business shell turn. No inference."""
import argparse
import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import tempfile
from time import monotonic

from checkpointer_guard.ai.adapters.common import MAX_BYTES, decode, session_id
from checkpointer_guard.ai.managed import Protection, WorkspaceAuthority, _Session
from checkpointer_guard.ai.managed.clients import Codex
from checkpointer_guard.ai.models import valid_number
from checkpointer_guard.ai.workspace_check import _rollout
from checkpointer_guard.ai.workspaces import codex_scope, codex_windows, plan
from checkpointer_guard.render.checkpoints import inspect

# thread/shellCommand runs outside the thread sandbox. Never interpolate input.
COMMAND = ("Set-Content -LiteralPath started.txt -Value ready; "
           "1..40 | ForEach-Object { Start-Sleep -Milliseconds 250; "
           "Add-Content -LiteralPath ticks.txt -Value tick }; "
           "Set-Content -LiteralPath completed.txt -Value done")
PAYLOAD = b"Disposable Checkpointer Business validation\n"


def require(condition):
    if not condition:
        raise ValueError("Verification failed")


class TrialClient(Codex):
    """Only the fresh session receives a turn. No access to a resume path."""

    def __init__(self, root):
        super().__init__(root)
        self.item = None
        self.stopped = False

    def begin(self, prompt, send):
        raise ValueError("No model prompts")

    def receive(self, event, send):
        method = event.get("method")
        if method == "item/completed":
            params = event["params"]
            item = params["item"]
            self.stopped = (params["threadId"] == self.session and params["turnId"] == self.turn
                            and item["id"] == self.item and item["type"] == "commandExecution"
                            and item["source"] == "userShell" and item["status"] == "failed"
                            and item["exitCode"] == -1)
        if method == "item/started":
            return "invalid"
        return super().receive(event, send)


class Trial:
    def __init__(self, proc, root, excluded, report):
        self.proc = proc
        self.client = TrialClient(root)
        self.excluded = excluded
        self.report = report
        self.sequence = 100
        self.booting = True
        self.initial_account = False
        self.new_thread = None
        self.started = None
        self.shell_sent = False

    def notify(self, message):
        method = message["method"]
        params = message.get("params", {})
        client = self.client
        if method.startswith(("account/", "accountSession/", "workspace/")):
            require(self.booting)
            if method == "account/updated":
                self.initial_account = True
        elif method == "thread/started":
            require(self.new_thread is None)
            self.new_thread = message
        elif method == "turn/started":
            require(self.shell_sent and self.started is None and params["threadId"] == client.session)
            self.started = message
            client.turn = session_id(params["turn"]["id"])
            require(params["turn"]["status"] == "inProgress")
        elif method == "item/started":
            item = params["item"]
            require(self.started and client.item is None and params["threadId"] == client.session
                    and params["turnId"] == client.turn and item["type"] == "commandExecution"
                    and item["source"] == "userShell" and item["status"] == "inProgress"
                    and Path(item["cwd"]) == client.cwd and item["id"])
            client.item = item["id"]
        elif method in ("turn/completed", "item/completed", "thread/closed", "error"):
            raise ValueError("Unexpected lifecycle change")

    async def receive(self):
        event = decode(await self.proc.stdout.readline())
        if "id" not in event:
            self.notify(event)
        return event

    async def rpc(self, method, **params):
        require(method in ("initialize", "account/read", "accountSession/list",
                           "account/rateLimits/read", "thread/read", "thread/start",
                           "thread/shellCommand"))
        if method in ("thread/read", "thread/shellCommand", "account/rateLimits/read"):
            require(self.client.session and params.get("threadId") == self.client.session != self.excluded)
        if method == "thread/shellCommand":
            require(not self.shell_sent and params["command"] == COMMAND)
            self.shell_sent = True
        self.sequence += 1
        self.proc.stdin.write(json.dumps(dict(method=method, params=params, id=self.sequence)).encode()+b"\n")
        await self.proc.stdin.drain()
        for _ in range(64):
            event = await self.receive()
            if "id" in event:
                require(event["id"] == self.sequence and "error" not in event and "method" not in event)
                return event["result"]
        raise ValueError("Event limit")

    async def identity(self):
        account = await self.rpc("account/read", refreshToken=False)
        listing = await self.rpc("accountSession/list", refreshWorkspaceMetadata=False)
        scope = codex_scope(account, listing)
        require(scope.plan == "business")
        return account, listing, scope

    async def check_thread(self, state):
        client = self.client
        thread = (await self.rpc("thread/read", threadId=client.session, includeTurns=False))["thread"]
        require(client._root(thread) and thread["status"]["type"] == state
                and thread["modelProvider"] == "openai")

    async def snapshot(self):
        account, listing, scope = await self.identity()
        require(scope == self.scope)
        observed = datetime.now(timezone.utc)
        quota = await self.rpc("account/rateLimits/read", threadId=self.client.session,
                               supportsLunaReserve=False, excludeResetCreditDetails=True)
        windows = codex_windows(scope, account, quota)
        require((await self.identity())[2] == scope)
        now = datetime.now(timezone.utc).timestamp()
        for (value, reset), minutes in zip(windows, (300, 10080)):
            require(valid_number(value) and 0 <= value <= 100 and type(reset) is int
                    and 0 < reset-now <= minutes*60+60)
        return windows, dict(observed=observed, account=account, sessions=listing, quota=quota)

    async def prepare(self, principal):
        self.report["stage"] = "initialize"
        info = await self.rpc("initialize", clientInfo=dict(name="checkpointer", version="0.1"),
                              capabilities=dict(experimentalApi=True))
        require(info["userAgent"].split()[0] == "checkpointer/0.177.1")
        self.proc.stdin.write(b'{"method":"initialized"}\n')
        await self.rpc("account/read", refreshToken=False)
        # Startup notifications can arrive on either side of the first RPC response.
        while not self.initial_account:
            require("id" not in await self.receive())
        self.booting = False
        self.report["stage"] = "business_identity"
        account, listing, self.scope = await self.identity()
        require(self.scope.principal == principal)
        self.authority = WorkspaceAuthority.codex(account, listing)
        self.report.update(business=True, principal_matches=True, stage="new_root")
        client = self.client
        client.version = "0.177.1"
        result = await self.rpc("thread/start", ephemeral=True, approvalPolicy="never",
                                sandbox="read-only", cwd=str(client.cwd), modelProvider="openai")
        thread = result["thread"]
        client.session = session_id(thread["id"])
        require(client.session != self.excluded and client._root(thread)
                and thread["status"]["type"] == "idle" and thread["modelProvider"] == "openai")
        while self.new_thread is None:
            require("id" not in await self.receive())
        require(client.receive(self.new_thread, None) is None and client.thread_seen)
        await self.check_thread("idle")
        self.report.update(isolated_root=True, stage="quota")
        self.baseline, _ = await self.snapshot()
        used = self.baseline[0][0]
        require(used > 0)
        self.ceiling = Decimal(used)-1 if used > 1 else Decimal(used)/2
        self.report.update(stage="ready", ceiling=str(self.ceiling),
                           five_hour=str(used), weekly=str(self.baseline[1][0]))

    async def exercise(self, backup):
        require(not self.shell_sent and self.report["stage"] == "ready")
        root = self.client.cwd
        source = root/"project.txt"
        with source.open("xb") as out:
            out.write(PAYLOAD)
        policy = Protection(source, backup, self.ceiling, enabled=True)
        session = _Session(self.client, self.proc, policy, self.authority, self.authority.account)
        self.report["stage"] = "shell_start"
        start = monotonic()
        try:
            reply = await self.rpc("thread/shellCommand", threadId=self.client.session,
                                   command=COMMAND, timeoutMs=14000)
            require(reply == {})
            while self.client.item is None:
                require("id" not in await self.receive())
            ticks = root/"ticks.txt"
            for _ in range(60):
                if ticks.exists() and ticks.stat().st_size:
                    break
                await asyncio.sleep(.05)
            require(ticks.stat().st_size and (root/"started.txt").is_file())
            self.report.update(stage="active_check", shell_running=True)
            await self.check_thread("active")
            windows, evidence = await self.snapshot()
            require(windows[0][0] > self.ceiling and all(
                first[1] == current[1] for first, current in zip(self.baseline, windows)))
            await self.check_thread("active")
            require(monotonic()-start < 8 and self.proc.returncode is None)
            self.report.update(stage="protection", five_hour=str(windows[0][0]),
                               weekly=str(windows[1][0]), stable_binding=True,
                               observed=evidence["observed"].astimezone().isoformat())
            await self.protect(session, evidence)
            result = session.result
            self.report.update(elapsed_ms=round((monotonic()-start)*1000),
                               outcome=result.outcome, submitted=result.submitted,
                               acknowledged=result.acknowledged, terminal_abort=result.terminal_abort,
                               manual_resume_required=result.manual_resume_required,
                               command_stopped=self.client.stopped)
            require(result.outcome == "interrupted" and result.manual_resume_required
                    and self.client.stopped and result.terminal_abort and result.acknowledged)
            self.report["stage"] = "verify_copy"
            folder = result.checkpoint
            require(inspect(folder) == "verified" and source.read_bytes() == PAYLOAD
                    and (folder/"project").read_bytes() == PAYLOAD
                    and (folder/"sha256").read_text() == hashlib.sha256(PAYLOAD).hexdigest())
            self.report.update(verified=True, stage="observe_idle")
            await self.check_thread("idle")
            stopped = ticks.stat().st_size
            quiet = monotonic()
            await asyncio.sleep(max(3, 12-(quiet-start)))
            await self.check_thread("idle")
            require(ticks.stat().st_size == stopped and not (root/"completed.txt").exists()
                    and self.proc.returncode is None)
            self.report.update(stage="passed", idle=True, unchanged_ticks=True,
                               quiet_ms=round((monotonic()-quiet)*1000))
        finally:
            self.authority.revoke()
            # Let the fixed command's own timeout elapse if the check was inconclusive.
            if self.shell_sent and not self.report.get("idle"):
                await asyncio.sleep(max(0, 15-(monotonic()-start)))

    async def protect(self, session, evidence):
        session.reader = asyncio.create_task(session.monitor())
        try:
            session.accept(self.started)
            await asyncio.wait_for(self.authority.ready.wait(), 1)
            owner = self.authority.target
            require(owner is not None and owner.pid == self.proc.pid and self.proc.returncode is None
                    and owner.session == self.started["params"]["threadId"] != self.excluded
                    and owner.turn == self.started["params"]["turn"]["id"] and self.client.item)
            require(self.authority.publish(owner, **evidence))
            await asyncio.wait_for(session.reader, 12)
            require(not session.invalid)
        finally:
            session.finished = True
            if session.deadline:
                session.deadline.cancel()
            for task in (session.reader, session.watcher):
                if task:
                    if not task.done():
                        task.cancel()
                    await asyncio.gather(task, return_exceptions=True)


async def run(executable, live, report):
    require(os.name == "nt" and executable.is_absolute() and executable.name.lower() == "codex.exe")
    excluded = session_id(os.environ.get("CODEX_THREAD_ID"))
    require(os.environ.get("CODEX_SESSION_ID", excluded) == excluded)
    principal, rates = _rollout(excluded)
    require(plan(rates.get("plan_type")) == "business" and rates.get("limit_id") == "codex")
    env = {k: v for k, v in os.environ.items() if k.upper() in (
        "WINDIR", "SYSTEMROOT", "PATH", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "CODEX_HOME", "TEMP", "TMP")}
    env["RUST_LOG"] = "off"
    with tempfile.TemporaryDirectory(prefix="cp-business-") as path:
        root = Path(path).resolve()
        proc = await asyncio.create_subprocess_exec(
            str(executable), "app-server", "--stdio", "-c", "analytics.enabled=false",
            cwd=root, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=MAX_BYTES)
        try:
            trial = Trial(proc, root, excluded, report)
            await asyncio.wait_for(trial.prepare(principal), 30)
            if live:
                backup = Path(__file__).resolve().parents[1]/"build"/"phase-9.5"
                await asyncio.wait_for(trial.exercise(backup), 35)
        finally:
            proc.stdin.close()
            report["client_exited"] = await asyncio.wait_for(proc.wait(), 8) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("--run-business", action="store_true", help="Run one fixed local shell turn")
    args = parser.parse_args()
    report = {"stage": "preflight"}
    try:
        asyncio.run(run(args.executable, args.run_business, report))
        require(report["client_exited"])
    except Exception as exc:
        report["failure"] = type(exc).__name__
        import traceback
        report["lines"] = [frame.lineno for frame in traceback.extract_tb(exc.__traceback__)
                           if frame.filename == __file__]
    print(json.dumps(report))
    raise SystemExit(int("failure" in report))
