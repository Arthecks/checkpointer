import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.ai.adapters.local import _read
from checkpointer_guard.cli import main


HOST = "aaaaaaaa-bbbb-cccc-dddd-111111111111"
OTHER = HOST.replace("a", "f")


class SessionMatch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "sessions/2026/01/02"
        self.folder.mkdir(parents=True)
        self.now = datetime(2026, 1, 2, tzinfo=timezone.utc)

    def write(self, thread, header, count=12, prefix="1"):
        path = self.folder / f"rollout-{prefix}-{thread}.jsonl"
        meta = {"type": "session_meta", "payload": {"id": thread, "session_id": header}}
        event = {"timestamp": self.now.isoformat(), "type": "event_msg", "payload": {
            "type": "token_count", "info": {"total_token_usage": {
                "input_tokens": count, "output_tokens": 3}}}}
        path.write_text(json.dumps(meta) + "\n" + json.dumps(event) + "\n")
        return path

    def read(self):
        return _read(self.root, self.now, simulation=True, thread=HOST)

    def test_newer_other_thread_ignored(self):
        self.write(HOST, HOST)
        os.utime(self.write(OTHER, OTHER, 999), (2000000000, 2000000000))
        result = self.read()
        self.assertTrue(result.session_match)
        self.assertEqual(result.observations[0].value, 12)
        self.assertNotIn(HOST, repr(result))

    def test_no_fallback_for_mismatch_ambiguity_or_missing(self):
        self.write(OTHER, OTHER)
        with self.assertRaisesRegex(InputError, "no_recent"):
            self.read()
        self.write(HOST, OTHER)
        with self.assertRaisesRegex(InputError, "session_mismatch"):
            self.read()
        self.write(HOST, HOST, prefix="2")
        with self.assertRaisesRegex(InputError, "ambiguous"):
            self.read()

    def test_fallback_read_budget_and_contradictory_event(self):
        path = self.write(HOST, HOST)
        with path.open("ab") as stream:
            stream.write(b"x" * 20000 + b"\n")
        self.assertTrue(self.read().session_match)
        raw = path.read_bytes().replace(b'"info":', b'"thread_id": "' + OTHER.encode() + b'", "info":')
        path.write_bytes(raw)
        with self.assertRaisesRegex(InputError, "session_mismatch"):
            self.read()

    def test_claude_stdin_never_implies_account_ownership(self):
        for session in (OTHER, HOST):
            event = {"session_id": session, "rate_limits": {
                "five_hour": {"used_percentage": 100, "resets_at": 1800000000}}}
            stream = io.BytesIO(json.dumps(event).encode())
            output = io.StringIO()
            with patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=HOST), redirect_stdout(output), \
                    patch("sys.stdin") as stdin:
                stdin.buffer = stream
                main(["ai-status", "--claude-session"])
            self.assertNotIn(HOST, output.getvalue())
            report = json.loads(output.getvalue())["providers"]["claude"]
            self.assertEqual(report["session_evidence"] == "id_match", session == HOST)
            self.assertFalse(report["account_verified"] or report["enforced"])
            self.assertEqual(bool(report["observations"]), session == HOST)
            self.assertEqual(report["quota_state"], "unknown")
