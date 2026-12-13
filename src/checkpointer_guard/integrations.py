"""Detect local clients and manage the one optional connection Checkpointer can make.

Read-only detection never starts a client, sends a prompt or reads conversations.
The only writes are the Claude Code status line bridge and the StopFailure limit
alert hook, each made after explicit consent: the user settings file is backed up,
other keys and hooks are preserved, an existing status line is never replaced, and
removal only touches entries this module created.
No AI intervention is enabled here.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import NamedTemporaryFile

from .ai.adapters.common import InputError

MARKER = "--claude-statusline"
HOOK_MARKER = "--claude-hook"
MOD_NAME = "checkpointer-usage"
MOD_FILES = (".claude-plugin/plugin.json", "hooks/hooks.json", "hooks/register.ts")
MAX_SETTINGS = 1024 * 1024


@dataclass
class Status:
    name: str
    installed: bool = False
    locations: list = field(default_factory=list)
    data: str = "unknown"          # ok, missing, error code
    connection: str = "not_needed"  # not_needed, absent, connected, other, invalid, unavailable
    alert: str = "not_needed"       # Claude StopFailure hook: absent, connected, invalid, unavailable
    mod: str = "not_needed"         # Claude Code usage mod: absent, connected, outdated, other, unavailable
    steps: list = field(default_factory=list)


def _home():
    return Path.home()


def _env_path(name):
    value = os.environ.get(name)
    return Path(value) if value and Path(value).is_absolute() else None


def _existing(paths):
    seen, found = set(), []
    for path in paths:
        try:
            if path and path.is_file() and str(path).lower() not in seen:
                seen.add(str(path).lower())
                found.append(path)
        except OSError:
            continue
    return found


def _on_path(names):
    """Executables on PATH. The current directory is never searched."""
    found = []
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not folder or not Path(folder).is_absolute():
            continue
        found += [Path(folder) / name for name in names]
    return _existing(found)


def _extensions(prefixes):
    paths = []
    for root in (_home() / ".vscode" / "extensions", _home() / ".cursor" / "extensions"):
        try:
            paths += [p for p in root.iterdir() if p.is_dir() and p.name.lower().startswith(prefixes)]
        except OSError:
            continue
    return sorted(paths)


def claude_config():
    return _env_path("CLAUDE_CONFIG_DIR") or _home() / ".claude"


def detect_claude():
    names = ["claude.exe", "claude.cmd", "claude"] if os.name == "nt" else ["claude"]
    appdata = _env_path("APPDATA")
    found = _on_path(names) + _existing([_home() / ".local" / "bin" / n for n in names] +
                                        ([appdata / "npm" / "claude.cmd"] if appdata else []))
    found += _extensions(("anthropic.claude-code",))
    local = _env_path("LOCALAPPDATA")
    if local and (local / "AnthropicClaude").is_dir():
        found.append(local / "AnthropicClaude")
    projects = claude_config() / "projects"
    status = Status("claude", installed=bool(found) or projects.is_dir(), locations=found)
    status.connection = bridge_state()
    return status


def detect_codex():
    names = ["codex.exe", "codex.cmd", "codex"] if os.name == "nt" else ["codex"]
    appdata = _env_path("APPDATA")
    found = _on_path(names) + _existing([appdata / "npm" / "codex.cmd"] if appdata else [])
    found += _extensions(("openai.chatgpt", "openai.codex"))
    home = _env_path("CODEX_HOME") or _home() / ".codex"
    return Status("codex", installed=bool(found) or (home / "sessions").is_dir(), locations=found)


def _blender_version(path):
    match = re.search(r"(\d+\.\d+(?:\.\d+)?)", str(path.parent.name) + " " + str(path.parent))
    return match.group(1) if match else ""


def detect_blender():
    candidates = []
    if os.name == "nt":
        for env in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            base = _env_path(env)
            if base:
                try:
                    candidates += sorted((base / "Blender Foundation").glob("*/blender.exe"))
                except OSError:
                    pass
                candidates.append(base / "Steam" / "steamapps" / "common" / "Blender" / "blender.exe")
        local = _env_path("LOCALAPPDATA")  # per-user installs
        if local:
            try:
                candidates += sorted((local / "Programs" / "Blender Foundation").glob("*/blender.exe"))
            except OSError:
                pass
        candidates += _registry_blender()
    else:
        candidates += [Path("/Applications/Blender.app/Contents/MacOS/Blender"), Path("/usr/bin/blender"),
                       Path("/snap/bin/blender")]
    found = _existing(candidates + _on_path(["blender.exe"] if os.name == "nt" else ["blender"]))
    return Status("blender", installed=bool(found), locations=found)


def _registry_blender():
    try:
        import winreg
    except ImportError:
        return []
    found = []
    roots = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    try:
                        with winreg.OpenKey(key, winreg.EnumKey(key, i)) as item:
                            name = winreg.QueryValueEx(item, "DisplayName")[0]
                            if isinstance(name, str) and name.lower().startswith("blender"):
                                location = winreg.QueryValueEx(item, "InstallLocation")[0]
                                if isinstance(location, str) and location:
                                    found.append(Path(location) / "blender.exe")
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def blender_label(path):
    version = _blender_version(Path(path))
    return f"Blender {version}" if version else "Blender"


# ---------- Claude Code status line bridge ----------

def settings_path():
    return claude_config() / "settings.json"


def bridge_command(marker=MARKER):
    """Command Claude Code runs for the bridge, or None if this build cannot provide one."""
    launcher = os.environ.get("CHECKPOINTER_LAUNCHER")
    if launcher and Path(launcher).is_absolute() and Path(launcher).is_file():
        return f'"{Path(launcher).as_posix()}" {marker}'
    script = Path(__file__).resolve().parents[2] / "Checkpointer.pyw"
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    if script.is_file() and python.is_file():
        return f'"{python.as_posix()}" -B "{script.as_posix()}" {marker}'
    return None


def hook_command():
    return bridge_command(HOOK_MARKER)


def _load_settings(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if path.is_symlink() or not path.is_file() or info.st_size > MAX_SETTINGS:
        raise InputError("unsafe_settings")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise InputError("invalid_settings")
    return data


def bridge_state(path=None):
    path = path or settings_path()
    try:
        data = _load_settings(path)
    except (InputError, OSError, ValueError):
        return "invalid"
    line = data.get("statusLine")
    if line is None:
        return "absent"
    command = line.get("command") if isinstance(line, dict) else None
    return "connected" if isinstance(command, str) and MARKER in command else "other"


def _write_settings(path, data, backups):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backups.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target, n = backups / f"claude-settings-{stamp}.json", 1
        while target.exists():  # Never overwrite an earlier backup, e.g. the original settings.
            n += 1
            target = backups / f"claude-settings-{stamp}-{n}.json"
        shutil.copy2(path, target)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as out:
        tmp = Path(out.name)
        out.write(text)
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def connect_claude(command, backups, path=None):
    """Add the bridge as the user status line. Never replaces another status line."""
    path = path or settings_path()
    if not command or MARKER not in command:
        raise InputError("bridge_unavailable")
    data = _load_settings(path)
    state = bridge_state(path)
    if state == "other":
        raise InputError("status_line_in_use")
    data["statusLine"] = {"type": "command", "command": command, "padding": 0}
    _write_settings(path, data, backups)
    return bridge_state(path)


def disconnect_claude(backups, path=None):
    """Remove only the status line this module added."""
    path = path or settings_path()
    if bridge_state(path) != "connected":
        return bridge_state(path)
    data = _load_settings(path)
    data.pop("statusLine", None)
    _write_settings(path, data, backups)
    return bridge_state(path)


# ---------- Claude Code limit alert hook ----------

def _ours(entry):
    hooks = entry.get("hooks") if isinstance(entry, dict) else None
    return (isinstance(hooks, list) and bool(hooks) and all(
        isinstance(h, dict) and isinstance(h.get("command"), str) and HOOK_MARKER in h["command"] for h in hooks))


def hook_state(path=None):
    path = path or settings_path()
    try:
        data = _load_settings(path)
    except (InputError, OSError, ValueError):
        return "invalid"
    hooks = data.get("hooks", {})
    entries = hooks.get("StopFailure", []) if isinstance(hooks, dict) else None
    if not isinstance(entries, list):
        return "invalid"
    return "connected" if any(_ours(e) for e in entries) else "absent"


def connect_hook(command, backups, path=None):
    """Add a StopFailure hook for rate_limit. Other hooks stay untouched."""
    path = path or settings_path()
    if not command or HOOK_MARKER not in command:
        raise InputError("bridge_unavailable")
    data = _load_settings(path)
    state = hook_state(path)
    if state == "invalid":
        raise InputError("invalid_settings")
    if state == "connected":
        return state
    hooks = data.setdefault("hooks", {})
    hooks.setdefault("StopFailure", []).append(
        {"matcher": "rate_limit", "hooks": [{"type": "command", "command": command, "timeout": 10}]})
    _write_settings(path, data, backups)
    return hook_state(path)


def disconnect_hook(backups, path=None):
    """Remove only the hook entries this module added."""
    path = path or settings_path()
    if hook_state(path) != "connected":
        return hook_state(path)
    data = _load_settings(path)
    hooks = data["hooks"]
    kept = [e for e in hooks["StopFailure"] if not _ours(e)]
    if kept:
        hooks["StopFailure"] = kept
    else:
        hooks.pop("StopFailure")
    if not hooks:
        data.pop("hooks")
    _write_settings(path, data, backups)
    return hook_state(path)


# ---------- Claude Code usage mod ----------

def mod_source():
    root = Path(__file__).resolve().parent / "claude_mod"
    return root if all((root / name).is_file() for name in MOD_FILES) else None


def mod_folder():
    return claude_config() / "skills" / MOD_NAME


def mod_state(folder=None):
    folder = folder or mod_folder()
    try:
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            return "other"
        if not folder.exists():
            return "absent"
        manifest = json.loads((folder / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "other"
    if not isinstance(manifest, dict) or manifest.get("name") != MOD_NAME:
        return "other"
    source = mod_source()
    if source and any((folder / n).read_bytes() != (source / n).read_bytes() for n in MOD_FILES
                      if (folder / n).is_file()):
        return "outdated"
    return "connected"


def connect_mod(feed, folder=None):
    """Copy the reviewed mod into Claude Code's skills folder. Never replaces a foreign folder."""
    folder = folder or mod_folder()
    source = mod_source()
    if source is None:
        raise InputError("bridge_unavailable")
    if mod_state(folder) == "other":
        raise InputError("mod_folder_in_use")
    if not Path(feed).is_absolute() or Path(feed).name != "claude-usage.json":
        raise InputError("unsafe_path")
    for name in MOD_FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, folder / name)
    (folder / "target.json").write_text(json.dumps({"feed": Path(feed).as_posix()}) + "\n", encoding="utf-8")
    return mod_state(folder)


def disconnect_mod(folder=None):
    """Remove only the files this module installed, then the folders they leave empty."""
    folder = folder or mod_folder()
    if mod_state(folder) not in ("connected", "outdated"):
        return mod_state(folder)
    for name in MOD_FILES + ("target.json",):
        (folder / name).unlink(missing_ok=True)
    for sub in (folder / "hooks", folder / ".claude-plugin", folder):
        try:
            sub.rmdir()
        except OSError:
            pass  # Something else lives there; leave it.
    return mod_state(folder)


def remove_claude(backups, path=None, folder=None):
    """For uninstalling: remove only what Checkpointer added to Claude Code.

    The status line, the limit alert and the mod each go only if they are Checkpointer's own.
    Other settings, hooks and skills stay; settings.json is backed up before each change.
    Returns {part: state} with "error" for a part that could not be removed.
    """
    results = {}
    for part, action in (("alert", lambda: disconnect_hook(backups, path)),
                         ("status_line", lambda: disconnect_claude(backups, path)),
                         ("mod", lambda: disconnect_mod(folder))):
        try:
            results[part] = action()
        except (InputError, OSError, ValueError):
            results[part] = "error"
    return results


# ---------- diagnosis ----------

# Verified 2026-12-13: Claude desktop 2.1.345 never started the configured status line command
# while its Code tab replied, so quota windows cannot reach the bridge from that surface.
DESKTOP_HINT = ("The Claude desktop app does not run status line commands, so its quotas cannot reach "
                "Checkpointer. Quotas appear when you use Claude Code in a terminal (claude). The desktop app's "
                "own usage history is shown as unverified on the AI Guard page.")

CLAUDE_LIMIT_HINT = ("A claude.ai usage limit stopped the last Claude reply. Claude Code reports no percentage or "
                     "reset time for this; the alert clears after the next reply or after 5 hours.")

MOD_STEP = ("Connect the Checkpointer mod to read Claude's 5-hour and weekly usage, also in the desktop app. "
            "It copies only the windows Claude Code already measured.")
ALERT_STEP = "Connect the limit alert to see when a claude.ai usage limit stops Claude, also in the desktop app."

HINTS = {
    "no_recent_rollout": "No Codex session from today or yesterday. Use Codex once, then check again.",
    "no_recent_usage_event": "The latest Codex session has no usage event yet. Send one message in Codex.",
    "ambiguous_rollout": "Two Codex sessions changed at the same moment. Check again in a few seconds.",
    "session_mismatch": "The newest session could not be matched safely. Check again after the next reply.",
    "unsafe_path": "A data folder is a link or has an unexpected type. Checkpointer does not follow links.",
    "no_recent_reply": "No recent Claude Code reply. Use Claude Code once, then check again.",
    "missing": "The client's data folder was not found. Open the client and sign in once.",
}


_last_claude = None


def diagnose(provider, read):
    """Run one read and return (data_state, steps). Never returns paths or content."""
    global _last_claude
    try:
        capture = read(provider)
        if provider == "claude":
            _last_claude = capture
    except FileNotFoundError:
        return "missing", [HINTS["missing"]]
    except InputError as error:
        code = str(error)
        return code, [HINTS.get(code, "The local data could not be read safely. Check again later.")]
    except (OSError, ValueError):
        return "error", ["The local data could not be read safely. Check again later."]
    quota = [o for o in capture.observations if o.signal.metric == "quota"]
    if provider == "claude" and quota and getattr(capture, "measured_by_mod", False):
        return "ok", []
    if provider == "claude" and getattr(capture, "limit_reached", None):
        return "limit_reached", [CLAUDE_LIMIT_HINT]
    if provider == "claude" and not quota and getattr(capture, "surface", None) == "desktop":
        return "desktop_app", [DESKTOP_HINT]
    if provider == "claude" and not quota:
        return "no_quota", ["Usage is visible. Quotas appear after the status line bridge sees a reply."]
    if provider == "codex" and not quota:
        if getattr(capture, "limit_reached", None):
            return "limit_reached", ["Codex reports an exhausted limit or depleted workspace credits and sends "
                                     "no quota windows until it resets. Check the limit in Codex."]
        return "no_quota", ["The latest Codex usage event has no quota windows. Check again after the next reply."]
    return "ok", []


def survey(read):
    """Status of all supported integrations for the setup wizard and settings."""
    claude, codex, blender = detect_claude(), detect_codex(), detect_blender()
    for status in (claude, codex):
        status.data, status.steps = diagnose(status.name, read)
    if not claude.installed:  # nothing to connect until Claude Code is installed
        claude.connection = "not_needed"
    if claude.connection in ("absent", "invalid") and bridge_command() is None:
        claude.connection = "unavailable"
    if claude.connection == "absent":
        claude.steps.insert(0, "Connect the status line bridge to show Claude quotas.")
    elif claude.connection == "other":
        claude.steps.insert(0, "Another status line is set. Checkpointer leaves it unchanged; add the bridge manually.")
    elif claude.connection == "invalid":
        claude.steps.insert(0, "Claude settings could not be read. Fix the JSON file, then check again.")
    claude.mod = (mod_state() if mod_source() else "unavailable") if claude.installed else "not_needed"
    if claude.mod in ("absent", "outdated") and claude.data != "ok":
        claude.steps.insert(0, MOD_STEP)
    claude.alert = hook_state() if claude.installed else "not_needed"
    if claude.alert in ("absent", "invalid") and hook_command() is None:
        claude.alert = "unavailable"
    if claude.alert == "absent":
        claude.steps.append(ALERT_STEP)
    if not blender.installed:
        blender.steps = ["Install Blender or choose blender.exe. Render Guard also works with existing event logs."]
    return claude, codex, blender


def report(read):
    """Plain-text diagnosis without paths, used by --self-test style checks."""
    lines = []
    for status in survey(read):
        lines.append(f"{status.name}: installed={status.installed} locations={len(status.locations)} "
                     f"data={status.data} connection={status.connection}"
                     + (f" mod={status.mod} alert={status.alert}" if status.name == "claude" else ""))
    surface = getattr(_last_claude, "surface", None)
    if surface:
        lines.append(f"claude latest reply surface: {surface}")
    return "\n".join(lines)


if __name__ == "__main__":
    from .desktop.data import read_provider
    print(report(lambda name: read_provider(name, cache={})))
