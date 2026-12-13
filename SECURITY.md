# Security and distribution notes

Checkpointer v0.1.0-alpha.1 (Python package version 0.1.0a1) is an experimental alpha. This page describes what it reads and writes, how the Windows release installs and uninstalls, and what has not been verified yet.

## What Checkpointer reads and writes

- **Network.** Checkpointer makes no network connections. It has no telemetry, update check or account.
- **Credentials.** It never reads Claude or Codex credentials: no OAuth tokens, `auth.json` or session keys. It never calls a model, and AI intervention is off by default.
- **Claude Code.** Checkpointer reads only the documented [status line](https://code.claude.com/docs/en/statusline) JSON and local session logs, and keeps only numbers, fixed labels and times from them. With your confirmation it writes three things, each of which can be removed in **Settings › Integrations**:
  - It adds a status line command and a `StopFailure` hook to `~/.claude/settings.json`. It saves a timestamped backup of that file first and never replaces an existing status line.
  - It copies a small mod to `~/.claude/skills/checkpointer-usage`. The mod only writes quota percentages to a file in `%LOCALAPPDATA%\Checkpointer`.
- **Claude desktop app.** Checkpointer reads the app's local `plan-usage-history.json`. It is labelled experimental and is never shown as a live quota.
- **Codex.** Checkpointer reads local session files under `~/.codex/sessions` and does not write any Codex settings. When you ask for a workspace check, it starts `codex app-server` with a restricted environment to read account and rate-limit status. This sends no prompts.
- **Undocumented formats.** The Claude desktop history file and the Codex session files are internal, undocumented formats. They may change without notice. When that happens, Checkpointer reports the data as unknown or stale and does not guess.
- **Blender.** The render bridge runs inside a Blender process you start yourself. Checkpoints are written to a destination you choose and never overwrite the source project.

## Windows release

- **Installation.** The installer is per-user and runs without administrator rights (`asInvoker`). It writes only these items:
  - `%LOCALAPPDATA%\Programs\Checkpointer`
  - one Start menu shortcut
  - the key `HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\Checkpointer`
- **Runtime.** The single-file EXE unpacks its runtime to `%LOCALAPPDATA%\Programs\Checkpointer\runtime\<hash>`:
  - It writes to a staging folder first and rejects ZIP entries whose paths would land outside that folder.
  - It starts Python with `-I -B` and clears `PYTHONHOME`, `PYTHONPATH`, `PYTHONSTARTUP`, `TCL_LIBRARY` and `TK_LIBRARY`.
  - The runtime folder can be written by the current user, like any per-user program. Checkpointer does not re-verify these files after unpacking them.
- **Uninstall.** The uninstaller removes:
  - the program files, the runtime, the shortcut and the registry key;
  - Checkpointer's own Claude Code integrations: the status line command, the `StopFailure` limit-alert hook and the `checkpointer-usage` mod.

  It changes only entries that carry Checkpointer's own command markers. It backs up `settings.json` to `%LOCALAPPDATA%\Checkpointer\backups` first. Other settings, hooks and skills are left alone. It keeps your Checkpointer settings, checkpoints and backups in `%LOCALAPPDATA%\Checkpointer`. If the cleanup fails, the uninstaller says so and names what to remove by hand.

**Portable copy.** The portable copy has no uninstaller. Before you delete its folder, disconnect Claude Code in **Settings › Integrations**.

### Unsigned executable and SmartScreen

The EXE files are not code-signed. Because of this:
- Windows SmartScreen shows "Windows protected your PC" on first start. To continue, choose **More info › Run anyway**.
- Some antivirus products may flag or slow down the first start of an unsigned self-extracting program.
- The publisher shows as "Unknown publisher". The Settings › Apps entry shows "Checkpointer" as the publisher, but that name is self-declared and has not been verified.

Verify the download against `SHA256SUMS.txt` (`Get-FileHash -Algorithm SHA256 <file>`). The checksums come from the same place as the download, so they detect a damaged download but are not proof of who built it. Builds are reproducible from the repository with `py -3.13 -I -B packaging/windows/build.py`.

## Supported platforms

| Platform | Status |
|---|---|
| Windows 10 22H2, 64-bit | Verified: release EXE, install, uninstall, a clean profile without Python, FFmpeg or Git |
| Windows 11, 64-bit | Expected to work, not verified |
| Python 3.10 and 3.13 from source (Windows) | Verified with the full test suite |
| macOS, Linux | Code paths exist; not verified, no release |
| 32-bit and ARM64 Windows | Not supported |

## Not yet verified

- A real Claude desktop `StopFailure` limit event. The hook was tested with synthetic events only.
- Claude Code inside VS Code, and Codex hook execution in real clients.
- Real multi-monitor setups with different scaling. Display scaling was checked only by simulating 96, 120 and 144 DPI.
- Blender versions other than 2.91 and 4.2 LTS. Long or GPU renders. Very large scenes. The safety of copies made while Blender is running interactively.
- Account ownership of quota data. Checkpointer cannot tell which account a reading belongs to beyond what the client reports.
- Physical networks were never disconnected during testing. The no-network behaviour above is based on the absence of sockets, not on a disconnection test.

## Reporting a vulnerability

Report security problems privately, through a GitHub security advisory on the project's repository, rather than in a public issue. Do not include tokens, session logs or personal paths in the report.
