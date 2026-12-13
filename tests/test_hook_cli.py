"""Check the boundary between user reports and host command callbacks."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checkpointer_guard.ai.hooks.setup import FILES, MODULE
from checkpointer_guard.cli import main

CLIENTS = (("claude", "2.1.330"), ("claude", "2.1.345"), ("codex", "0.177.1"))


def invoke(*args, code=0):
    with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
        actual = main(list(args))
    if actual != code or err.getvalue():
        raise AssertionError((actual, err.getvalue()))
    return json.loads(out.getvalue())


class HookCommandTests(unittest.TestCase):
    def test_default_is_disabled_for_every_pin(self):
        for provider, version in CLIENTS:
            data = invoke("hook-check", "--provider", provider, "--client-version", version)
            self.assertTrue(data["version_pinned"])
            self.assertEqual(data["mode"], "dry-run")
            self.assertEqual(data["protection"], "disabled")
            self.assertEqual(data["reason"], "no_verified_binding")
            self.assertEqual(data["origin"], "none")
            self.assertFalse(data["live_verified"] or data["enforced"] or data["would_block"])

    def test_simulation_never_emits_a_host_decision(self):
        for provider, version in CLIENTS:
            for used, age, state in ((100, 0, "stop"), (25, 0, "ok"), (100, 300, "stale")):
                data = invoke("hook-check", "--provider", provider, "--client-version", version,
                              "--simulate-used", str(used), "--age-seconds", str(age))
                self.assertEqual(data["quota_state"], state)
                self.assertEqual(data["origin"], "simulation")
                self.assertEqual(data["would_block"], state == "stop")
                self.assertFalse(data["enforced"])
                for key in ("decision", "continue", "hookSpecificOutput", "additionalContext"):
                    self.assertNotIn(key, data)

    def test_unverified_version_and_invalid_flags(self):
        args = ["hook-check", "--provider", "codex", "--client-version", "99.0.0"]
        result = invoke(*args, "--simulate-used", "100")
        self.assertFalse(result["would_block"])
        self.assertEqual(result["reason"], "unverified_version")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main([*args, "--enable"])

    def test_cli_never_reads_live_sources_to_check_a_prompt(self):
        with patch("checkpointer_guard.ai.status.local.read_codex") as reader, \
                patch("subprocess.Popen") as launch, patch("socket.socket") as network:
            data = invoke("hook-check", "--provider", "codex", "--client-version", "0.177.1",
                          "--simulate-used", "90", "--safety-margin-percent", "10.5")
            self.assertTrue(data["would_block"])
            reader.assert_not_called()
            launch.assert_not_called()
            network.assert_not_called()

    def test_status_distinguishes_advice_from_protection(self):
        with patch("shutil.which", return_value=None):
            data = invoke("ai-status")
        for result in data["providers"].values():
            self.assertEqual(result["protection"], "disabled")
            self.assertEqual(result["protection_reason"], "no_verified_session_binding")

    def test_cli_setup_and_rollback_are_fixture_only(self):
        with TemporaryDirectory() as folder:
            for name, version in CLIENTS:
                args = ("hook-config", "--provider", name, "--client-version", version,
                        "--fixture-dir", folder)
                fixture = Path(folder) / FILES[name]
                fixture.write_bytes(b'{"example":"private"}')
                self.assertEqual(invoke(*args)["action"], "would_add")
                result = invoke(*args, "--stage")
                self.assertNotIn("private", repr(result))
                self.assertEqual(result["action"], "staged")
                self.assertFalse(result["enforced"])
                self.assertEqual(invoke(*args, "--rollback")["action"], "restored")
                self.assertEqual(fixture.read_bytes(), b'{"example":"private"}')

    def test_errors_are_fixed_and_do_not_echo_settings_or_paths(self):
        with TemporaryDirectory() as folder:
            args = ("hook-config", "--provider", "claude", "--client-version", "2.1.330",
                    "--fixture-dir", folder)
            self.assertEqual(invoke(*args, code=1)["error"], "fixture_unavailable")
            path = Path(folder) / FILES["claude"]
            path.write_bytes(b'{"private":')
            data = invoke(*args, "--stage", code=1)
            self.assertEqual(data["error"], "invalid_json")
            self.assertNotIn("private", repr(data))
            self.assertNotIn(folder, repr(data))

    def test_isolated_process_returns_no_output_or_files(self):
        # Launch only our own callback against synthetic input. No provider binary.
        with TemporaryDirectory() as folder:
            env = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR", "PATH") if key in os.environ}
            env.update(HOME=folder, USERPROFILE=folder, CODEX_HOME=folder, CLAUDE_CONFIG_DIR=folder,
                       PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
            for provider, version in CLIENTS:
                for name in ("UserPromptSubmit", "Stop"):
                    payload = {"hook_event_name": name, "session_id": "example",
                               "cwd": folder, "prompt": "private", "turn_id": "fixture",
                               "decision": "block", "enforce": True}
                    result = subprocess.run(
                        [sys.executable, "-B", "-m", MODULE, provider, version],
                        input=json.dumps(payload).encode(), cwd=folder, env=env,
                        timeout=10, capture_output=True,
                    )
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            self.assertEqual(list(Path(folder).iterdir()), [])
