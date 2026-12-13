"""Reversible, fixture-only hook setup. Never resolve a live settings path."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from ..adapters.common import MAX_BYTES, InputError, decode, open_regular
from .preview import ADAPTERS, EVENT, supported

MODULE = "checkpointer_guard.ai.hooks"
FILES = {"claude": "claude.settings.fixture.json", "codex": "codex.hooks.fixture.json"}


def handler(provider, version):
    if not supported(provider, version):
        raise InputError("unverified_version")
    args = ["-I", "-B", "-m", MODULE, provider, version]
    return ADAPTERS[provider].command(sys.executable, args)


def _value_start(text, start, name):
    """Find a validated object member without reformatting any existing value."""
    reader = json.JSONDecoder()

    def skip(i):
        while text[i].isspace():
            i += 1
        return i

    pos = skip(start + 1)
    while text[pos] != "}":
        key, end = reader.raw_decode(text, pos)
        pos = skip(skip(end) + 1)
        if key == name:
            return pos
        _, end = reader.raw_decode(text, pos)
        pos = skip(end)
        if text[pos] == ",":
            pos = skip(pos + 1)
    raise InputError("invalid_settings")


def plan(raw, provider, version):
    """Return the original bytes with a single insertion, or the same bytes."""
    command = handler(provider, version)
    data = decode(raw)
    if provider == "claude" and (data.get("disableAllHooks") or data.get("allowManagedHooksOnly")):
        raise InputError("hooks_disabled_or_managed")
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.get(EVENT, []), list):
        raise InputError("invalid_settings")
    group = {"hooks": [command]}
    groups = hooks.get(EVENT, [])
    present = False
    for entry in groups:
        if not isinstance(entry, dict) or not isinstance(entry.get("hooks"), list):
            raise InputError("invalid_settings")
        for item in entry["hooks"]:
            if not isinstance(item, dict):
                raise InputError("invalid_settings")
            if MODULE in json.dumps(item):
                if entry != group or present:
                    raise InputError("existing_guard_conflict")
                present = True
    if present:
        return raw

    # Decode only after validation, retaining BOM, whitespace and number spelling.
    text = raw.decode("utf-8")
    pos = text.index("{")
    if "hooks" not in data:
        new = {"hooks": {EVENT: [group]}}
        insertion = json.dumps(new)[1:-1] + ("," if data else "")
    else:
        pos = _value_start(text, pos, "hooks")
        if EVENT not in hooks:
            insertion = json.dumps({EVENT: [group]})[1:-1] + ("," if hooks else "")
        else:
            pos = _value_start(text, pos, EVENT)
            # Append after existing groups, leaving their relative order intact.
            _, end = json.JSONDecoder().raw_decode(text, pos)
            pos = end - 2
            insertion = ("," if groups else "") + json.dumps(group)
    result = (text[:pos + 1] + insertion + text[pos + 1:]).encode("utf-8")
    merged = decode(result)
    data.setdefault("hooks", {}).setdefault(EVENT, []).append(group)
    if merged != data:
        raise InputError("merge_failed")
    return result


def _read(path):
    with open_regular(path, reason="unsafe_fixture") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InputError("oversized")
    return raw


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _replace(path, before, after):
    """Write a sibling first and check for edits immediately before replacement."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(after)
            stream.flush()
            os.fsync(stream.fileno())
        if _read(path) != before:
            raise InputError("fixture_changed")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _stage(path, backup, provider, version):
    before = _read(path)
    after = plan(before, provider, version)
    if after == before:
        return "already_present"
    # The original bytes are all still present. Back up only the inverse edit,
    # never a second copy of settings, credentials or other hook commands.
    start = next(i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1])
    undo = dict(before=_digest(before), after=_digest(after), start=start,
                length=len(after) - len(before), provider=provider, version=version)
    with backup.open("xb") as stream:
        stream.write(json.dumps(undo).encode("ascii"))
        stream.flush()
        os.fsync(stream.fileno())
    _replace(path, before, after)
    return "staged"


def _rollback(path, backup, provider, version):
    current = _read(path)
    undo = decode(_read(backup))
    if undo.get("provider") != provider or undo.get("version") != version:
        raise InputError("backup_mismatch")
    if _digest(current) == undo.get("before"):
        backup.unlink()
        return "already_restored"
    start, length = undo.get("start"), undo.get("length")
    if (_digest(current) != undo.get("after") or type(start) is not int
            or type(length) is not int or start < 0 or length <= 0 or start + length > len(current)):
        raise InputError("fixture_or_backup_changed")
    restored = current[:start] + current[start + length:]
    if _digest(restored) != undo.get("before") or plan(restored, provider, version) != current:
        raise InputError("backup_mismatch")
    _replace(path, current, restored)
    backup.unlink()
    return "restored"


def configure(directory, provider, version, action="preview"):
    """Only named, non-loadable rehearsal fixtures can be staged or restored."""
    if not supported(provider, version):
        raise InputError("unverified_version")
    path = Path(directory) / FILES[provider]
    if action == "preview":
        raw = _read(path)
        return "already_present" if plan(raw, provider, version) == raw else "would_add"
    if action not in ("stage", "rollback"):
        raise InputError("invalid_action")
    lock = path.with_suffix(".lock")
    backup = path.with_suffix(".undo.json")
    with lock.open("xb"):
        pass
    try:
        if action == "stage":
            return _stage(path, backup, provider, version)
        return _rollback(path, backup, provider, version)
    finally:
        lock.unlink()
