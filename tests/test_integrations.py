"""Integration detection, Claude status line bridge and Codex selection. Temporary files only."""
from datetime import datetime, timedelta, timezone
import ast
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from checkpointer_guard import integrations as hub
from checkpointer_guard.ai.adapters import claude_statusline, codex, local
from checkpointer_guard.ai.adapters.common import InputError
from checkpointer_guard.desktop import integrations_ui
from checkpointer_guard.desktop.data import Settings
from checkpointer_guard.desktop.language import TR

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
PRIMARY = "019b1000-0000-7000-8000-000000000001"
CHILD = "019b1000-0000-7000-8000-000000000002"


def token_line(when, rates):
    return json.dumps({"timestamp": when.isoformat().replace("+00:00", "Z"), "type": "event_msg",
                       "payload": {"type": "token_count", "info": None, "rate_limits": rates}},
                      separators=(",", ":"))


def write_rollout(home, sid, when, rates, source="vscode", extra=None):
    folder = home / "sessions" / when.strftime("%Y/%m/%d")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"rollout-{when.strftime('%Y-%m-%dT%H-%M-%S')}-{sid}.jsonl"
    meta = {"id": sid, "source": source, **(extra or {})}
    path.write_text(json.dumps({"type": "session_meta", "payload": meta}) + "\n" + token_line(when, rates) + "\n")
    os.utime(path, ns=(int(when.timestamp() * 1e9),) * 2)
    return path


WINDOWS = {"limit_id": "codex", "primary": {"used_percent": 42, "window_minutes": 300, "resets_at": int(NOW.timestamp()) + 3600},
           "secondary": {"used_percent": 12, "window_minutes": 10080, "resets_at": int(NOW.timestamp()) + 86400}}


class CodexSelection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def test_newer_subagent_rollout_does_not_hide_primary(self):
        write_rollout(self.home, PRIMARY, NOW - timedelta(minutes=2), WINDOWS)
        write_rollout(self.home, CHILD, NOW - timedelta(minutes=1), WINDOWS, source={"subagent": {}},
                      extra={"parentThreadId": PRIMARY})
        result = local._read(self.home, NOW, simulation=True)
        self.assertEqual(result.observed_at, NOW - timedelta(minutes=2))
        self.assertTrue(any(o.signal.metric == "quota" for o in result.observations))

    def test_only_children_or_tied_primaries_are_refused(self):
        write_rollout(self.home, CHILD, NOW, WINDOWS, extra={"parentThreadId": PRIMARY})
        with self.assertRaisesRegex(InputError, "no_recent_rollout"):
            local._read(self.home, NOW, simulation=True)
        write_rollout(self.home, PRIMARY, NOW - timedelta(minutes=3), WINDOWS)
        write_rollout(self.home, "019b1000-0000-7000-8000-000000000003", NOW - timedelta(minutes=3), WINDOWS)
        with self.assertRaisesRegex(InputError, "ambiguous_rollout"):
            local._read(self.home, NOW, simulation=True)

    def test_bound_thread_still_rejects_subagent(self):
        write_rollout(self.home, PRIMARY, NOW, WINDOWS, source={"subagent": {}})
        with self.assertRaises(InputError):
            local._read(self.home, NOW, simulation=True, thread=PRIMARY)

    def test_reached_limit_is_reported_without_windows(self):
        rates = {"limit_id": "premium", "primary": None, "secondary": None,
                 "rate_limit_reached_type": "workspace_owner_credits_depleted"}
        result = codex.rollout_event(token_line(NOW, rates).encode(), simulation=True)
        self.assertEqual(result.limit_reached, "workspace_owner_credits_depleted")
        self.assertFalse([o for o in result.observations if o.signal.metric == "quota"])
        status, steps = hub.diagnose("codex", lambda name: result)
        self.assertEqual(status, "limit_reached")
        self.assertTrue(steps)
        rates["rate_limit_reached_type"] = "C:\\Users\\someone"
        self.assertIsNone(codex.rollout_event(token_line(NOW, rates).encode(), simulation=True).limit_reached)


class ClaudeSurface(unittest.TestCase):
    def test_desktop_app_without_quota_is_explained(self):
        from checkpointer_guard.ai.adapters.common import Capture
        capture = Capture("claude", "local", NOW, surface="desktop")
        self.assertEqual(hub.diagnose("claude", lambda name: capture), ("desktop_app", [hub.DESKTOP_HINT]))
        capture.surface = "terminal"
        self.assertEqual(hub.diagnose("claude", lambda name: capture)[0], "no_quota")


class ClaudeBridge(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.settings = self.root / ".claude" / "settings.json"
        self.backups = self.root / "backups"
        self.command = '"C:/Users/x/AppData/Local/Programs/Checkpointer/Checkpointer.exe" --claude-statusline'

    def test_connect_preserves_settings_and_disconnect_removes_only_bridge(self):
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"theme": "dark", "permissions": {"allow": ["Read"]}}))
        self.assertEqual(hub.bridge_state(self.settings), "absent")
        self.assertEqual(hub.connect_claude(self.command, self.backups, self.settings), "connected")
        data = json.loads(self.settings.read_text())
        self.assertEqual(data["theme"], "dark")
        self.assertEqual(data["permissions"], {"allow": ["Read"]})
        self.assertEqual(data["statusLine"]["command"], self.command)
        self.assertEqual(len(list(self.backups.iterdir())), 1)
        self.assertEqual(hub.disconnect_claude(self.backups, self.settings), "absent")
        self.assertEqual(json.loads(self.settings.read_text()), {"theme": "dark", "permissions": {"allow": ["Read"]}})

    def test_uninstall_removes_only_checkpointer_parts(self):
        hook = self.command.replace("--claude-statusline", "--claude-hook")
        foreign = {"matcher": "rate_limit", "hooks": [{"type": "command", "command": "notify-me"}]}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps({"theme": "dark", "hooks": {"StopFailure": [foreign]}}))
        mods = self.root / ".claude" / "skills"
        (mods / "other-skill").mkdir(parents=True)
        (mods / "other-skill" / "SKILL.md").write_text("keep")
        hub.connect_claude(self.command, self.backups, self.settings)
        hub.connect_hook(hook, self.backups, self.settings)
        feed = (self.root / "claude-usage.json").resolve()
        self.assertEqual(hub.connect_mod(feed, mods / hub.MOD_NAME), "connected")
        result = hub.remove_claude(self.backups, self.settings, mods / hub.MOD_NAME)
        self.assertEqual(result, {"alert": "absent", "status_line": "absent", "mod": "absent"})
        self.assertEqual(json.loads(self.settings.read_text()), {"theme": "dark", "hooks": {"StopFailure": [foreign]}})
        self.assertEqual([p.name for p in mods.iterdir()], ["other-skill"])
        self.assertEqual((mods / "other-skill" / "SKILL.md").read_text(), "keep")
        # Nothing of ours left: a second run changes nothing.
        before = len(list(self.backups.iterdir()))
        self.assertEqual(hub.remove_claude(self.backups, self.settings, mods / hub.MOD_NAME),
                         {"alert": "absent", "status_line": "absent", "mod": "absent"})
        self.assertEqual(len(list(self.backups.iterdir())), before)

    def test_existing_status_line_and_invalid_file_are_left_alone(self):
        self.settings.parent.mkdir()
        other = {"statusLine": {"type": "command", "command": "my-formatter"}}
        self.settings.write_text(json.dumps(other))
        self.assertEqual(hub.bridge_state(self.settings), "other")
        with self.assertRaisesRegex(InputError, "status_line_in_use"):
            hub.connect_claude(self.command, self.backups, self.settings)
        self.assertEqual(hub.disconnect_claude(self.backups, self.settings), "other")
        self.assertEqual(json.loads(self.settings.read_text()), other)
        self.settings.write_text("{not json")
        self.assertEqual(hub.bridge_state(self.settings), "invalid")
        with self.assertRaises(ValueError):
            hub.connect_claude(self.command, self.backups, self.settings)
        self.assertEqual(self.settings.read_text(), "{not json")
        self.assertFalse(self.backups.exists())

    def test_missing_settings_file_is_created(self):
        self.assertEqual(hub.connect_claude(self.command, self.backups, self.settings), "connected")
        with self.assertRaises(InputError):
            hub.connect_claude("other-command", self.backups, self.settings)

    def test_command_uses_launcher_when_packaged(self):
        exe = self.root / "Checkpointer.exe"
        exe.write_bytes(b"MZ")
        with patch.dict(os.environ, CHECKPOINTER_LAUNCHER=str(exe)):
            command = hub.bridge_command()
        self.assertEqual(command, f'"{exe.as_posix()}" --claude-statusline')
        with patch.dict(os.environ, CHECKPOINTER_LAUNCHER="relative.exe"):
            self.assertNotIn("relative.exe", hub.bridge_command() or "")


class StatusLine(unittest.TestCase):
    def test_line_format(self):
        self.assertEqual(claude_statusline.line({}), "Checkpointer")
        self.assertEqual(claude_statusline.line({"five_hour": {"used_percentage": "42.4"},
                                                 "seven_day": {"used_percentage": "12"}}),
                         "Checkpointer \u00b7 5h 42% \u00b7 7d 12%")
        self.assertEqual(claude_statusline.line({"five_hour": {"used_percentage": "nan"}}), "Checkpointer")

    def test_invalid_input_still_prints_name(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("checkpointer_guard.desktop.data.config_path", return_value=Path(tmp) / "desktop.json"), \
                patch("sys.stdin") as stdin, patch("sys.stdout") as stdout:
            stdin.buffer = io.BytesIO(b"not json")
            stdout.buffer = io.BytesIO()
            claude_statusline.main()
            self.assertEqual(stdout.buffer.getvalue(), "Checkpointer\n".encode())
            self.assertFalse((Path(tmp) / "claude-limits.json").exists())


class SettingsAndText(unittest.TestCase):
    def test_integration_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "desktop.json"
            Settings(setup_done=True, blender=str(Path(tmp) / "blender.exe")).save(path)
            loaded = Settings.load(path)
            self.assertTrue(loaded.setup_done)
            self.assertTrue(loaded.blender.endswith("blender.exe"))
        for bad in (dict(setup_done="yes"), dict(blender="relative/blender.exe"), dict(blender=1)):
            with self.assertRaises(ValueError):
                Settings(**bad)

    def test_turkish_copy_for_every_hint_and_sheet(self):
        texts = set(hub.HINTS.values()) | {hub.DESKTOP_HINT, hub.CLAUDE_LIMIT_HINT, hub.ALERT_STEP, hub.MOD_STEP}
        source = Path(integrations_ui.__file__).read_text(encoding="utf-8")
        hub_source = Path(hub.__file__).read_text(encoding="utf-8")
        texts |= {m for m in re.findall(r'insert\(0, "([^"]+)"\)', hub_source)}
        texts |= {m for m in re.findall(r'steps = \["([^"]+)"\]', hub_source)}
        texts |= set(re.findall(r'(?:inform|Sheet)\(self, "([^"]+)"', source))
        texts |= set((ast.literal_eval('"' + m + '"') for m in re.findall(r'self\.(?:tr|verdict)\("([^"]+)"[,)]', source)))
        texts |= set(re.findall(r'record\("Settings", "([^"]+)"', source))
        texts |= set(re.findall(r'"([^"]+)",\s*self\.connect_', source))
        texts |= set(re.findall(r'return "([^"]+)"', source.split("def verdict")[1].split("def summary")[0]))
        missing = sorted(t for t in texts if t not in TR and t not in ("Claude Code", "Codex", "Blender"))
        self.assertEqual(missing, [])

    def test_survey_without_clients(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(hub, "_home", return_value=Path(tmp)), \
                patch.dict(os.environ, {"PATH": "", "APPDATA": "", "LOCALAPPDATA": "", "ProgramFiles": tmp,
                                        "ProgramW6432": tmp, "ProgramFiles(x86)": tmp, "CLAUDE_CONFIG_DIR": "",
                                        "CODEX_HOME": ""}), \
                patch.object(hub, "_registry_blender", return_value=[]):
            claude, codex_status, blender = hub.survey(lambda name: (_ for _ in ()).throw(FileNotFoundError()))
        self.assertFalse(claude.installed or codex_status.installed or blender.installed)
        self.assertEqual(claude.connection, "not_needed")  # nothing to connect without the client
        self.assertFalse(any("status line" in step for step in claude.steps))
        self.assertEqual(codex_status.data, "missing")
        self.assertTrue(blender.steps)

    def test_per_user_blender_is_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Programs" / "Blender Foundation" / "Blender 4.5" / "blender.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            with patch.dict(os.environ, {"PATH": "", "LOCALAPPDATA": tmp, "ProgramFiles": "", "ProgramW6432": "",
                                         "ProgramFiles(x86)": ""}), \
                    patch.object(hub, "_registry_blender", return_value=[]), patch.object(hub.os, "name", "nt"):
                found = hub.detect_blender()
        self.assertEqual([Path(p).name for p in found.locations], ["blender.exe"])

    def test_recommended_setup_asks_once(self):
        """With ask=False the wizard's single confirmation stands in: no further sheet, no success notice."""
        class Fake:
            notices = []
            def tr(self, key, **fields): return key.format(**fields) if fields else key
            def record(self, *a): pass
            def inform(self, *a): self.notices.append(a)
            def settings_label(self): return "settings.json"
            def backups(self): return Path("backups")
        fake = Fake()
        UI = integrations_ui.IntegrationsUI
        with patch.object(integrations_ui, "Sheet", side_effect=AssertionError("asked again")), \
                patch.object(hub, "connect_mod"), patch.object(hub, "connect_claude"), \
                patch.object(hub, "connect_hook"), patch.object(hub, "bridge_command", return_value="x"), \
                patch.object(hub, "hook_command", return_value="x"), \
                patch.object(hub, "mod_folder", return_value=Path.home() / ".claude" / "skills" / "m"):
            self.assertTrue(UI.connect_mod(fake, ask=False))
            self.assertTrue(UI.connect_claude(fake, ask=False))
            self.assertTrue(UI.connect_alert(fake, ask=False))
        self.assertEqual(fake.notices, [])


class QuotaIndicator(unittest.TestCase):
    def look(self, state, value, limit=None, age=0):
        from types import SimpleNamespace
        from checkpointer_guard.desktop.views import Views, GREY, ORANGE, RED
        capture = SimpleNamespace(limit_reached=limit, surface=None,
                                  observed_at=datetime.now(timezone.utc) - timedelta(minutes=age))
        fake = SimpleNamespace(captures={"claude": capture}, prefs=Settings(language="en"),
                               tr=lambda key, **f: key.format(**f) if f else key)
        row = {"state": state, "value": value} if state else None
        kind, color, label, shown = Views.quota_look(fake, "claude", row, "#provider")
        return kind, {GREY: "grey", ORANGE: "orange", RED: "red"}.get(color, color), label, shown

    def test_each_state_has_its_colour_and_mark(self):
        self.assertEqual(self.look("ok", 42), ("ok", "#provider", "Ok", 42.0))
        self.assertEqual(self.look("warn", 85)[:2], ("warn", "orange"))
        self.assertEqual(self.look("stop", 95)[:2], ("warn", "orange"))
        self.assertEqual(self.look("stop", 100)[:3], ("limit", "red", "Limit reached"))
        self.assertEqual(self.look(None, None, limit="rate_limit")[:3], ("limit", "red", "Limit reached"))
        # A blocked client sends nothing new: an older report carries its time, and after 5 hours is not current.
        kind, color, label, _ = self.look(None, None, limit="workspace_owner_credits_depleted", age=30)
        self.assertEqual((kind, color), ("limit", "red"))
        self.assertRegex(label, r"^Limit reached · \d\d:\d\d$")
        kind, color, label, shown = self.look(None, None, limit="workspace_owner_credits_depleted", age=13*60)
        self.assertEqual((kind, color, shown), ("none", "grey", None))
        self.assertTrue(label.startswith("Limit reported ") and label.endswith(" · not current"))
        self.assertEqual(self.look(None, None), ("none", "grey", "Unavailable", None))
        self.assertEqual(self.look("unknown", None)[:2], ("none", "grey"))

    def test_stale_keeps_last_value_and_its_time_but_never_looks_current(self):
        kind, color, label, shown = self.look("stale", 63, age=25)
        self.assertEqual((kind, color, shown), ("stale", "grey", 63.0))
        self.assertTrue(label.startswith("Stale · updated "))
        self.assertRegex(label, r"\d\d:\d\d$")


class LimitAlert(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.settings = self.root / ".claude" / "settings.json"
        self.backups = self.root / "backups"
        self.feed = self.root / "data" / "claude-events.json"
        self.command = '"C:/Programs/Checkpointer/Checkpointer.exe" --claude-hook'

    def test_hook_keeps_other_hooks_and_removes_only_its_own(self):
        from checkpointer_guard.ai.adapters.common import InputError
        other = {"matcher": "rate_limit", "hooks": [{"type": "command", "command": "notify-me"}]}
        start = {"theme": "dark", "hooks": {"StopFailure": [other], "Stop": [{"hooks": [{"type": "command", "command": "x"}]}]}}
        self.settings.parent.mkdir()
        self.settings.write_text(json.dumps(start))
        self.assertEqual(hub.hook_state(self.settings), "absent")
        self.assertEqual(hub.connect_hook(self.command, self.backups, self.settings), "connected")
        self.assertEqual(hub.connect_hook(self.command, self.backups, self.settings), "connected")
        data = json.loads(self.settings.read_text())
        self.assertEqual(len(data["hooks"]["StopFailure"]), 2)
        self.assertEqual(data["hooks"]["StopFailure"][1]["matcher"], "rate_limit")
        self.assertEqual(hub.disconnect_hook(self.backups, self.settings), "absent")
        self.assertEqual(json.loads(self.settings.read_text()), start)
        self.assertEqual(len(list(self.backups.iterdir())), 2)
        self.settings.write_text(json.dumps({"hooks": {"StopFailure": {"bad": 1}}}))
        self.assertEqual(hub.hook_state(self.settings), "invalid")
        with self.assertRaises(InputError):
            hub.connect_hook(self.command, self.backups, self.settings)
        with self.assertRaises(InputError):
            hub.connect_hook("other", self.backups, self.settings)

    def test_empty_hooks_are_removed_entirely(self):
        hub.connect_hook(self.command, self.backups, self.settings)
        hub.disconnect_hook(self.backups, self.settings)
        self.assertEqual(json.loads(self.settings.read_text()), {})

    def test_recorder_keeps_only_time_and_expires(self):
        from checkpointer_guard.ai.adapters import claude_hook
        event = {"session_id": PRIMARY, "transcript_path": "C:/private/x.jsonl", "hook_event_name": "StopFailure",
                 "error": "rate_limit", "error_details": "429 Too Many Requests",
                 "last_assistant_message": "API Error: Rate limit reached"}
        self.assertIsNone(claude_hook.record(json.dumps(dict(event, error="server_error")).encode(), self.feed))
        self.assertFalse(self.feed.exists())
        claude_hook.record(json.dumps(event).encode(), self.feed, now=NOW)
        self.assertEqual(json.loads(self.feed.read_text()), {"schema": 1, "limit_reached_at": int(NOW.timestamp())})
        self.assertEqual(claude_hook.limit_reached_at(self.feed, NOW + timedelta(hours=4)), NOW)
        self.assertIsNone(claude_hook.limit_reached_at(self.feed, NOW + timedelta(hours=5, seconds=1)))
        self.assertIsNone(claude_hook.limit_reached_at(self.feed, NOW - timedelta(minutes=1)))
        with self.assertRaises(InputError):
            claude_hook.record(json.dumps(dict(event, session_id="../x")).encode(), self.feed)

    def test_reader_clears_alert_after_a_later_reply(self):
        from checkpointer_guard.ai.adapters import claude_hook
        from checkpointer_guard.ai.adapters.common import Capture
        from checkpointer_guard.desktop import data
        feed = self.root / "data" / "claude-limits.json"
        stopped = datetime.now(timezone.utc) - timedelta(minutes=10)
        claude_hook.record(json.dumps({"session_id": PRIMARY, "hook_event_name": "StopFailure",
                                       "error": "rate_limit"}).encode(), self.feed, now=stopped)
        for observed, expected in ((stopped - timedelta(minutes=1), "rate_limit"), (stopped + timedelta(minutes=1), None)):
            with patch.object(data.claude_local, "read_claude", return_value=Capture("claude", "local", observed)):
                capture = data.read_provider("claude", feed=feed, cache={})
            self.assertEqual(getattr(capture, "limit_reached", None), expected)
            if expected:
                self.assertEqual(hub.diagnose("claude", lambda name: capture), ("limit_reached", [hub.CLAUDE_LIMIT_HINT]))
        with patch.object(data.claude_local, "read_claude", side_effect=InputError("no_recent_reply")):
            self.assertEqual(data.read_provider("claude", feed=feed, cache={}).limit_reached, "rate_limit")


class UsageMod(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.feed = self.root / "data" / "claude-usage.json"
        self.feed.parent.mkdir()
        self.folder = self.root / ".claude" / "skills" / hub.MOD_NAME

    def write(self, observed, windows=None, **extra):
        windows = windows or {"five_hour": {"used_percentage": 23.5, "resets_at": int(observed.timestamp()) + 3600},
                              "seven_day": {"used_percentage": 41, "resets_at": None}}
        self.feed.write_text(json.dumps(dict({"schema": 1, "source": "claude-code-mod",
                                              "observed_at": int(observed.timestamp()), "windows": windows}, **extra)))

    def test_reader_accepts_only_the_mod_shape(self):
        from checkpointer_guard.ai.adapters import claude_mod
        self.write(NOW)
        capture = claude_mod.read(self.feed, NOW)
        quota = sorted((o.signal.window, str(o.value)) for o in capture.observations if o.signal.metric == "quota")
        self.assertEqual(quota, [("five_hour", "23.5"), ("seven_day", "41")])
        self.assertEqual((capture.origin, capture.observed_at), ("local", NOW))
        self.write(NOW, {"five_hour": {"used_percentage": "x", "resets_at": None}})
        self.assertIsNone(claude_mod.read(self.feed, NOW))
        self.write(NOW, {"monthly": {"used_percentage": 1, "resets_at": None}})
        self.assertIsNone(claude_mod.read(self.feed, NOW))
        self.write(NOW, session_id=PRIMARY)
        self.assertIsNone(claude_mod.read(self.feed, NOW))
        self.write(NOW + timedelta(minutes=5))
        self.assertIsNone(claude_mod.read(self.feed, NOW))

    def test_measurement_is_dated_by_itself_and_ages_out(self):
        from checkpointer_guard.ai.adapters.common import Capture
        from checkpointer_guard.desktop import data
        now = datetime.now(timezone.utc).replace(microsecond=0)
        limits = self.feed.with_name("claude-limits.json")
        for measured, reply, fresh in ((now, now - timedelta(seconds=5), True),
                                       (now - timedelta(hours=1), now, False)):
            self.write(measured)
            with patch.object(data.claude_local, "read_claude",
                              return_value=Capture("claude", "local", reply, surface="desktop")):
                capture = data.read_provider("claude", feed=limits, cache={})
            self.assertEqual(capture.observed_at, measured)
            row, _ = data.usage(capture, Settings(), "5h")
            if fresh:
                self.assertEqual(hub.diagnose("claude", lambda name: capture), ("ok", []))
                self.assertEqual(row["state"], "ok")
            else:  # An hour-old measurement is never shown as current.
                self.assertNotEqual(row["state"] if row else None, "ok")

    def test_install_update_and_remove_only_its_own_files(self):
        self.assertEqual(hub.mod_state(self.folder), "absent")
        self.assertEqual(hub.connect_mod(self.feed, self.folder), "connected")
        self.assertEqual(json.loads((self.folder / "target.json").read_text())["feed"], self.feed.as_posix())
        (self.folder / "hooks" / "register.ts").write_text("// older")
        self.assertEqual(hub.mod_state(self.folder), "outdated")
        self.assertEqual(hub.connect_mod(self.feed, self.folder), "connected")
        (self.folder / "notes.txt").write_text("user file")
        # A file the user added keeps the folder; without the manifest it is no longer ours.
        self.assertEqual(hub.disconnect_mod(self.folder), "other")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["notes.txt"])
        with self.assertRaises(InputError):
            hub.connect_mod("relative/claude-usage.json", self.root / "x" / hub.MOD_NAME)

    def test_foreign_folder_is_never_replaced(self):
        manifest = self.folder / ".claude-plugin" / "plugin.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"name": "someone-else"}))
        self.assertEqual(hub.mod_state(self.folder), "other")
        with self.assertRaises(InputError):
            hub.connect_mod(self.feed, self.folder)
        self.assertEqual(hub.disconnect_mod(self.folder), "other")
        self.assertEqual(json.loads(manifest.read_text()), {"name": "someone-else"})

    def test_mod_source_stays_within_its_boundary(self):
        source = hub.mod_source()
        self.assertIsNotNone(source)
        code = (source / "hooks" / "register.ts").read_text(encoding="utf-8")
        calls = set(re.findall(r"\$\.([a-z]+\.[a-zA-Z]+)", code))
        self.assertEqual(calls, {"fs.read", "fs.write", "fs.rename", "clock.now", "plugin.root"})
        self.assertEqual(re.findall(r"on\('([a-z.]+)'", code), ["session.measure"])
        body = code.split("export const register")[1].lower()
        for word in ("fetch", "token", "oauth", "$.model", "$.process", "$.session.messages", "transcript"):
            self.assertNotIn(word, body)
        build = (Path(hub.__file__).parents[2] / "packaging" / "windows" / "build.py").read_text(encoding="utf-8")
        self.assertIn('"claude_mod" in rel.parts', build)
