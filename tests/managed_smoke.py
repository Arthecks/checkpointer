"""Manual, loopback-only test with isolated installed CLIs and no model backend."""
import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from checkpointer_guard.ai.managed import Protection, run
from checkpointer_guard.ai.models import Observation, Signal
from checkpointer_guard.ai.protection import OwnedLimits
from checkpointer_guard.render.checkpoints import inspect


class Fixture:
    account = "disposable"

    def __init__(self):
        self.changed = asyncio.Event()
        self.requests = 0
        self.reading = None

    async def stall(self, reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            size = next((int(h.split(b":")[1]) for h in headers.lower().splitlines()
                         if h.startswith(b"content-length:")), 0)
            if not 0 < size <= 1024*1024:
                return
            await reader.readexactly(size)
            self.requests += 1
            self.changed.set()
            await reader.read(1)
        except (OSError, EOFError):
            pass
        finally:
            writer.close()

    def read_owned(self, target):
        if self.requests != 1:
            return None
        if self.reading is None:
            now = datetime.now(timezone.utc)

            def window(name, used):
                signal = Signal(target.provider, "account", "owned-connection", "quota", "%", name)
                return Observation(signal, used, now, now + timedelta(hours=1))
            self.reading = OwnedLimits(target, now, window("five_hour", 15), window("seven_day", 73))
        return self.reading


async def exercise(provider, executable, root):
    fixture = Fixture()
    server = await asyncio.start_server(fixture.stall, "127.0.0.1", 0)
    async with server:
        url = "http://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
        env = {k: v for k, v in os.environ.items() if k.upper() in (
            "WINDIR", "SYSTEMROOT", "PATH", "COMSPEC", "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)")}
        env.update(dict.fromkeys(("TEMP", "TMP", "HOME", "USERPROFILE", "LOCALAPPDATA",
                                  "APPDATA", "CODEX_HOME", "CLAUDE_CONFIG_DIR"), str(root)))
        env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1",
                   HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
                   NO_PROXY="127.0.0.1", ANTHROPIC_BASE_URL=url, ANTHROPIC_API_KEY="fixture",
                   OPENAI_BASE_URL=url+"/v1", OPENAI_API_KEY="fixture")
        (root/"config.toml").write_text(
            'model = "gpt-5.4"\nmodel_provider = "fixture"\n[model_providers.fixture]\n'
            f'name = "fixture"\nbase_url = "{url}/v1"\nwire_api = "responses"\n'
            '[analytics]\nenabled = false\n')
        source = root/"saved.txt"
        source.write_bytes(b"fixture")
        policy = Protection(source, root/"backups", 73, enabled=True)
        result = await asyncio.wait_for(run(
            provider, executable, "local test", cwd=root, env=env, authority=fixture,
            policy=policy, approve_request=True), 20)
        print(provider, result, "loopback requests", fixture.requests)
        if (fixture.requests != 1 or result.outcome != "interrupted"
                or not result.acknowledged or not result.terminal_abort
                or inspect(result.checkpoint) != "verified"
                or (result.checkpoint/"project").read_bytes() != b"fixture"):
            raise RuntimeError("Isolated interruption not verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--claude", required=True, type=Path)
    parser.add_argument("--codex", required=True, type=Path)
    for name, binary in vars(parser.parse_args()).items():
        with TemporaryDirectory() as directory:
            asyncio.run(exercise(name, binary, Path(directory).resolve()))
