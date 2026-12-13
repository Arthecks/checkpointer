"""All setup operations target disposable, non-loadable JSON fixtures."""

import json
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.ai.hooks.setup import FILES, configure, handler, plan

CLAUDE = ("claude", "2.1.330")
CODEX = ("codex", "0.177.1")
ORIGINAL = b'\xef\xbb\xbf{\r\n  "keep": 0.3000, "statusLine":{"command":"preserve-me"},\r\n' \
           b'"hooks":{"Stop": [], "UserPromptSubmit":[{"hooks":[' \
           b'{"type":"command","command":"existing"}]}]}\r\n}\r\n'


class HookSetupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / FILES["claude"]
        self.path.write_bytes(ORIGINAL)
        self.backup = self.path.with_suffix(".undo.json")

    def test_preview_is_read_only(self):
        self.assertEqual(configure(self.root, *CLAUDE), "would_add")
        self.assertEqual(self.path.read_bytes(), ORIGINAL)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_existing_hooks_and_status_line_survive_round_trip(self):
        for provider, version in (CLAUDE, CODEX):
            path = self.root / FILES[provider]
            path.write_bytes(ORIGINAL)
            backup = path.with_suffix(".undo.json")
            args = (self.root, provider, version)
            self.assertEqual(configure(*args, "stage"), "staged")
            staged = json.loads(path.read_bytes())
            self.assertEqual(staged["statusLine"]["command"], "preserve-me")
            self.assertEqual(staged["hooks"]["Stop"], [])
            groups = staged["hooks"]["UserPromptSubmit"]
            self.assertEqual(groups[0]["hooks"][0]["command"], "existing")
            self.assertEqual(groups[1], {"hooks": [handler(provider, version)]})
            self.assertNotIn(b"preserve-me", backup.read_bytes())
            self.assertNotIn(b"existing", backup.read_bytes())
            self.assertEqual(configure(*args, "stage"), "already_present")
            self.assertEqual(configure(*args, "rollback"), "restored")
            self.assertEqual(path.read_bytes(), ORIGINAL)
            self.assertFalse(backup.exists())

    def test_missing_members_escaped_names_and_unicode(self):
        for raw in (b"{}", b'{"a":"hook key", "hooks":{}}',
                    b'{"a": [{"hooks":0}], "hooks":{"Stop":[]}}',
                    b'{"h\\u006foks":{"UserPromptSubmit":[  ]}}',
                    '{"text":"ışık", "flag":true}'.encode()):
            self.path.write_bytes(raw)
            configure(self.root, *CLAUDE, "stage")
            self.assertEqual(len(json.loads(self.path.read_bytes())["hooks"]["UserPromptSubmit"]), 1)
            configure(self.root, *CLAUDE, "rollback")
            self.assertEqual(self.path.read_bytes(), raw)

    def test_different_versions_require_explicit_rollback(self):
        configure(self.root, *CLAUDE, "stage")
        before = self.path.read_bytes()
        for mode in ("stage", "rollback"):
            with self.assertRaises(InputError):
                configure(self.root, "claude", "2.1.345", mode)
        self.assertEqual(self.path.read_bytes(), before)

    def test_protect_against_overwriting_user_changes_or_bad_backup(self):
        configure(self.root, *CLAUDE, "stage")
        staged = self.path.read_bytes()
        self.path.write_bytes(staged + b" ")
        with self.assertRaises(InputError):
            configure(self.root, *CLAUDE, "rollback")
        self.assertEqual(self.path.read_bytes(), staged + b" ")
        self.path.write_bytes(staged)
        receipt = json.loads(self.backup.read_bytes())
        receipt["length"] += 1
        self.backup.write_text(json.dumps(receipt), encoding="utf-8")
        with self.assertRaises(InputError):
            configure(self.root, *CLAUDE, "rollback")
        self.assertEqual(self.path.read_bytes(), staged)
        self.assertTrue(self.backup.exists())

    def test_existing_backup_or_lock_never_replaced(self):
        for obstacle in (self.backup, self.path.with_suffix(".lock")):
            obstacle.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                configure(self.root, *CLAUDE, "stage")
            self.assertEqual(obstacle.read_bytes(), b"keep")
            self.assertEqual(self.path.read_bytes(), ORIGINAL)
            obstacle.unlink()

    def test_invalid_configuration_is_untouched(self):
        for raw in (b'{"hooks":1}', b'{"hooks":{},"hooks":{}}', b'{"hooks":',
                    b'{"hooks":{"UserPromptSubmit":42}}', b'{"hooks":{"UserPromptSubmit":[{}]}}'):
            self.path.write_bytes(raw)
            with self.assertRaises(InputError):
                configure(self.root, *CLAUDE, "stage")
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertFalse(self.backup.exists())

    def test_disabled_and_managed_claude_hooks_remain_untouched(self):
        for setting in ("disableAllHooks", "allowManagedHooksOnly"):
            raw = json.dumps({setting: True}).encode()
            self.path.write_bytes(raw)
            with self.assertRaisesRegex(InputError, "hooks_disabled_or_managed"):
                configure(self.root, *CLAUDE, "stage")
            self.assertEqual(self.path.read_bytes(), raw)
            self.assertFalse(self.backup.exists())

    def test_duplicate_guard_is_reported_instead_of_installing_again(self):
        group = {"hooks": [handler(*CODEX)]}
        raw = json.dumps({"hooks": {"UserPromptSubmit": [group, group]}}).encode()
        with self.assertRaisesRegex(InputError, "existing_guard_conflict"):
            plan(raw, *CODEX)

    def test_write_failure_is_recoverable(self):
        with patch("os.replace", side_effect=OSError("disk unavailable")):
            with self.assertRaises(OSError):
                configure(self.root, *CLAUDE, "stage")
        self.assertEqual(self.path.read_bytes(), ORIGINAL)
        self.assertEqual(configure(self.root, *CLAUDE, "rollback"), "already_restored")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_concurrent_setup_cannot_duplicate_entries(self):
        def stage(_):
            try:
                return configure(self.root, *CLAUDE, "stage")
            except FileExistsError:
                return "busy"

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(stage, range(12)))
        self.assertEqual(results.count("staged"), 1)
        configure(self.root, *CLAUDE, "rollback")
        self.assertEqual(self.path.read_bytes(), ORIGINAL)

    def test_live_names_are_never_selected(self):
        self.path.unlink()
        for filename in ("settings.json", "hooks.json", "config.toml"):
            (self.root / filename).write_bytes(b"{}")
        for provider, version in (CLAUDE, CODEX):
            with self.assertRaises(FileNotFoundError):
                configure(self.root, provider, version, "stage")
        self.assertTrue(all(path.read_bytes() == b"{}" for path in self.root.iterdir()))

    def test_reject_shared_files(self):
        target = self.root / "settings.json"
        try:
            os.link(self.path, target)
        except OSError:
            self.skipTest("Hard links unavailable")
        with self.assertRaisesRegex(InputError, "unsafe_fixture"):
            configure(self.root, *CLAUDE, "stage")
        self.assertEqual(target.read_bytes(), ORIGINAL)

    def test_only_isolated_observer_command(self):
        for provider, version in (CLAUDE, CODEX):
            command = handler(provider, version)
            self.assertEqual(command["type"], "command")
            self.assertEqual(command["timeout"], 3)
            self.assertNotIn("onFailure", command)
            self.assertNotIn("async", command)
            self.assertIn(sys.executable, command["command"])
            self.assertIn("-I", str(command))
            self.assertNotIn("preview", str(command))
            self.assertNotIn("Stop", str(plan(b"{}", provider, version)))
        with patch.object(sys, "executable", 'test"$example'):
            with self.assertRaises(ValueError):
                handler(*CODEX)
        with self.assertRaises(InputError):
            handler("claude", "9.9.9")
