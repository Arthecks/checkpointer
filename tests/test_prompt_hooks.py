"""No provider process or configuration is used by these tests."""

import io
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from checkpointer_guard.ai.adapters import claude, codex
from checkpointer_guard.ai.adapters.common import MAX_BYTES
from checkpointer_guard.ai.hooks.__main__ import observe
from checkpointer_guard.ai.hooks.preview import Scenario, preview
from checkpointer_guard.ai.models import Thresholds

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
VERSION = {"claude": "2.1.330", "codex": "0.177.1"}


def fixture(provider, used=100, *, session="test-session", observed=NOW, simulation=True):
    reset = int(NOW.timestamp()) + 600
    event = {"hook_event_name": "UserPromptSubmit", "session_id": session,
             "cwd": "/synthetic/work", "prompt": "private prompt"}
    if provider == "claude":
        raw = {"rate_limits": {"five_hour": {"used_percentage": used, "resets_at": reset}}}
        adapter, windows = claude, ("five_hour",)
    else:
        event.update(turn_id="test-turn", model="fixture")
        raw = {"rateLimits": {"limitId": "codex", "primary": {
            "usedPercent": used, "windowDurationMins": 300, "resetsAt": reset}}}
        adapter, windows = codex, ("primary/300m",)
    capture = adapter.parse(json.dumps(raw).encode(), simulation=simulation, observed_at=observed)
    scenario = Scenario(provider, VERSION[provider], session, event["cwd"],
                        event.get("turn_id"), windows, capture)
    return event, scenario


def run(event, scenario, **kwargs):
    return preview(scenario.provider, scenario.version, json.dumps(event).encode(),
                   scenario, now=NOW, **kwargs)


class PromptHookTests(unittest.TestCase):
    def test_exact_refusal_shapes_stay_inside_simulator(self):
        for provider in VERSION:
            event, scenario = fixture(provider)
            result = run(event, scenario)
            response = result.simulated_response
            self.assertEqual(response["decision"], "block")
            self.assertEqual(response["reason"], "Checkpointer reached the local quota threshold.")
            if provider == "claude":
                self.assertEqual(response["hookSpecificOutput"], {
                    "hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True})
            else:
                self.assertEqual(set(response), {"decision", "reason"})
            self.assertTrue(result.summary()["would_block"])
            self.assertFalse(result.summary()["enforced"])
            self.assertNotIn("decision", result.summary())
            for private in ("private prompt", "test-session", "test-turn", "/synthetic/work"):
                self.assertNotIn(private, repr((scenario, result)))

    def test_version_pins_are_exact(self):
        event, scenario = fixture("claude")
        self.assertEqual(run(event, replace(scenario, version="2.1.345")).state, "stop")
        for version in ("2.1.329", "2.1.331", "0.177.2", "2.1.330-beta", "", None):
            self.assertEqual(run(event, replace(scenario, version=version)).reason,
                             "unverified_version")

    def test_pass_warning_and_reserved_limit(self):
        for provider in VERSION:
            for used, expected in ((79, "ok"), (80, "warn"), (89, "warn"), (90, "stop")):
                result = run(*fixture(provider, used), thresholds=Thresholds(80, 10))
                self.assertEqual(result.state, expected)
                self.assertEqual(result.summary()["would_block"], expected == "stop")

    def test_no_verified_binding_means_no_protection(self):
        event, scenario = fixture("codex")
        result = preview("codex", scenario.version, json.dumps(event).encode(), now=NOW)
        self.assertEqual(result.reason, "no_verified_binding")
        self.assertIsNone(result.simulated_response)
        self.assertEqual(result.summary()["protection"], "disabled")

    def test_latest_local_and_imported_values_are_never_eligible(self):
        for provider in VERSION:
            event, scenario = fixture(provider, simulation=False)
            self.assertEqual(run(event, scenario).reason, "unverified_source")
            scenario.capture.origin = "local"
            self.assertEqual(run(event, scenario).reason, "unverified_source")
            scenario.capture.origin = "simulation"
            self.assertEqual(run(event, scenario).reason, "unverified_source")

    def test_wrong_target_or_subagent_is_ignored(self):
        for provider in VERSION:
            event, scenario = fixture(provider)
            for delta in ({"session_id": "different"}, {"session_id": " "}, {"cwd": "/elsewhere"},
                          {"turn_id": "different"}, {"agent_id": "child"}, {"agent_type": "child"},
                          {"stop_hook_active": True}, {"scheduled_task_id": "other"},
                          {"background_task_id": "other"}, {"prompt": None}):
                result = run(dict(event, **delta), scenario)
                self.assertIsNone(result.simulated_response)
                self.assertEqual(result.state, "unknown")

    def test_wrong_client_or_controller_version(self):
        event, scenario = fixture("claude")
        raw = json.dumps(event).encode()
        for provider, version in (("codex", VERSION["codex"]), ("claude", "2.1.345")):
            self.assertEqual(preview(provider, version, raw, scenario, now=NOW).reason,
                             "scope_mismatch")

    def test_lifecycle_events_cannot_trigger_continuation(self):
        for provider in VERSION:
            event, scenario = fixture(provider)
            for name in ("Stop", "SubagentStop", "Interrupt", "PreToolUse", "PostToolUse",
                         "PreModelRequest", "SessionStart", "UserPromptExpansion", None):
                result = run(dict(event, hook_event_name=name), scenario)
                self.assertIsNone(result.simulated_response)
                self.assertEqual(result.reason, "wrong_event")

    def test_old_future_and_missing_clock_cannot_block(self):
        for age, state in [(300, "stale"), (301, "stale"), (-1, "unknown"), (None, "unknown")]:
            observed = None if age is None else NOW - timedelta(seconds=age)
            result = run(*fixture("codex", observed=observed))
            self.assertEqual(result.state, state)
            self.assertIsNone(result.simulated_response)

    def test_incomplete_or_conflicting_capture_is_not_a_stop(self):
        event, scenario = fixture("claude")
        self.assertEqual(run(event, replace(scenario, windows=("five_hour", "weekly"))).state,
                         "unknown")
        observations = scenario.capture.observations
        sample = observations[0]
        for value in (None, -1, 101):
            observations[:] = [replace(sample, value=value)]
            self.assertEqual(run(event, scenario).state, "unknown")
        observations[:] = [sample, sample]
        self.assertEqual(run(event, scenario).reason, "ambiguous_snapshot")
        observations[:] = [replace(sample, resets_at=None)]
        self.assertEqual(run(event, scenario).reason, "unverified_source")
        observations.clear()
        self.assertEqual(run(event, scenario).state, "unknown")

    def test_reset_or_stale_sibling_overrides_simulated_refusal(self):
        event, scenario = fixture("claude", observed=NOW - timedelta(seconds=3))
        first = scenario.capture.observations[0]
        other = replace(first, signal=replace(first.signal, window="seven_day"), resets_at=NOW)
        scenario.capture.observations.append(other)
        result = run(event, replace(scenario, windows=("five_hour", "seven_day")))
        self.assertEqual(result.state, "stale")
        self.assertIsNone(result.simulated_response)

    def test_parallel_sessions_never_borrow_a_decision(self):
        def simulate(index):
            provider = "codex" if index % 2 else "claude"
            event, scenario = fixture(provider, 100 if index == 13 else 1, session=f"s-{index}")
            self.assertIsNone(run(dict(event, session_id="s-other"), scenario).simulated_response)
            return run(event, scenario).summary()["would_block"]

        with ThreadPoolExecutor(max_workers=6) as pool:
            blocked = list(pool.map(simulate, range(40)))
        self.assertEqual([i for i, value in enumerate(blocked) if value], [13])

    def test_repeated_callbacks_are_pure_no_retry_or_process_control(self):
        event, scenario = fixture("codex")
        with patch("subprocess.Popen") as launch, patch("os.kill") as kill, patch("socket.socket") as network:
            results = [run(event, scenario) for _ in range(50)]
            self.assertTrue(all(r == results[0] for r in results))
            launch.assert_not_called()
            kill.assert_not_called()
            network.assert_not_called()

    def test_observer_no_output_even_for_high_usage_and_injected_flags(self):
        for provider, version in VERSION.items():
            event, _ = fixture(provider)
            event.update(enforce=True, decision="block", quota=100)
            for raw in (json.dumps(event).encode(), b'{"bad":', b'[]', b'x' * (MAX_BYTES + 1)):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(observe([provider, version], io.BytesIO(raw)), 0)
                    self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
            self.assertEqual(observe([provider, version, "--enable"], None), 0)

    def test_timeout_or_read_error_is_neutral_without_retry(self):
        for error in (TimeoutError(), PermissionError(), ValueError()):
            stream = Mock()
            stream.read.side_effect = error
            self.assertEqual(observe(["codex", VERSION["codex"]], stream), 0)
            stream.read.assert_called_once_with(MAX_BYTES + 1)
