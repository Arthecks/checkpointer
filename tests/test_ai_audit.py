"""Regression cases from the offline AI Guard review."""

import os
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checkpointer_guard.ai.adapters import codex, local
from checkpointer_guard.ai.adapters.common import InputError, open_regular
from checkpointer_guard.ai.models import Thresholds
from checkpointer_guard.ai.report import report


class AuditTests(unittest.TestCase):
    def test_replaced_file_is_rejected_before_read(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "original"
            other = Path(folder) / "other"
            path.touch()
            other.touch()
            real_open = os.open

            def switched(name, flags):
                return real_open(other, flags)

            with patch("os.open", switched), self.assertRaises(InputError):
                with open_regular(path):
                    self.fail("Unexpected descriptor accepted")

    def test_ambiguous_recent_rollouts_are_not_selected(self):
        with TemporaryDirectory() as folder:
            day = Path(folder) / "sessions/2026/01/01"
            day.mkdir(parents=True)
            for name in ("a", "b"):
                path = day / f"rollout-{name}.jsonl"
                path.touch()
                os.utime(path, (100, 100))
            with self.assertRaisesRegex(InputError, "ambiguous_rollout"):
                local._read(Path(folder), datetime(2026, 1, 1, tzinfo=timezone.utc), simulation=True)

    def test_partial_quota_cannot_look_safe(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        raw = b'{"rateLimits":{"primary":{"usedPercent":10}}}'
        capture = codex.parse(raw, observed_at=now, simulation=True)
        result = report(capture, now=now, max_age=timedelta(minutes=5), thresholds=Thresholds())
        self.assertEqual(result["quota_state"], "unknown")
        self.assertIn("missing_reset", result["issues"])
        self.assertIn("missing_duration", result["issues"])
