"""Two isolated Python peers emulate protocol outcomes and exit normally on EOF."""

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from checkpointer_guard.ai.interrupt.rehearsal import Reading, Rehearsal, Target
from checkpointer_guard.ai.simulation import demo_capture
from checkpointer_guard.cli import main
from checkpointer_guard.core import snapshot


PEER = """
import json, os, sys
request = sys.stdin.readline()
if request:
    assert os.path.isfile("verified")
    provider = sys.argv[1]
    if provider == "codex":
        request = json.loads(request)
        assert request["method"] == "turn/interrupt"
        assert request["params"] == {"threadId": "session", "turnId": "turn"}
        print(json.dumps({"id": request["id"], "result": {}}))
        print(json.dumps({"method": "turn/completed", "params": {
            "threadId": "session", "turn": {"id": "turn", "status": "interrupted"}}}))
    else:
        assert json.loads(request) == "interrupt()"
        print(json.dumps({"type": "result", "session_id": "session",
                          "terminal_reason": "aborted_streaming"}))
    assert sys.stdin.readline() == ""
"""


class IsolatedTests(unittest.TestCase):
    def test_owned_peer_receives_one_request_after_saved_copy(self):
        for provider, surface in (("codex", "app-server-v2"), ("claude", "python-sdk-stream")):
            with self.subTest(provider=provider), TemporaryDirectory() as directory:
                root = Path(directory)
                env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
                env.update(HOME=directory, USERPROFILE=directory, TEMP=directory, TMP=directory)
                source = root / "work.txt"
                source.write_bytes(b"synthetic saved progress")
                windows, capture = demo_capture(provider, 100, datetime.now(timezone.utc),
                                                datetime.now(timezone.utc))
                with subprocess.Popen([sys.executable, "-I", "-S", "-B", "-c", PEER, provider],
                                      cwd=root, env=env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as peer:
                    target = Target(provider, surface, "fixture", "session", "turn", peer.pid)
                    plan = Rehearsal(target, windows)

                    def read():
                        active = target if peer.poll() is None else None
                        return Reading(active, target, capture, True)

                    def save():
                        copy = snapshot(source, root / "copies")
                        if copy.read_bytes() != source.read_bytes():
                            return False
                        (root / "verified").touch()
                        return True

                    specimen = plan.request(read, checkpoint=save)
                    self.assertIsNotNone(specimen)
                    self.assertIsNone(plan.request(read, checkpoint=save))
                    output, errors = peer.communicate(json.dumps(specimen).encode() + b"\n", timeout=5)
                    self.assertEqual((peer.returncode, errors), (0, b""))
                    for record in output.splitlines():
                        plan.receive(target, json.loads(record))
                    self.assertEqual(plan.summary()["outcome"], "interrupted")
                    self.assertFalse(plan.summary()["enforced"])
                    self.assertEqual(len(list((root / "copies").iterdir())), 1)
                    self.assertEqual(source.read_bytes(), b"synthetic saved progress")

    def test_cli_no_external_actions_or_wire_payload(self):
        with patch("subprocess.Popen") as launch, patch("os.kill") as signal, \
                patch("socket.socket") as network:
            for provider, flags, expected in [
                ("codex", [], "no_verified_controller"),
                ("codex", ["--simulate-used", "100"], "would_request"),
                ("claude", ["--simulate-used", "90", "--safety-margin-percent", "10"], "would_request"),
                ("codex", ["--simulate-used", "100", "--age-seconds", "300"], "stale"),
                ("claude", ["--simulate-used", "100", "--surface", "post-tool-batch"], "boundary_only"),
                ("claude", ["--simulate-used", "100", "--surface", "external-cli"], "unsupported"),
            ]:
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(main(["interrupt-check", "--provider", provider, *flags]), 0)
                data = json.loads(stdout.getvalue())
                self.assertEqual(data["outcome"], expected)
                self.assertEqual(data["would_interrupt"], expected == "would_request")
                self.assertFalse(data["sent"] or data["enforced"])
                self.assertFalse({"method", "continue", "params", "pid", "account"} & data.keys())
            launch.assert_not_called()
            signal.assert_not_called()
            network.assert_not_called()
