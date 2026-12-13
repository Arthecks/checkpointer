"""Synthetic owners, quota views and terminal events. No live process lookup."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock

from checkpointer_guard.ai.interrupt.rehearsal import Reading, Rehearsal, Target
from checkpointer_guard.ai.simulation import demo_capture
from checkpointer_guard.core import snapshot

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
ACK = {"id": 1, "result": {}}


def setup(provider="codex", *, surface=None, used=100, now=lambda: NOW, clock=lambda: 0):
    profile = "python-sdk-stream" if provider == "claude" else "app-server-v2"
    owner = Target(provider, surface or profile, "mock-account", "mock-session", "mock-turn", 42)
    windows, quota = demo_capture(provider, used, NOW, NOW)
    return Rehearsal(owner, windows, now=now, clock=clock), Reading(owner, owner, quota, True)


def terminal(status="interrupted", session="mock-session", turn="mock-turn"):
    return {"method": "turn/completed",
            "params": {"threadId": session, "turn": {"id": turn, "status": status}}}


class InterruptionTests(unittest.TestCase):
    def test_codex_exact_request_and_reordered_confirmation(self):
        for first, second in ((ACK, terminal()), (terminal(), ACK)):
            plan, view = setup()
            self.assertEqual(plan.request(lambda: view), {
                "method": "turn/interrupt", "id": 1,
                "params": {"threadId": "mock-session", "turnId": "mock-turn"}})
            plan.receive(view.active, first)
            self.assertEqual(plan.summary()["outcome"], "pending")
            plan.receive(view.active, second)
            self.assertEqual(plan.summary()["outcome"], "interrupted")
            self.assertFalse(plan.summary()["enforced"])
            self.assertNotIn("mock-", repr(plan.summary()))

    def test_wrong_owner_pid_reuse_and_wrong_quota_attribution(self):
        for field in ("active", "measured_for"):
            for change in (dict(account="other"), dict(session="other"), dict(pid=43),
                           dict(instance=object()), dict(turn="other"), dict(provider="claude"),
                           dict(surface="desktop")):
                plan, view = setup()
                wrong = replace(view.active, **change)
                checkpoint = Mock()
                self.assertIsNone(plan.request(lambda: replace(view, **{field: wrong}),
                                               checkpoint=checkpoint))
                self.assertEqual(plan.summary()["outcome"], "unverified_binding")
                checkpoint.assert_not_called()

    def test_incomplete_ownership_and_unsupported_surfaces(self):
        for change in (dict(active=None), dict(measured_for=None), dict(quota=None),
                       dict(exclusive=False)):
            plan, view = setup()
            self.assertIsNone(plan.request(lambda: replace(view, **change)))
        for provider in ("claude", "codex"):
            for surface in ("external-cli", "desktop", "unknown"):
                plan, view = setup(provider, surface=surface)
                self.assertIsNone(plan.request(lambda: view))
                self.assertEqual(plan.summary()["outcome"], "unsupported")

    def test_quota_must_be_current_complete_and_simulated(self):
        for origin in ("local", "imported"):
            plan, view = setup()
            view.quota.origin = origin
            self.assertIsNone(plan.request(lambda: view))
        plan, view = setup(used=99)
        self.assertIsNone(plan.request(lambda: view))
        plan, view = setup()
        view.quota.observations.clear()
        self.assertIsNone(plan.request(lambda: view))

    def test_no_confirmation_from_wrong_events_or_late_success(self):
        for first in (ACK, terminal()):
            ticks = [0]
            plan, view = setup(clock=lambda: ticks[0])
            plan.request(lambda: view)
            for event in (first, first, {"id": True, "result": {}}, {"id": 99, "result": {}},
                          terminal(turn="other"), terminal(session="other")):
                plan.receive(view.active, event)
            for event in (ACK, terminal()):
                plan.receive(replace(view.active, instance=object()), event)
            self.assertEqual(plan.summary()["outcome"], "pending")
            ticks[0] = 3
            for event in (ACK, terminal()):
                plan.receive(view.active, event)
            self.assertEqual(plan.summary()["outcome"], "unconfirmed")
            self.assertIsNone(plan.request(lambda: view))

    def test_completion_disconnect_and_error_are_terminal_without_retry(self):
        for event, expected in [(terminal("completed"), "completed"), (terminal("failed"), "failed"),
                                ({"id": 1, "error": "private"}, "unconfirmed"), (None, "unconfirmed")]:
            plan, view = setup()
            plan.request(lambda: view)
            for response in (event, ACK, terminal()):
                plan.receive(view.active, response)
            self.assertEqual(plan.summary()["outcome"], expected)
            self.assertIsNone(plan.request(lambda: view))
            self.assertNotIn("private", repr(plan.summary()))

    def test_claude_stream_requires_terminal_reason_on_own_session(self):
        for reason, expected in [("aborted_tools", "interrupted"), ("aborted_streaming", "interrupted"),
                                 ("completed", "completed"), (None, "unconfirmed")]:
            plan, view = setup("claude")
            self.assertEqual(plan.request(lambda: view), "interrupt()")
            result = {"type": "result", "terminal_reason": reason}
            plan.receive(view.active, dict(result, session_id="other"))
            self.assertEqual(plan.summary()["outcome"], "pending")
            plan.receive(view.active, dict(result, session_id=view.active.session))
            self.assertEqual(plan.summary()["outcome"], expected)

    def test_batch_boundary_is_never_an_active_abort(self):
        for event in ("Stop", "PostToolUse", "Interrupt", "PostToolBatch"):
            plan, view = setup("claude", surface="post-tool-batch")
            data = {"hook_event_name": event, "session_id": view.active.session}
            result = plan.request(lambda: replace(view, boundary=data))
            if event == "PostToolBatch":
                self.assertIs(result["continue"], False)
                self.assertEqual(plan.summary()["outcome"], "boundary_only")
            else:
                self.assertIsNone(result)
            self.assertFalse(plan.summary()["terminal_abort"])

    def test_local_checkpoint_precedes_second_binding_check(self):
        with TemporaryDirectory() as folder:
            source = Path(folder) / "synthetic.txt"
            source.write_bytes(b"saved work")
            plan, view = setup()
            current = [view]
            copies = []

            def save():
                copies.append(snapshot(source, Path(folder) / "copies"))
                current[0] = replace(view, active=replace(view.active, turn="new"))
                return True

            self.assertIsNone(plan.request(lambda: current[0], checkpoint=save))
            self.assertEqual(plan.summary()["checkpoint"], "saved")
            self.assertEqual(plan.summary()["outcome"], "unverified_binding")
            self.assertEqual(copies[0].read_bytes(), b"saved work")
            self.assertEqual(source.read_bytes(), b"saved work")

    def test_clock_changes_and_timeout_during_checkpoint(self):
        for delay, ticks, expected in [(300, 1, "stale"), (-1, 1, "clock_reversed"), (1, 3, "expired")]:
            times = iter([NOW, NOW + timedelta(seconds=delay)])
            plan, view = setup(now=lambda: next(times), clock=iter([0, 0, ticks]).__next__)
            self.assertIsNone(plan.request(lambda: view, checkpoint=lambda: True))
            self.assertEqual(plan.summary()["outcome"], expected)

    def test_checkpoint_failure_is_not_a_reason_to_force_or_retry(self):
        for save in (Mock(return_value=False), Mock(side_effect=OSError("disk full"))):
            plan, view = setup()
            self.assertIsNone(plan.request(lambda: view, checkpoint=save))
            self.assertEqual(plan.summary()["outcome"], "checkpoint_failed")
            self.assertIsNone(plan.request(lambda: view, checkpoint=save))
            save.assert_called_once()

    def test_concurrent_requests_share_one_reservation(self):
        plan, view = setup()
        save = Mock(return_value=True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: plan.request(lambda: view, checkpoint=save), range(24)))
        self.assertEqual(sum(item is not None for item in results), 1)
        save.assert_called_once()

    def test_terminal_event_during_checkpoint_cancels_reservation(self):
        plan, view = setup()
        started, release = Event(), Event()

        def save():
            started.set()
            return release.wait(2)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(plan.request, lambda: view, checkpoint=save)
            self.assertTrue(started.wait(2))
            plan.receive(view.active, terminal("completed"))
            release.set()
            self.assertIsNone(future.result(timeout=3))
        self.assertEqual(plan.summary()["outcome"], "changed_before_request")
