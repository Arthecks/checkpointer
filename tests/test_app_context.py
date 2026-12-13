import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from checkpointer_guard.ai.adapters.codex import context, parse
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.cli import main


HOST = "aaaaaaaa-bbbb-cccc-dddd-111111111111"


class AppContext(unittest.TestCase):
    def setUp(self):
        self.data = {"account": {"type": "chatgpt"},
                     "thread": {"id": HOST, "sessionId": HOST, "parentThreadId": None,
                                "status": {"type": "active"}},
                     "limits": {"rateLimits": {"limitId": "codex", "primary": {
                         "usedPercent": 25, "windowDurationMins": 300, "resetsAt": 1767225900}}}}

    def test_matching_reply_is_untrusted_and_stale(self):
        output = io.StringIO()
        with patch.dict(os.environ, CODEX_THREAD_ID=HOST), patch("sys.stdin") as stdin, \
                redirect_stdout(output):
            stdin.buffer = io.BytesIO(json.dumps(self.data).encode())
            main(["ai-status", "--codex-context", "--codex-observed-at", "2026-01-01T00:00:00Z"])
        row = json.loads(output.getvalue())["providers"]["codex"]
        self.assertNotIn(HOST, output.getvalue())
        self.assertFalse(row["account_verified"] or row["enforced"])
        self.assertEqual(row["session_evidence"], "id_match")
        self.assertEqual(row["quota_state"], "stale")

    def test_account_change_invalidates_export(self):
        raw = json.dumps(self.data["limits"]) + '\n{"method":"account/updated","params":{}}'
        with self.assertRaisesRegex(InputError, "account_changed"):
            parse(raw.encode(), simulation=True)

    def test_experimental_login_workspace_comparison_is_only_evidence(self):
        active = dict(sessionId="opaque-login", userId="private-user", isActive=True,
                      selectedWorkspaceAccountId="private-account")
        identity = dict(activeSessionId="opaque-login", userId="private-user", sessions=[active])
        self.data["limits"]["accountId"] = "private-account"
        self.data["identity"] = identity

        def inspect():
            return context(json.dumps(self.data).encode(), expected=HOST,
                           observed_at=None, simulation=True)

        result = inspect()
        self.assertTrue(result.workspace_match)
        self.assertIn("account_ownership_unverified", result.issues)
        self.assertNotIn("private", repr(result))
        self.assertNotIn("opaque-login", repr(result))
        for change in ({"activeSessionId": HOST}, {"userId": "other"},
                       {"sessions": [active, active]}, {"sessions": []},
                       {"sessions": [dict(active, isActive=False)]}):
            with patch.dict(identity, change), self.assertRaises(InputError):
                inspect()
        for change in ({"accountId": None}, {"accountId": "other"}, {"ordinaryUsageAllowed": False}):
            with patch.dict(self.data["limits"], change), self.assertRaises(InputError):
                inspect()

    def test_unrelated_inactive_or_unsanitized_context_rejected(self):
        for group, field, value in (("thread", "id", "other"), ("thread", "sessionId", "other"),
                                    ("thread", "parentThreadId", "parent"),
                                    ("thread", "status", {"type": "idle"}),
                                    ("thread", "preview", "private"),
                                    ("account", "email", "private"),
                                    ("account", "type", "apiKey"), ("limits", "rateLimits", None)):
            with self.subTest(field=field), patch.dict(self.data[group], {field: value}), \
                    self.assertRaises(InputError):
                context(json.dumps(self.data).encode(), expected=HOST,
                        observed_at=None, simulation=True)
