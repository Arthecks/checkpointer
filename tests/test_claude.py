"""Synthetic Claude fixtures and shared input validation."""

import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from checkpointer_guard.ai.adapters import claude
from checkpointer_guard.ai.adapters.common import MAX_BYTES, InputError, decode, timestamp

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def sample(data):
    return claude.parse(json.dumps(data).encode(), observed_at=NOW, simulation=True)


class ClaudeTests(unittest.TestCase):
    def test_status_line_contract_and_privacy(self):
        result = sample({
            "version": "2.1.300", "session_id": "secret-session", "cwd": "secret-path",
            "rate_limits": {"five_hour": {"used_percentage": 42.5, "resets_at": 1767225900},
                            "seven_day": {"used_percentage": 87, "resets_at": 1767226600}},
            "context_window": {"total_input_tokens": 460, "total_output_tokens": 31,
                               "current_usage": {"cache_read_input_tokens": 20},
                               "used_percentage": 100},
            "cost": {"total_cost_usd": 0.0123},
        })
        self.assertEqual(result.issues, [])
        self.assertNotIn("secret", repr(result))
        self.assertEqual([(o.signal.metric, o.signal.window, o.value) for o in result.observations], [
            ("quota", "five_hour", Decimal("42.5")), ("quota", "seven_day", 87),
            ("tokens", "context", 460), ("tokens", "context", 31),
            ("estimated_cost", "session", Decimal("0.0123")),
        ])
        self.assertEqual(result.observations[0].resets_at, NOW.replace(minute=5))
        self.assertTrue(all(o.signal.source == "simulation/statusline" for o in result.observations))

    def test_no_context_percentage_as_quota_or_zero_after_compaction(self):
        for current in (None, {"input_tokens": 0, "output_tokens": 0}):
            result = sample({"context_window": {"used_percentage": 89, "total_input_tokens": 0,
                                                "current_usage": current}})
            self.assertEqual(result.observations, [])
            self.assertIn("empty_context", result.issues)

    def test_optional_windows_and_missing_reset(self):
        result = sample({"rate_limits": {"five_hour": {"used_percentage": 0}}})
        self.assertEqual(result.observations[0].value, 0)
        self.assertIn("missing_reset", result.issues)
        self.assertEqual(len(result.observations), 1)

    def test_gateway_limit_and_cost_are_separate(self):
        result = sample({"rate_limits": {"spend_limit": {
            "used_percentage": 25, "limit_usd": 20, "used_usd": 5, "resets_at": 1767225900}}})
        self.assertEqual(result.gateway_limit_usd, 20)
        self.assertEqual([o.value for o in result.observations], [25, 5])
        self.assertEqual(result.observations[0].signal.scope, "gateway")

    def test_result_only_includes_main_loop_tokens_and_estimate(self):
        result = sample({"type": "result", "result": "secret", "total_cost_usd": 2,
                         "usage": {"input_tokens": 5, "output_tokens": 7,
                                   "cache_creation_input_tokens": 12}})
        self.assertEqual([o.value for o in result.observations], [5, 7, 12, 2])
        self.assertNotIn("secret", repr(result))
        self.assertEqual(result.observations[0].signal.scope, "main_loop")

    def test_invalid_values_not_replaced_by_zero(self):
        for value in (-1, 101, True, "90", None):
            result = sample({"rate_limits": {"seven_day": {"used_percentage": value}}})
            self.assertIsNone(result.observations[0].value)
        result = sample({"rate_limits": {"five_hour": {"used_percentage": 5, "resets_at": "x"}}})
        self.assertIsNone(result.observations[0].value)
        self.assertIn("invalid_reset", result.issues)

    def test_compatibility_and_unknown_format(self):
        for version in ("1.0.5", "2.1.0-beta", None):
            self.assertEqual(sample({"version": version, "cost": {"total_cost_usd": 1},
                                     "future": 1}).observations[0].value, 1)
        for payload in ({"version": "9.0.1", "cost": {}}, {}, {"rate_limits": []}):
            with self.assertRaises(InputError):
                sample(payload)

    def test_imported_has_no_implicit_timestamp_or_local_origin(self):
        capture = claude.parse(b'{"cost":{"total_cost_usd":2},"origin":"local"}')
        self.assertEqual(capture.origin, "imported")
        self.assertIsNone(capture.observations[0].observed_at)


class SharedInputTests(unittest.TestCase):
    def test_rejects_bad_json_and_duplicate_fields(self):
        for raw in (b'[]', b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":', b'\xff',
                    b'[' * 2000 + b']' * 2000, b' ' * (MAX_BYTES + 1)):
            with self.assertRaises(InputError):
                decode(raw)

    def test_timestamps_need_an_offset(self):
        self.assertEqual(timestamp("2026-01-01T00:00:00Z"), NOW)
        self.assertEqual(timestamp("2026-01-01T03:00:00+03:00"), NOW)
        for bad in ("2026-01-01", None, "bad", "2026-01-01T00:00:00"):
            with self.assertRaises(InputError):
                timestamp(bad)
