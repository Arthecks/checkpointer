"""Synthetic multi-workspace bindings, no live accounts or client calls."""
import asyncio
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from checkpointer_guard.ai import managed, workspace_check
from checkpointer_guard.ai.adapters import local
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.ai.interrupt.rehearsal import Target
from checkpointer_guard.ai.managed import WorkspaceAuthority
from checkpointer_guard.ai.workspaces import claude_scope, codex_scope, codex_windows
from checkpointer_guard.desktop.data import Settings
from checkpointer_guard.desktop.watch import Monitor

if __package__:
    from .test_managed import Peer, SESSION, TURN
else:
    from test_managed import Peer, SESSION, TURN


def codex(tier="team", workspace="org"):
    profile = dict(userId="private-user", account=dict(type="chatgpt", planType=tier),
                   workspaceRouting=dict(chatgptAccountId=workspace))
    spaces = [dict(accountId="org", kind="workspace"), dict(accountId="personal", kind="personal")]
    login = dict(sessionId="private-login", isActive=True, userId="private-user",
                 selectedWorkspaceAccountId=workspace, workspaces=spaces)
    sessions = dict(activeSessionId="private-login", sessions=[login])
    epoch = int(datetime.now(timezone.utc).timestamp())
    bucket = dict(limitId="codex", planType=tier,
                  primary=dict(usedPercent=90, windowDurationMins=300, resetsAt=epoch+600),
                  secondary=dict(usedPercent=12, windowDurationMins=10080, resetsAt=epoch+9999))
    limits = dict(accountId=workspace, ordinaryUsageAllowed=True,
                  rateLimits=bucket, rateLimitsByLimitId={"codex": deepcopy(bucket)})
    return profile, sessions, limits


def claude():
    now = datetime.now(timezone.utc)
    account = dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty",
                   email="private-email", orgId="private-org", subscriptionType="pro",
                   loginExpiresAt=(now+timedelta(days=1)).isoformat(), configDirectory="private-dir")
    limits = {k: dict(used_percentage=92, resets_at=int(now.timestamp())+60)
              for k in ("five_hour", "seven_day")}
    quota = dict(email="private-email", orgId="private-org", subscriptionType="pro", extraUsage=False,
                 session_id=SESSION, command_uuid=TURN, rate_limits=limits)
    return account, quota


def bind(auth, provider="codex"):
    target = Target(provider, "app-server-v2" if provider == "codex" else "python-sdk-stream",
                    auth.account, SESSION, TURN, 314)
    assert auth.read_owned(target) is None
    return target


def publish(auth, target, data, now=None):
    return auth.publish(target, observed=now or datetime.now(timezone.utc),
                        account=data[0], sessions=data[1], quota=data[2])


class Workspaces(unittest.TestCase):
    def test_same_login_different_plans_and_private_repr(self):
        a = codex_scope(*codex()[:2])
        b = codex_scope(*codex("plus", "personal")[:2])
        self.assertEqual((a.plan, b.plan), ("business", "plus"))
        self.assertEqual(a.login, b.login)
        self.assertNotEqual(a.principal, b.principal)
        self.assertNotIn("private", repr(a))
        self.assertEqual(codex_scope(*codex("business")[:2]), a)

    def test_crossed_workspace_and_login_conflicts(self):
        for mismatch in ("user", "routing", "kind", "duplicate", "unknown", "inactive"):
            account, sessions, _ = codex()
            active = sessions["sessions"][0]
            if mismatch == "user":
                active["userId"] = "other"
            elif mismatch == "routing":
                account["workspaceRouting"]["chatgptAccountId"] = "personal"
            elif mismatch == "kind":
                active["workspaces"][0]["kind"] = "personal"
            elif mismatch == "duplicate":
                active["workspaces"] *= 2
            elif mismatch == "unknown":
                account["account"]["planType"] = "other"
            else:
                active["isActive"] = False
            with self.subTest(mismatch=mismatch), self.assertRaises(InputError):
                codex_scope(account, sessions)

    def test_conflicting_buckets_credit_and_source_never_fall_back(self):
        for case in ("bucket", "plan", "duration", "owner", "usage", "conflict", "spend"):
            account, sessions, limits = codex()
            bucket = limits["rateLimitsByLimitId"]["codex"]
            if case == "bucket":
                limits["rateLimitsByLimitId"] = {}
            elif case == "owner":
                limits["accountId"] = "personal"
            elif case == "usage":
                limits["ordinaryUsageAllowed"] = None
            elif case == "conflict":
                bucket["primary"]["usedPercent"] = 1
            else:
                if case == "plan":
                    bucket["planType"] = "plus"
                elif case == "spend":
                    bucket["individualLimit"] = {"remaining": 3}
                else:
                    bucket["secondary"]["windowDurationMins"] = 300
                limits["rateLimits"] = bucket
            with self.subTest(case=case), self.assertRaises(InputError):
                codex_windows(codex_scope(account, sessions), account, limits)

    def test_switch_back_never_rearms_original_generation(self):
        first = codex()
        auth = WorkspaceAuthority.codex(*first[:2])
        owner = bind(auth)
        self.assertTrue(publish(auth, owner, first))
        self.assertIsNotNone(auth.read_owned(owner))
        self.assertFalse(publish(auth, owner, codex("plus", "personal")))
        self.assertFalse(publish(auth, owner, first))
        self.assertIsNone(auth.read_owned(owner))
        self.assertIsNone(auth.account)
        self.assertNotEqual(WorkspaceAuthority.codex(*first[:2]).account, owner.account)

    def test_same_plan_different_business_or_login_revokes(self):
        for kind in ("workspace", "login"):
            account, sessions, quota = codex()
            auth = WorkspaceAuthority.codex(account, sessions)
            owner = bind(auth)
            if kind == "workspace":
                account, sessions, quota = codex("team", "second")
                sessions["sessions"][0]["workspaces"].append(dict(accountId="second", kind="workspace"))
            else:
                sessions["activeSessionId"] = sessions["sessions"][0]["sessionId"] = "other"
            self.assertFalse(publish(auth, owner, (account, sessions, quota)))
            self.assertIsNone(auth.account)

    def test_stale_ambiguous_and_reused_observations_revoke(self):
        for case in ("old", "reset", "conflict", "notification", "process"):
            data = codex()
            auth = WorkspaceAuthority.codex(*data[:2])
            owner = bind(auth)
            when = datetime.now(timezone.utc)
            self.assertTrue(publish(auth, owner, data, when))
            if case == "old":
                when -= timedelta(minutes=5)
            elif case == "notification":
                auth.invalidate_quota()
                self.assertIsNone(auth.read_owned(owner))
            elif case == "process":
                owner = replace(owner, instance=object())
            else:
                for b in (data[2]["rateLimits"], data[2]["rateLimitsByLimitId"]["codex"]):
                    if case == "reset":
                        b["secondary"]["resetsAt"] = 10
                    else:
                        b["secondary"]["usedPercent"] = 99
            self.assertFalse(publish(auth, owner, data, when))
            self.assertIsNone(auth.read_owned(owner))

    def test_claude_verified_pair_and_redaction(self):
        account, quota = claude()
        auth = WorkspaceAuthority.claude(account)
        target = bind(auth, "claude")
        self.assertTrue(publish(auth, target, (account, None, quota)))
        self.assertEqual(auth.read_owned(target).five_hour.value, 92)
        self.assertNotIn("private", repr(claude_scope(account)))

    def test_claude_rejects_api_login_and_expiry(self):
        account, _ = claude()
        for change in (dict(authMethod="api_key"), dict(apiKeySource="helper"),
                       dict(loginExpiresAt="2020-10-11T10:00:00Z"), dict(orgId=""),
                       dict(apiProvider="thirdParty"), dict(loggedIn=False)):
            with self.assertRaises(InputError):
                claude_scope({**account, **change})

    def test_claude_rejects_unowned_status_or_extra_usage(self):
        account, quota = claude()
        for change in (dict(orgId="other"), dict(email="other"), dict(extraUsage=True),
                       dict(session_id=TURN), dict(command_uuid=SESSION), dict(orgId=None)):
            auth = WorkspaceAuthority.claude(account)
            target = bind(auth, "claude")
            self.assertFalse(publish(auth, target, (account, None, {**quota, **change})))
            self.assertIsNone(auth.account)

    def test_wrong_thread_or_turn_on_limit_response(self):
        for key in ("threadId", "turnId"):
            data = codex()
            data[2][key] = "other"
            auth = WorkspaceAuthority.codex(*data[:2])
            self.assertFalse(publish(auth, bind(auth), data))
            self.assertIsNone(auth.account)

    def test_claude_login_expiry_at_dispatch(self):
        account, limits = claude()
        auth = WorkspaceAuthority.claude(account)
        target = bind(auth, "claude")
        self.assertTrue(publish(auth, target, (account, None, limits)))
        with patch("checkpointer_guard.ai.managed.authority.datetime") as clock:
            clock.now.return_value = datetime.now(timezone.utc)+timedelta(days=1)
            self.assertIsNone(auth.read_owned(target))
        self.assertIsNone(auth.account)


class LocalCheck(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(os.environ, CODEX_HOME=tmp.name, CODEX_THREAD_ID=SESSION)
        env.start()
        self.addCleanup(env.stop)
        self.now = datetime.now(timezone.utc)
        self.path = self.home/"sessions"/self.now.strftime("%Y/%m/%d")/("rollout-"+SESSION+".jsonl")
        self.path.parent.mkdir(parents=True)
        self.data = codex()
        self.write("team", "org", self.now)

    def write(self, plan, workspace, now):
        meta = dict(id=SESSION, session_id=SESSION, account_scoped=True,
                    creator_user_id="private-user", creator_account_id=workspace)
        limits = dict(limit_id="codex", plan_type=plan)
        for key in ("primary", "secondary"):
            row = self.data[2]["rateLimits"][key]
            limits[key] = dict(used_percent=row["usedPercent"], window_minutes=row["windowDurationMins"],
                               resets_at=row["resetsAt"])
        event = dict(timestamp=now.isoformat(), type="event_msg",
                     payload=dict(type="token_count", rate_limits=limits))
        self.path.write_text(json.dumps(dict(type="session_meta", payload=meta))+"\n"+json.dumps(event)+"\n")

    async def test_cache_alert_scope_and_older_workspace(self):
        monitor = Monitor(self.home/"prefs")
        cache = {}
        first = local.read_codex(self.now, cache=cache)
        self.assertTrue(monitor.alerts(first, Settings(), self.now))
        self.assertIs(first, local.read_codex(self.now, cache=cache))
        self.write("plus", "personal", self.now+timedelta(seconds=1))
        second = local.read_codex(self.now, cache=cache)
        self.assertEqual(second.quota_plan, "plus")
        self.assertTrue(monitor.alerts(second, Settings(), self.now+timedelta(seconds=1)))
        self.write("team", "org", self.now)
        old = local.read_codex(self.now, cache=cache)
        self.assertIn("older_workspace_sample", old.issues)
        self.assertFalse(monitor.alerts(old, Settings(), self.now))

    async def test_local_account_boundary_hides_preceding_event(self):
        with self.path.open("a") as stream:
            stream.write('{"type":"event_msg","payload":{"type":"workspace_changed"}}\n')
        with self.assertRaisesRegex(InputError, "account_changed"):
            local.read_codex(self.now)

    async def test_wrong_plan_on_same_workspace_is_quarantined(self):
        cache = {}
        local.read_codex(self.now, cache=cache)
        self.write("plus", "org", self.now+timedelta(seconds=1))
        entry = local.read_codex(self.now, cache=cache)
        self.assertIn("workspace_plan_changed", entry.issues)
        self.assertFalse(entry.observations)

    async def probe(self, switch=False):
        account, sessions, limits = self.data
        thread = dict(id=SESSION, sessionId=SESSION, parentThreadId=None, status=dict(type="notLoaded"))
        replies = [{}, account, account, sessions, dict(thread=thread), limits, account, sessions]
        reader = asyncio.StreamReader()
        sent = []

        class Pipe:
            def write(self, raw):
                msg = json.loads(raw)
                if msg == {"method": "initialized"}:
                    return
                sent.append(msg)
                if len(sent) == 6 and switch:
                    reader.feed_data(b'{"method":"account/updated"}\n')
                reader.feed_data(json.dumps(dict(id=len(sent), result=replies[len(sent)-1])).encode()+b"\n")

            async def drain(self):
                pass

        proc = type("Peer", (), {"stdin": Pipe(), "stdout": reader})()
        report = await workspace_check._codex(proc, SESSION)
        self.assertNotIn("private", repr(report))
        self.assertNotIn(SESSION, repr(report))
        self.assertFalse(any(m["params"].get("refreshToken") for m in sent))
        self.assertEqual({m["method"] for m in sent}, {"initialize", "account/read",
                         "thread/read", "accountSession/list", "account/rateLimits/read"})
        return report

    async def test_read_only_both_workspace_and_window_matches(self):
        report = await self.probe()
        self.assertEqual(report["workspace"], "business")
        self.assertTrue(report["resets_match"])
        self.assertFalse(report["thread_active_on_probe"])

    async def test_change_inside_rpc_bracket_invalidates_result(self):
        with self.assertRaisesRegex(InputError, "account_changed"):
            await self.probe(switch=True)

    async def test_claude_login_history_comparison_is_advisory(self):
        account, _ = claude()
        reader = asyncio.StreamReader()
        reader.feed_data(json.dumps(account).encode())
        reader.feed_eof()
        path = self.home/"history"
        path.write_text(json.dumps(dict(version=2, samples=[dict(
            org=account["orgId"], t=int(self.now.timestamp()*1000), u=dict(fh=11))])))

        class Client:
            stdout = reader

            async def wait(self):
                return 0

        with patch.object(workspace_check.desktop_history, "location", return_value=path):
            report = await workspace_check._claude(Client())
        self.assertTrue(report["desktop_history_org_matches"])
        self.assertEqual(report["quota_source"], "unverified")
        self.assertNotIn("private", repr(report))

    async def test_workspace_revocation_during_copy(self):
        authority = WorkspaceAuthority.codex(*self.data[:2])
        peer = Peer(self.home, "codex")
        source = self.home/"saved"
        source.write_bytes(b"test")
        loop = asyncio.get_running_loop()
        save = managed._save

        def change(policy):
            loop.call_soon_threadsafe(authority.revoke)
            loop.call_soon_threadsafe(peer.finish)
            return save(policy)

        with patch.object(asyncio, "create_subprocess_exec", return_value=peer), \
                patch.object(managed, "_save", change):
            task = asyncio.create_task(managed.run(
                "codex", Path(sys.executable), "fixture", cwd=self.home, env={"HOME": str(self.home)},
                policy=managed.Protection(source, self.home/"backups", 90, enabled=True),
                authority=authority, approve_request=True))
            await asyncio.wait_for(authority.ready.wait(), 2)
            self.assertTrue(publish(authority, authority.target, self.data))
            result = await asyncio.wait_for(task, 3)
        self.assertFalse(result.submitted)
        self.assertFalse(result.manual_resume_required)
        self.assertEqual(len(peer.sent), 4)
        self.assertIsNone(authority.target)

    async def test_verified_ceiling_requires_manual_continuation_for_both_clients(self):
        for provider in ("codex", "claude"):
            root = self.home/provider
            root.mkdir()
            peer = Peer(root, provider)
            source = root/"file"
            source.write_bytes(b"fixture")
            if provider == "codex":
                data = self.data
                authority = WorkspaceAuthority.codex(*data[:2])
            else:
                account, quota = claude()
                authority = WorkspaceAuthority.claude(account)
                data = (account, None, quota)
            with patch.object(asyncio, "create_subprocess_exec", return_value=peer) as start:
                task = asyncio.create_task(managed.run(
                    provider, Path(sys.executable), "fixture", cwd=root, env={"HOME": str(root)},
                    policy=managed.Protection(source, root/"backups", 90, enabled=True),
                    authority=authority, approve_request=True))
                await asyncio.wait_for(authority.ready.wait(), 2)
                if provider == "claude":
                    quota.update(session_id=peer.session, command_uuid=peer.turn)
                self.assertTrue(publish(authority, authority.target, data))
                result = await asyncio.wait_for(task, 3)
                start.assert_awaited_once()
            self.assertEqual(result.outcome, "interrupted")
            self.assertTrue(result.manual_resume_required)
            self.assertTrue(peer.verified_before_write)
            self.assertIsNone(authority.account)
            self.assertEqual((result.checkpoint/"project").read_bytes(), b"fixture")
