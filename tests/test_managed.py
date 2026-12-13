"""Managed client lifecycle with private in-memory pipes and disposable saved files."""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from checkpointer_guard.ai import managed
from checkpointer_guard.ai.models import Observation, Signal
from checkpointer_guard.ai.protection import OwnedLimits
from checkpointer_guard.render.checkpoints import inspect

SESSION = "00000000-1234-4567-abcd-000000000001"
TURN = "00000000-1234-4567-abcd-000000000002"


class Authority:
    account = "fixture"

    def __init__(self, change=None):
        self.changed = asyncio.Event()
        self.reading = None
        self.reads = 0
        self.change = change

    def read_owned(self, target):
        self.reads += 1
        if self.reading is None:
            now = datetime.now(timezone.utc)

            def sample(name, percent):
                signal = Signal(target.provider, "account", "owned-connection", "quota", "%", name)
                return Observation(signal, percent, now, now + timedelta(minutes=35))
            self.reading = OwnedLimits(target, now, sample("five_hour", 0),
                                       sample("seven_day", Decimal("74.5")))
        if self.change:
            return self.change(self.reading, self.reads)
        return self.reading


class Peer:
    pid = 391
    returncode = None
    closed = False

    def __init__(self, root, provider):
        self.root, self.provider = root, provider
        self.stdin = self
        self.stdout = asyncio.StreamReader()
        self.sent = []
        self.activated = asyncio.Event()
        self.ending = "normal"
        self.version = "2.1.330"
        self.wrong_turn = False

    def emit(self, **data):
        self.stdout.feed_data(json.dumps(data).encode()+b"\n")

    def write(self, raw):
        msg = json.loads(raw)
        self.sent.append(msg)
        if msg.get("type") == "user":
            self.session, self.turn = msg["session_id"], msg["uuid"]
            self.emit(type="command_lifecycle", session_id=self.session, state="started",
                      command_uuid=TURN if self.wrong_turn else self.turn)
            self.emit(type="system", subtype="init", session_id=self.session,
                      claude_code_version=self.version, cwd=str(self.root))
            self.activated.set()
        elif msg.get("id") == 10:
            self.emit(id=10, result=dict(userAgent="checkpointer/0.177.1"))
        elif msg.get("method") == "initialized":
            return
        elif msg.get("id") == 11:
            thread = dict(id=SESSION, sessionId=SESSION, parentThreadId=None, ephemeral=True,
                          cwd=str(self.root), cliVersion="0.177.1")
            self.emit(id=11, result=dict(thread=thread))
            self.emit(method="thread/started", params=dict(thread=thread))
        elif msg.get("id") == 12:
            turn = dict(id=TURN, status="inProgress")
            self.emit(id=12, result=dict(turn=turn))
            self.emit(method="turn/started", params=dict(threadId=SESSION, turn={
                **turn, "id": SESSION if self.wrong_turn else TURN}))
            self.activated.set()
        else:
            copies = list(self.root.glob("backups/*/milestone-*"))
            self.verified_before_write = len(copies) == 1 and inspect(copies[0]) == "verified"
            if self.provider == "claude":
                ack = dict(type="control_response", response=dict(
                    request_id=msg["request_id"], subtype="success"))
            else:
                ack = dict(id=1, result={})
            if self.ending == "reverse":
                self.finish(abort=True)
            if self.ending != "no_ack":
                self.emit(**ack)
            if self.ending == "silent":
                return
            if self.ending not in ("reverse", "no_terminal"):
                self.finish(abort=True)
            self.stdout.feed_eof()

    def finish(self, abort=False):
        if self.provider == "claude":
            self.emit(type="result", session_id=self.session, user_message_uuid=self.turn,
                      user_message_uuids=[self.turn],
                      terminal_reason="aborted_tools" if abort else "completed")
        else:
            self.emit(method="turn/completed", params=dict(
                threadId=SESSION, turn=dict(id=SESSION if self.ending == "wrong" else TURN,
                                            status="interrupted" if abort else "completed")))

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed

    async def wait(self):
        self.returncode = 0


class ManagedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root/"source"
        self.source.write_bytes(b"preserve me")
        self.policy = managed.Protection(self.source, self.root/"backups", Decimal("74.5"))
        self.enabled = replace(self.policy, enabled=True)

    async def launch(self, peer, authority, policy):
        with patch.object(asyncio, "create_subprocess_exec", return_value=peer) as start:
            result = await asyncio.wait_for(managed.run(
                peer.provider, Path(sys.executable), "private", cwd=self.root,
                env={"HOME": str(self.root)}, policy=policy, authority=authority,
                approve_request=True), 4)
            start.assert_awaited_once()
        self.assertTrue(peer.closed)
        self.assertNotIn("private", repr(result))
        self.assertNotIn(str(self.root), repr(result))
        return result

    async def observe(self, peer, authority, policy):
        task = asyncio.create_task(self.launch(peer, authority, policy))
        await asyncio.wait_for(peer.activated.wait(), 2)
        await asyncio.sleep(0.02)
        if not peer.stdout.at_eof():
            peer.finish()
        result = await task
        self.assertFalse(result.submitted)
        self.assertIsNone(result.checkpoint)
        self.assertFalse(self.policy.destination.exists())
        return result

    async def test_request_approval_separate_from_protection(self):
        with patch.object(asyncio, "create_subprocess_exec") as start:
            with self.assertRaises(PermissionError):
                await managed.run("codex", Path(sys.executable), "private", cwd=self.root,
                                  env={}, policy=self.enabled)
            start.assert_not_called()
        for value in (True, 0, -1, 101, Decimal("NaN"), 74.5):
            with self.assertRaises(ValueError):
                replace(self.policy, ceiling=value)

    async def test_default_off_and_missing_authority(self):
        authority = Authority()
        for provider in ("claude", "codex"):
            result = await self.observe(Peer(self.root, provider), authority, self.policy)
            self.assertEqual(result.protection, "disabled")
            result = await self.observe(Peer(self.root, provider), None, self.enabled)
            self.assertEqual(result.protection, "unverified")
        self.assertEqual(authority.reads, 0)

    async def test_claude_exact_boundary_and_abort(self):
        peer = Peer(self.root, "claude")
        result = await self.launch(peer, Authority(), self.enabled)
        self.assertTrue(peer.verified_before_write)
        self.assertEqual(result.outcome, "interrupted")
        self.assertEqual([msg["type"] for msg in peer.sent], ["user", "control_request"])
        self.assertEqual(peer.sent[-1]["request"], {"subtype": "interrupt"})
        self.assertEqual((result.checkpoint/"project").read_bytes(), self.source.read_bytes())

    async def test_codex_update_crossing_in_short_window_and_reversed_ack(self):
        peer = Peer(self.root, "codex")
        peer.ending = "reverse"
        authority = Authority()
        policy = replace(self.enabled, ceiling=75)
        task = asyncio.create_task(self.launch(peer, authority, policy))
        await peer.activated.wait()
        await asyncio.sleep(.02)
        self.assertEqual(authority.reads, 1)
        self.assertFalse(policy.destination.exists())
        data = authority.reading
        now = datetime.now(timezone.utc)
        authority.reading = OwnedLimits(data.owner, now,
            replace(data.five_hour, observed_at=now, value=75), replace(data.seven_day, observed_at=now))
        authority.changed.set()
        result = await task
        self.assertEqual(result.outcome, "interrupted")
        self.assertTrue(peer.verified_before_write)
        self.assertEqual(peer.sent[-1], dict(method="turn/interrupt", id=1,
                                              params=dict(threadId=SESSION, turnId=TURN)))
        self.assertEqual(len(peer.sent), 5)

    async def test_wrong_version_or_started_operation_never_arms(self):
        for provider, wrong in (("claude", True), ("codex", True), ("claude", False)):
            peer = Peer(self.root, provider)
            peer.wrong_turn = wrong
            if not wrong:
                peer.version = "2.9.999"
            authority = Authority()
            await self.observe(peer, authority, self.enabled)
            self.assertEqual(authority.reads, 0)

    async def test_other_process_account_and_turn_are_inert(self):
        for change in (dict(pid=392), dict(account="other"), dict(session="wrong"),
                       dict(turn="other"), dict(instance=object()), dict(provider="claude")):
            with self.subTest(change=change):
                def wrong(data, count):
                    return replace(data, owner=replace(data.owner, **change))
                await self.observe(Peer(self.root, "codex"), Authority(wrong), self.enabled)

    async def test_stale_partial_invalid_and_untrusted_windows(self):
        for case in ("stale", "future", "reset", "missing", "long", "origin", "bool", "mixed"):
            def invalid(data, count):
                item = data.five_hour
                if case in ("stale", "future"):
                    when = data.observed + timedelta(seconds=-300 if case == "stale" else 30)
                    return OwnedLimits(data.owner, when, replace(item, observed_at=when),
                                       replace(data.seven_day, observed_at=when))
                changes = {"reset": dict(resets_at=data.observed), "missing": dict(resets_at=None),
                           "long": dict(resets_at=data.observed+timedelta(hours=6)),
                           "origin": dict(signal=replace(item.signal, source="local/statusline")),
                           "bool": dict(value=True), "mixed": dict(observed_at=None)}
                return replace(data, five_hour=replace(item, **changes[case]))
            with self.subTest(case=case):
                await self.observe(Peer(self.root, "claude"), Authority(invalid), self.enabled)

    async def test_changed_evidence_after_save_no_second_attempt(self):
        def change(data, count):
            return data if count == 1 else replace(data, seven_day=replace(data.seven_day, value=100))
        authority = Authority(change)
        peer = Peer(self.root, "claude")
        task = asyncio.create_task(self.launch(peer, authority, self.enabled))
        await peer.activated.wait()
        for _ in range(100):
            if authority.reads == 2:
                break
            await asyncio.sleep(.01)
        self.assertEqual(authority.reads, 2)
        authority.changed.set()
        peer.finish()
        result = await task
        self.assertEqual(result.protection, "withheld")
        self.assertEqual(inspect(result.checkpoint), "verified")
        self.assertFalse(result.submitted)
        self.assertEqual(len(peer.sent), 1)

    async def test_finish_or_revoke_during_checkpoint_wins(self):
        for action in ("finish", "account", "update", "pid"):
            with self.subTest(action=action):
                peer = Peer(self.root, "codex")
                authority = Authority()
                loop = asyncio.get_running_loop()
                save = managed._save

                def during(policy):
                    if action == "finish":
                        loop.call_soon_threadsafe(peer.finish)
                    elif action == "account":
                        loop.call_soon_threadsafe(peer.emit_account_change)
                    elif action == "update":
                        loop.call_soon_threadsafe(authority.changed.set)
                    else:
                        loop.call_soon_threadsafe(setattr, peer, "pid", 392)
                    return save(policy)

                peer.emit_account_change = lambda: peer.emit(method="account/updated", params={})
                with patch.object(managed, "_save", during):
                    task = asyncio.create_task(self.launch(peer, authority, self.enabled))
                    await peer.activated.wait()
                    await asyncio.sleep(.05)
                    if action != "finish":
                        peer.finish()
                    result = await task
                self.assertFalse(result.submitted)
                self.assertEqual(inspect(result.checkpoint), "verified")
                self.assertEqual(len(peer.sent), 4)

    async def test_corrupt_or_failed_save_never_dispatches(self):
        for failure in ("disk", "corrupt"):
            peer = Peer(self.root, "claude")
            failure_patch = (patch.object(managed.Manager, "save", side_effect=OSError)
                             if failure == "disk" else patch.object(managed, "inspect", return_value="corrupt"))
            with failure_patch:
                task = asyncio.create_task(self.launch(peer, Authority(), self.enabled))
                await peer.activated.wait()
                await asyncio.sleep(.05)
                peer.finish()
                result = await task
            self.assertEqual(result.protection, "checkpoint_failed")
            self.assertFalse(result.submitted)
            self.assertEqual(len(peer.sent), 1)

    async def test_incomplete_confirmation_never_retries(self):
        for ending in ("no_ack", "no_terminal", "wrong"):
            peer = Peer(self.root, "codex")
            peer.ending = ending
            result = await self.launch(peer, Authority(), self.enabled)
            self.assertTrue(result.submitted)
            self.assertEqual(result.outcome, "unconfirmed")
            self.assertEqual(result.protection, "unconfirmed")
            self.assertEqual(len(peer.sent), 5)

    async def test_ack_without_terminal_times_out_without_a_retry(self):
        peer = Peer(self.root, "claude")
        peer.ending = "silent"
        result = await self.launch(peer, Authority(), self.enabled)
        self.assertTrue(result.acknowledged)
        self.assertFalse(result.terminal_abort)
        self.assertEqual(result.outcome, "unconfirmed")
        self.assertEqual(len(peer.sent), 2)

    async def test_same_timestamp_conflict_is_not_a_threshold_crossing(self):
        peer, authority = Peer(self.root, "codex"), Authority()
        task = asyncio.create_task(self.launch(peer, authority, replace(self.enabled, ceiling=80)))
        await peer.activated.wait()
        await asyncio.sleep(.02)
        data = authority.reading
        authority.reading = replace(data, five_hour=replace(data.five_hour, value=88))
        authority.changed.set()
        await asyncio.sleep(.02)
        peer.finish()
        result = await task
        self.assertEqual(result.protection, "withheld")
        self.assertFalse(result.submitted)
        self.assertFalse(self.policy.destination.exists())

    async def test_late_checkpoint_or_modified_source_suppresses_request(self):
        for scenario in ("late", "source"):
            peer = Peer(self.root, "codex")
            save = managed._save
            clock = [0]

            def changed(policy):
                saved = save(policy)
                if scenario == "source":
                    self.source.write_bytes(b"new edit")
                else:
                    clock[0] = 3
                return saved

            with patch.object(managed, "_save", changed), patch.object(
                    managed, "monotonic", side_effect=lambda: clock[0]):
                task = asyncio.create_task(self.launch(peer, Authority(), self.enabled))
                await peer.activated.wait()
                await asyncio.sleep(.05)
                peer.finish()
                result = await task
            self.assertEqual(result.protection, "withheld")
            self.assertEqual(inspect(result.checkpoint), "verified")
            self.assertFalse(result.submitted)
            self.assertEqual(len(peer.sent), 4)
