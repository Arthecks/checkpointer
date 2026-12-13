"""Offline snapshots only. No provider clients or user account data."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from itertools import permutations

from checkpointer_guard.ai import (
    Observation, Rule, Signal, Thresholds, assess_budget, evaluate,
)

NOW = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
AGE = timedelta(minutes=5)
TICK = timedelta(microseconds=1)
SHARED = Signal("claude", "shared", "fixture", "quota", "%", "five-hour")
WEEK = replace(SHARED, window="weekly")
RULE = Rule(SHARED, 100, AGE)


def check(*samples, rule=RULE, now=NOW):
    return evaluate([rule], samples, now=now).findings[0]


class ThresholdTests(unittest.TestCase):
    def test_defaults_and_overrun(self):
        for amount, state in [(0, "ok"), (79, "ok"), (80, "warn"), (99, "warn"),
                              (100, "stop"), (101, "stop")]:
            self.assertEqual(assess_budget(amount, 100), state)

    def test_warning_and_margin_use_original_limit(self):
        thresholds = Thresholds(70, 10)
        for amount, state in [("139.999", "ok"), ("140", "warn"),
                              ("179.999", "warn"), ("180", "stop")]:
            self.assertEqual(assess_budget(D(amount), 200, thresholds), state)

    def test_exact_decimal_boundaries_independent_of_caller_precision(self):
        with localcontext() as ctx:
            ctx.prec = 2
            thresholds = Thresholds(D("72.5"), D("2.5"))
            for amount, state in [("0.0217499999999999999999999999999", "ok"),
                                  ("0.02175", "warn"), ("0.0292499999", "warn"),
                                  ("0.02925", "stop")]:
                self.assertEqual(assess_budget(D(amount), D("0.03"), thresholds), state)
            self.assertEqual(ctx.prec, 2)

    def test_bad_thresholds_fail_before_comparison(self):
        for warning, margin in [(0, 0), (-1, 0), (100, 0), (80, -1), (80, 20),
                                (80, 21), (1, 100), (True, 0), (0.8, 0),
                                (D("NaN"), 0), (80, D("Infinity"))]:
            with self.subTest(warning=warning, margin=margin), self.assertRaises(ValueError):
                Thresholds(warning, margin)

    def test_bad_configuration(self):
        for limit in (0, -1, D("NaN"), D("Infinity"), 101, False):
            with self.assertRaises(ValueError):
                Rule(SHARED, limit, AGE)
        for age in (None, timedelta(0), -TICK):
            with self.assertRaises(ValueError):
                Rule(SHARED, 100, age)
        for fields in ({"scope": ""}, {"provider": None}, {"unit": "USD"},
                       {"window": " "}, {"metric": "other"}, {"metric": "estimated_cost"}):
            with self.assertRaises(ValueError):
                replace(SHARED, **fields)


class SnapshotTests(unittest.TestCase):
    def test_absence_is_distinct_from_zero(self):
        self.assertEqual(evaluate([], [], now=NOW).state, "unknown")
        self.assertEqual(check().state, "unknown")
        self.assertEqual(evaluate([RULE], None, now=NOW).state, "unknown")
        self.assertEqual(check(Observation(SHARED, 0, NOW)).state, "ok")

    def test_malformed_input_cannot_report_ok(self):
        for value in [None, True, 1.0, "0", -1, 101, D("NaN"), D("-Infinity"),
                      D("sNaN"), D("1e-1001"), 10**64, [], {}]:
            with self.subTest(value=value):
                self.assertEqual(check(Observation(SHARED, value, NOW)).state, "unknown")
        for bad in (None, {}, Observation(None, 0, NOW)):
            self.assertEqual(check(Observation(SHARED, 0, NOW), bad).state, "unknown")

    def test_bad_new_reading_never_falls_back_to_an_old_all_clear(self):
        old = Observation(SHARED, 1, NOW - TICK)
        self.assertEqual(check(old, Observation(SHARED, None, NOW)).state, "unknown")
        self.assertEqual(check(Observation(SHARED, 100, NOW), None).state, "stop")

    def test_timestamp_validation(self):
        for timestamp in (None, "today", NOW.replace(tzinfo=None), NOW + TICK,
                          NOW.astimezone(timezone(timedelta(hours=2)))):
            sample = Observation(SHARED, 5, timestamp)
            self.assertEqual(check(sample).state, "unknown")
        for reset in (NOW, NOW - TICK, "tomorrow", NOW.replace(tzinfo=None)):
            self.assertEqual(check(Observation(SHARED, 5, NOW, reset)).state, "unknown")
        self.assertEqual(check(Observation(SHARED, 0, NOW), now=None).state, "unknown")

    def test_age_boundary_and_reset_are_inclusive(self):
        sample = Observation(SHARED, 100, NOW)
        self.assertEqual(check(sample, now=NOW + AGE - TICK).state, "stop")
        self.assertEqual(check(sample, now=NOW + AGE).state, "stale")
        reset = replace(sample, resets_at=NOW + TICK)
        self.assertEqual(check(reset).state, "stop")
        self.assertEqual(check(reset, now=NOW + TICK).state, "stale")
        self.assertEqual(check(reset, now=NOW + TICK).reason, "window_reset")

    def test_signal_identity_is_exact(self):
        for change in [dict(scope="private"), dict(provider="codex"), dict(source="other"),
                       dict(window="weekly"), dict(bucket="second"), dict(metric="context")]:
            other = replace(SHARED, **change)
            self.assertEqual(check(Observation(other, 0, NOW)).state, "unknown")

    def test_tokens_are_discrete_and_can_exceed_budget(self):
        signal = replace(SHARED, metric="tokens", unit="tokens")
        with self.assertRaises(ValueError):
            Rule(signal, D("2.1"), AGE)
        rule = Rule(signal, 3, AGE)
        for value, state in [(D("1.1"), "unknown"), (2, "ok"), (4, "stop")]:
            self.assertEqual(check(Observation(signal, value, NOW), rule=rule).state, state)

    def test_estimates_do_not_substitute_for_charges_or_other_currencies(self):
        estimate = replace(SHARED, metric="estimated_cost", unit="USD")
        charge = replace(estimate, metric="actual_charge")
        sample = Observation(estimate, D("8.25"), NOW)
        self.assertEqual(check(sample, rule=Rule(estimate, 10, AGE)).state, "warn")
        for other in [charge, replace(estimate, unit="EUR")]:
            self.assertEqual(check(sample, rule=Rule(other, 10, AGE)).state, "unknown")
        for unsupported in [charge, replace(SHARED, metric="context")]:
            result = check(Observation(unsupported, 0, NOW), rule=Rule(unsupported, 10, AGE))
            self.assertEqual(result.state, "unknown")

    def test_summary_precedence_preserves_individual_findings(self):
        signals = [replace(SHARED, bucket=str(i)) for i in range(5)]
        rules = [Rule(signal, 100, AGE) for signal in signals]
        samples = [Observation(signals[0], 0, NOW), Observation(signals[1], 80, NOW),
                   Observation(signals[2], 100, NOW - AGE), Observation(signals[4], 100, NOW)]
        states = ["ok", "warn", "stale", "unknown", "stop"]
        for count, state in enumerate(states, 1):
            result = evaluate(rules[:count], samples, now=NOW)
            self.assertEqual(result.state, state)
            self.assertEqual([f.state for f in result.findings], states[:count])


class ConcurrentSessionTests(unittest.TestCase):
    def test_parallel_sessions_share_quota_without_summing_snapshots(self):
        shared = Observation(SHARED, 45, NOW)
        weekly = Observation(WEEK, 85, NOW)
        rules = (RULE, Rule(WEEK, 100, AGE))

        def simulate(index):
            own = replace(SHARED, scope=f"session-{index}", metric="tokens", unit="tokens")
            local = Rule(own, 1000, AGE, Thresholds(70, 10))
            sample = Observation(own, 900 if index == 7 else 10, NOW)
            return evaluate((*rules, local), [shared, weekly, shared, sample], now=NOW)

        with ThreadPoolExecutor(max_workers=4) as pool:
            decisions = list(pool.map(simulate, range(16)))
        for index, result in enumerate(decisions):
            self.assertEqual(result.state, "stop" if index == 7 else "warn")
            self.assertEqual(result.findings[0].state, "ok")

    def test_newest_snapshot_wins_without_refreshing_a_replay(self):
        older = Observation(SHARED, 40, NOW - TICK)
        newer = Observation(SHARED, 90, NOW)
        for order in permutations([older, newer, newer]):
            self.assertEqual(check(*order).state, "warn")
            self.assertEqual(check(*order, now=NOW + AGE).state, "stale")

    def test_conflicts_are_order_independent(self):
        first = Observation(SHARED, 20, NOW)
        for second in [replace(first, value=99), replace(first, resets_at=NOW + AGE)]:
            for order in permutations([first, second]):
                self.assertEqual(check(*order).reason, "conflict")
                self.assertEqual(check(*order).state, "unknown")

    def test_independent_provider_windows_cannot_mask_a_stop(self):
        other = replace(SHARED, provider="codex")
        rules = [RULE, Rule(other, 100, AGE, Thresholds(75, 5))]
        samples = [Observation(SHARED, 1, NOW), Observation(other, 95, NOW)]
        for order in permutations(samples):
            self.assertEqual(evaluate(rules, order, now=NOW).state, "stop")
