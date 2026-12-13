"""Synthetic Codex formats. No real thread or account is needed."""

import json
import unittest

from checkpointer_guard.ai.adapters import codex
from checkpointer_guard.ai.adapters.common import MAX_BYTES, MAX_EVENTS, InputError

WINDOW = {"usedPercent": 41, "windowDurationMins": 300, "resetsAt": 1767225900}
RATES = {"limitId": "codex", "primary": WINDOW, "secondary": None}
TURN = {"type": "turn.completed", "usage": {
    "input_tokens": 70, "cached_input_tokens": 65,
    "output_tokens": 22, "reasoning_output_tokens": 4,
}}


def events(*records):
    raw = b"\n".join(json.dumps(item).encode() for item in records)
    return codex.parse(raw, simulation=True)


class CodexTests(unittest.TestCase):
    def test_exec_does_not_sum_cache_or_replays(self):
        data = events({"type": "item.completed", "text": "secret"}, TURN, TURN)
        self.assertNotIn("secret", repr(data))
        self.assertEqual([o.value for o in data.observations], [70, 22, 65, 4])
        self.assertEqual(data.observations[0].signal.scope, "turn")
        self.assertTrue(all(o.signal.source == "simulation/exec" for o in data.observations))

    def test_new_failed_or_partial_turn_does_not_reuse_old_tokens(self):
        for event in [{"type": "turn.failed"}, {"type": "turn.started"},
                      {"type": "turn.completed", "usage": None}]:
            capture = events(TURN, event)
            self.assertIn("missing_tokens", capture.issues)
            self.assertTrue(all(o.value is None for o in capture.observations))

    def test_multiple_buckets_supersede_old_view_and_hide_identifiers(self):
        buckets = {"codex": RATES, "secret": {
            "primary": dict(WINDOW, usedPercent=77), "secondary": dict(WINDOW, usedPercent=81)}}
        data = events({"id": 1, "result": {"rateLimits": RATES, "rateLimitsByLimitId": buckets}})
        self.assertNotIn("secret", repr(data))
        self.assertEqual([o.value for o in data.observations], [41, 77, 81])
        self.assertEqual(len({o.signal for o in data.observations}), 3)
        self.assertEqual(data.observations[0].signal.window, "primary/300m")
        self.assertEqual(data.observations[0].resets_at.minute, 5)

    def test_legacy_and_updated_rate_windows(self):
        for shape in [{"rateLimits": RATES}, {"result": {"rateLimits": RATES}},
                      {"method": "account/rateLimits/updated", "params": {"rateLimits": RATES}}]:
            data = codex.parse(json.dumps(shape, indent=2).encode())
            self.assertEqual(data.origin, "imported")
            self.assertEqual(data.observations[0].value, 41)
            self.assertIsNone(data.observations[0].observed_at)

    def test_rpc_thread_total_is_separate_from_last(self):
        usage = {"last": {"inputTokens": 5}, "total": {
            "inputTokens": 80, "cachedInputTokens": 70, "outputTokens": 20, "totalTokens": 100}}
        event = {"method": "thread/tokenUsage/updated",
                 "params": {"threadId": "secret", "tokenUsage": usage}}
        data = events({"rateLimits": RATES}, event, event)
        self.assertNotIn("secret", repr(data))
        self.assertEqual([o.value for o in data.observations], [41, 80, 20, 70, 100])
        self.assertEqual(data.observations[-1].signal.scope, "thread")

    def test_rate_events_replace_previous_snapshots_and_report_coverage(self):
        last = {"method": "account/rateLimits/updated",
                "params": {"rateLimits": {"primary": dict(WINDOW, usedPercent=68)}}}
        data = events({"result": {"rateLimits": RATES}}, last)
        self.assertEqual([o.value for o in data.observations], [68])
        self.assertIn("last_rate_event_only", data.issues)

    def test_optional_duration_and_reset(self):
        data = events({"rateLimits": {"primary": {"usedPercent": 0}}})
        self.assertEqual(data.observations[0].value, 0)
        self.assertEqual(data.issues, ["missing_duration", "missing_reset"])

    def test_unrecognized_and_malformed_versions(self):
        for record in [{}, {"jsonrpc": "3.0", "rateLimits": RATES},
                       {"rateLimitsByLimitId": {"wrong": RATES}},
                       {"rateLimits": {"primary": {"windowDurationMins": -1}}},
                       {"rateLimitsByLimitId": {str(i): {} for i in range(33)}},
                       {"method": "thread/tokenUsage/updated", "params": []}]:
            with self.assertRaises(InputError):
                events(record)

    def test_bad_or_overlong_jsonl_fails_as_a_unit(self):
        for suffix in [b'{"type":', b'x' * MAX_BYTES, b'{}\n' * MAX_EVENTS,
                       b'{"n":' + b'9' * 20000 + b'}']:
            with self.assertRaises(InputError):
                codex.parse(json.dumps(TURN).encode() + b"\n" + suffix)

    def test_rollout_protocol_event_uses_its_own_time(self):
        data = {"timestamp": "2026-01-01T00:00:00.123Z", "type": "event_msg", "payload": {
            "type": "token_count", "info": {"total_token_usage": {"input_tokens": 12,
            "output_tokens": 3}}, "rate_limits": {"primary": {"used_percent": 50,
            "window_minutes": 300, "resets_at": 1767225900}, "credits": {"id": "secret"}}}}
        result = codex.rollout_event(json.dumps(data).encode(), simulation=True)
        self.assertEqual([o.value for o in result.observations], [12, 3, 50])
        self.assertEqual(result.observed_at.microsecond, 123000)
        self.assertNotIn("secret", repr(result))
        self.assertEqual(result.origin, "simulation")
