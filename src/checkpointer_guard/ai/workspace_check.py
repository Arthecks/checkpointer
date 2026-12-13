"""Explicit read-only identity check. Never a source of managed turn authority."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile

from .adapters import desktop_history, local
from .adapters.common import InputError, MAX_BYTES, decode, open_regular, session_id
from .models import valid_number
from .workspaces import claude_scope, codex_scope, codex_windows, creator, plan


def _rollout(thread):
    home = Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")
    if not home.is_absolute():
        raise InputError("unsafe_path")
    path, info = local._latest(home, datetime.now(timezone.utc), thread)
    with open_regular(path, expected=info) as stream:
        header = decode(stream.readline(MAX_BYTES + 1))
        meta = header["payload"]
        if (header["type"] != "session_meta" or meta["id"] != thread or meta["session_id"] != thread
                or meta.get("parent_thread_id") or meta.get("agent_id")):
            raise InputError("session_mismatch")
        row = decode(local._token_line(stream, info.st_size))
        if os.fstat(stream.fileno()).st_mtime_ns != info.st_mtime_ns:
            raise InputError("changing_rollout")
    return creator(meta), row["payload"]["rate_limits"]


async def _codex(proc, thread):
    sequence = 0

    def send(message):
        proc.stdin.write(json.dumps(message).encode()+b"\n")

    async def read(method, **params):
        nonlocal sequence
        sequence += 1
        send(dict(method=method, params=params, id=sequence))
        await proc.stdin.drain()
        for _ in range(64):
            event = decode(await proc.stdout.readline())
            if "id" in event:
                if (type(event["id"]) is not int or event["id"] != sequence or "method" in event
                        or "error" in event):
                    raise InputError("rpc_failure")
                return event["result"]
            if sequence > 2 and event.get("method", "").startswith(("account/", "accountSession/", "workspace/")):
                raise InputError("account_changed")
        raise InputError("event_limit")

    await read("initialize", clientInfo=dict(name="checkpointer", version="0.1"),
               capabilities=dict(experimentalApi=True))
    send(dict(method="initialized"))
    # Drain startup account notifications before taking the first baseline.
    await read("account/read", refreshToken=False)

    async def identity():
        account = await read("account/read", refreshToken=False)
        listing = await read("accountSession/list", refreshWorkspaceMetadata=False)
        return account, codex_scope(account, listing)

    account, scope = await identity()
    owner, recorded = _rollout(thread)
    info = (await read("thread/read", threadId=thread, includeTurns=False))["thread"]
    if (owner != scope.principal or info["id"] != thread or info["sessionId"] != thread
            or info["parentThreadId"] is not None or info.get("attachedToThreadId")
            or recorded.get("limit_id") != "codex" or plan(recorded.get("plan_type")) != scope.plan):
        raise InputError("workspace_mismatch")
    limits = await read("account/rateLimits/read", supportsLunaReserve=False,
                        excludeResetCreditDetails=True)
    windows = codex_windows(scope, account, limits)
    if (await identity())[1] != scope:
        raise InputError("account_changed")
    now = datetime.now(timezone.utc)
    current = local.read_codex(now)
    if (not current.session_match or not timedelta(0) <= now-current.observed_at < timedelta(minutes=5)
            or current.workspace_key != scope.principal or current.quota_plan != scope.plan):
        raise InputError("unverified_rollout")
    rows = [o for o in current.observations if o.signal.metric == "quota"]
    if len(rows) != 2:
        raise InputError("incomplete_rollout")
    for (value, reset), row, minutes in zip(windows, rows, (300, 10080)):
        if (not valid_number(value) or not 0 <= value <= 100 or type(reset) is not int
                or not 0 < reset-now.timestamp() <= minutes*60+60
                or row.signal.bucket != "codex" or not row.signal.window.endswith(f"/{minutes}m")
                or not row.resets_at or row.resets_at.timestamp() != reset):
            raise InputError("window_mismatch")
    return dict(workspace=scope.plan, creator_matches=True, selected_workspace_matches=True,
                quota_source="codex", resets_match=True, five_hour=str(windows[0][0]),
                seven_day=str(windows[1][0]), checked_at=now.isoformat(),
                thread_active_on_probe=info["status"]["type"] == "active")


async def _claude(proc):
    data = bytearray()
    while chunk := await proc.stdout.read(4096):
        data.extend(chunk)
        if len(data) > MAX_BYTES:
            raise InputError("oversized")
    status = decode(bytes(data))
    if await proc.wait() != 0:
        raise InputError("login_unavailable")
    scope = claude_scope(status)
    match = None
    try:
        path = desktop_history.location()
        if path is not None:
            local._plain(path.parent, True)
            with open_regular(path) as stream:
                raw = stream.read(MAX_BYTES+1)
            desktop_history.parse(raw)
            match = decode(raw)["samples"][-1]["org"] == status["orgId"]
    except (ValueError, OSError, OverflowError):
        pass
    return dict(subscription=scope.plan, first_party_login=True,
                desktop_history_org_matches=match, quota_source="unverified")


async def check(provider, executable, cwd):
    if (not executable.is_absolute() or not executable.is_file()
            or os.name == "nt" and executable.suffix.lower() != ".exe"):
        raise InputError("invalid_executable")
    env = {k: v for k, v in os.environ.items() if k.upper() in (
        "WINDIR", "SYSTEMROOT", "PATH", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)",
        "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
        "TEMP", "TMP")}
    env.update(RUST_LOG="off", CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
    if provider == "codex":
        thread = session_id(os.environ.get("CODEX_THREAD_ID"))
        if os.environ.get("CODEX_SESSION_ID", thread) != thread:
            raise InputError("session_mismatch")
        args = ["app-server", "--stdio", "-c", "analytics.enabled=false"]
    else:
        if any(k.startswith("ANTHROPIC_") or k.startswith("CLAUDE_CODE_USE_") for k in os.environ):
            raise InputError("ambiguous_provider")
        args = ["auth", "status", "--json"]
    proc = await asyncio.create_subprocess_exec(
        str(executable), *args, env=env, cwd=cwd, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=MAX_BYTES)
    try:
        action = _codex(proc, thread) if provider == "codex" else _claude(proc)
        return await asyncio.wait_for(action, 20)
    finally:
        proc.stdin.close()
        await asyncio.wait_for(proc.wait(), 5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=("codex", "claude"))
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory() as cwd:
            result = asyncio.run(check(args.provider, args.executable, cwd))
    except InputError as exc:
        result = dict(issue=str(exc))
    except (OSError, ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError,
            EOFError, asyncio.TimeoutError):
        result = dict(issue="unavailable")
    print(json.dumps(dict(provider=args.provider, managed_authority=False, **result)))
    return int("issue" in result)


if __name__ == "__main__":
    raise SystemExit(main())
