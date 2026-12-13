"""Guard delivery is tested only against an exclusive disposable host."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from checkpointer_guard.ai.interrupt.rehearsal import Target
from checkpointer_guard.ai.models import Observation, Signal
from checkpointer_guard.ai.protection import OwnedLimits, TurnGuard
from checkpointer_guard.core import digest, snapshot


class Fixture:
    def __init__(self, folder, provider="codex"):
        self.cwd = str(folder)
        self.file = folder/"saved.txt"
        self.file.write_text("fixture")
        self.sent = []
        self.saved = None
        self.active = Target(provider, "app-server-v2" if provider == "codex" else "python-sdk-stream",
                             "test", "session", "turn", 42)
        now = datetime.now(timezone.utc)

        def sample(window, value):
            signal = Signal(provider, "account", "owned-connection", "quota", "%", window)
            return Observation(signal, value, now, now+timedelta(minutes=30))

        self.data = OwnedLimits(self.active, now, sample("five_hour", 100), sample("seven_day", 30))

    def read_owned(self):
        return self.data if self.active.matches(self.data.owner) else None

    def checkpoint(self, target):
        self.saved = snapshot(self.file, self.file.parent/"backups")
        return digest(self.saved) == digest(self.file)

    def commit(self, target, current, command):
        if not target.matches(self.active) or self.read_owned() != current or not self.saved:
            return False
        self.sent.append(command)
        return True


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.host = Fixture(self.folder)

    def test_disabled_unverified_or_wrong_client(self):
        host = self.host
        self.assertFalse(TurnGuard(host.active, "0.177.1").attempt(host))
        self.assertFalse(TurnGuard(host.active, "0.999.0", enabled=True).attempt(host))
        guard = TurnGuard(host.active, "0.177.1", enabled=True)
        original = host.data
        for values in (dict(owner=replace(host.active, account="wrong")),
                       dict(owner=replace(host.active, instance=object())),
                       dict(seven_day=replace(original.seven_day, resets_at=None)),
                       dict(five_hour=replace(original.five_hour, value=4)),
                       dict(five_hour=replace(original.five_hour, signal=replace(
                           original.five_hour.signal, source="local/rollout")))):
            host.data = replace(original, **values)
            self.assertFalse(guard.attempt(host))
        self.assertFalse(host.sent)
        self.assertIsNone(host.saved)

    def test_checkpoint_then_single_delivery(self):
        for provider, version in (("claude", "2.1.330"), ("codex", "0.177.1")):
            host = Fixture(self.folder, provider)
            guard = TurnGuard(host.active, version, enabled=True)
            self.assertTrue(guard.attempt(host))
            self.assertFalse(guard.attempt(host))
            self.assertEqual(len(host.sent), 1)
            self.assertEqual(host.saved.read_text(), "fixture")
            if provider == "claude":
                self.assertEqual(host.sent[0], "interrupt()")
            else:
                self.assertEqual(host.sent[0]["params"], dict(threadId="session", turnId="turn"))

    def test_block_is_bound_to_same_turn(self):
        h = self.host
        guard = TurnGuard(h.active, "0.177.1", enabled=True)
        event = dict(session_id="session", turn_id="other", cwd=h.cwd,
                     hook_event_name="UserPromptSubmit", prompt="synthetic")
        self.assertFalse(guard.attempt(h, prompt=json.dumps(event).encode()))
        event["turn_id"] = "turn"
        self.assertTrue(guard.attempt(h, prompt=json.dumps(event).encode()))
        self.assertEqual(h.sent[0]["decision"], "block")

    def test_lost_ownership_failure_or_timeout_never_dispatches(self):
        for case in ("changed", "failed", "late"):
            host = Fixture(self.folder)
            clock = [0]
            guard = TurnGuard(host.active, "0.177.1", enabled=True, clock=lambda: clock[0])

            def save(target):
                self.assertFalse(guard.attempt(host))
                if case == "changed":
                    host.active = replace(target, turn="different")
                if case == "late":
                    clock[0] = 3
                return case != "failed"

            host.checkpoint = save
            self.assertFalse(guard.attempt(host))
            self.assertFalse(guard.attempt(host))
            self.assertFalse(host.sent)
