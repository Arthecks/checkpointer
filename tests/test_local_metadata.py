"""Use a disposable fake home for every local-reader test."""

import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from checkpointer_guard.ai.adapters.common import MAX_BYTES, InputError
from checkpointer_guard.ai.adapters.local import _read


class MetadataTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        self.folder = self.root / "sessions/2026/01/01"
        self.folder.mkdir(parents=True)
        self.path = self.folder / "rollout-fixture.jsonl"

    def read(self):
        return _read(self.root, self.now, simulation=True)

    def record(self, count):
        event = {"timestamp": "2026-01-01T23:59:00Z", "type": "event_msg", "payload": {
            "type": "token_count", "info": {"total_token_usage": {
                "input_tokens": count, "output_tokens": 4}}}}
        return json.dumps(event).encode() + b"\n"

    def test_only_latest_token_event_is_decoded(self):
        original = b"not JSON\n" + self.record(21) + self.record(50) + b'{"text":"secret"}\n'
        self.path.write_bytes(original)
        result = self.read()
        self.assertEqual(result.origin, "simulation")
        self.assertEqual(result.observations[0].value, 50)
        self.assertNotIn("secret", repr(result))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_optional_numeric_envelope_metadata(self):
        self.path.write_bytes(self.record(51).replace(b'"type": "event_msg"',
                                                    b'"sequence": 23, "type": "event_msg"'))
        self.assertEqual(self.read().observations[0].value, 51)

    def test_bounded_tail_never_walks_back_for_older_usage(self):
        self.path.write_bytes(self.record(50) + b"x" * MAX_BYTES + b"\n")
        with self.assertRaisesRegex(InputError, "no_recent_usage_event"):
            self.read()
        with self.path.open("ab") as stream:
            stream.write(self.record(60))
        self.assertEqual(self.read().observations[0].value, 60)

    def test_partial_write_does_not_replay_previous_usage(self):
        self.path.write_bytes(self.record(12) + b'{"timestamp":')
        with self.assertRaisesRegex(InputError, "incomplete_rollout"):
            self.read()

    def test_no_matching_files_and_no_following_directories(self):
        (self.folder / "other.jsonl").write_bytes(self.record(20))
        with self.assertRaisesRegex(InputError, "no_recent_rollout"):
            self.read()
        self.path.mkdir()
        with self.assertRaisesRegex(InputError, "unsafe_path"):
            self.read()
