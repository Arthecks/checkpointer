<p align="center">
  <img src="brand/checkpointer-logo.svg" alt="Checkpointer logo" width="128">
</p>

<h1 align="center">Checkpointer</h1>

<p align="center"><strong>Protect your progress. Control your limits.</strong></p>

<p align="center">
  A local desktop companion for AI-assisted creative work. It keeps verified copies of your Blender projects, watches your renders and shows your Claude Code and Codex usage limits before they stop you.
</p>

<p align="center">
  <b>v0.1.0-alpha.1</b> · Windows 10 (64-bit) · MIT licence · local only · no telemetry
</p>

<p align="center">
  <a href="../../releases"><b>Download</b></a> ·
  <a href="#install">Install</a> ·
  <a href="#connect-your-tools">Connect your tools</a> ·
  <a href="#what-is-verified">What is verified</a> ·
  <a href="docs/GUIDE.tr.md">Türkçe rehber</a>
</p>

![Checkpointer overview](docs/images/overview.png)

> **Alpha software.** Checkpointer is an early public alpha. It runs only on your computer and only reads and copies files. It never calls an AI model, never stops a running tool and never overwrites your project files. Please read [What is verified](#what-is-verified) before you rely on it.

## Why Checkpointer

Long AI sessions and long renders fail in the same way: you only find out when it is too late. A usage limit cuts off an agent in the middle of a task, a render stops at frame 180 of 240, or a project file is overwritten after hours of work. Checkpointer sits next to your tools and keeps an eye on all three.

| | |
|---|---|
| **AI Guard** | Shows 5-hour and weekly usage for **Claude Code** and **Codex** as rings. It warns you at 80% and recommends a stop at 90% (both adjustable), and it can show when a Claude usage limit stopped a reply. Old readings are marked as stale and are never shown as current. |
| **Render Guard** | Follows a Blender animation render frame by frame: progress, average frame time, time left and which frames are written. The command line tools check frame files and plan which frames to render again. |
| **Checkpoints** | Saves verified copies of a saved project file: milestones you keep, and periodic copies that rotate. Every copy is checked with SHA-256 before and after copying. The original file is never changed. |
| **Local by design** | No account, no network connections, no telemetry, no paid services. Settings and copies stay in folders you choose. |

## Screenshots

The screenshots show the real application with demo data. The quotas are sample values, and the render log and checkpoints come from a small demo scene.

| AI Guard | Render Guard |
|---|---|
| ![AI Guard with Claude Code and Codex usage](docs/images/ai-guard.png) | ![Render Guard following a 48-frame render](docs/images/render-guard.png) |
| **Checkpoints** | **Settings** |
| ![Checkpoint timeline with verified copies](docs/images/checkpoints.png) | ![Settings page](docs/images/settings.png) |

The interface is available in English and Turkish (**Settings › Language**).

## Install

Checkpointer for Windows is a single download with its own Python runtime inside it. You do not need to install Python, FFmpeg or any developer tools.

1. Download one of these files from the [Releases](../../releases) page:
   - `Checkpointer-v0.1.0-alpha.1-win64-Setup.exe`: installs Checkpointer for your Windows user, without administrator rights, with a Start menu entry. **Recommended.**
   - `Checkpointer-v0.1.0-alpha.1-win64.exe`: runs without installing. The first start unpacks the runtime into `%LOCALAPPDATA%\Programs\Checkpointer`.
   - `Checkpointer-v0.1.0-alpha.1-win64-portable.zip`: extract it completely and start `Checkpointer\Checkpointer.exe`.
2. Optional: check the download against `SHA256SUMS.txt`:
   ```powershell
   Get-FileHash -Algorithm SHA256 .\Checkpointer-v0.1.0-alpha.1-win64-Setup.exe
   ```
3. Start it. The files are **not code-signed** yet, so Windows SmartScreen shows "Windows protected your PC" the first time. Choose **More info › Run anyway**.

On first start, a short setup wizard looks for Claude Code, Codex and Blender. It only checks known folders and changes nothing until you confirm.

![First-start setup wizard](docs/images/setup-welcome.png)

**Uninstall.** Use **Settings › Apps › Checkpointer › Uninstall**. This removes the program and Checkpointer's own Claude Code entries (status line, limit alert and mod). Your other Claude settings and skills, your Checkpointer preferences and your checkpoints are kept. Before you delete a portable copy, disconnect Claude Code first in **Settings › Integrations**.

## Connect your tools

After the scan, the wizard summarises what it found and what it recommends:

![Setup summary](docs/images/setup-summary.png)

### Claude Code

Claude Code needs one confirmation. The **Recommended setup** offers three parts. Each of them can be removed later in **Settings › Integrations**.

| Part | What it does | Where |
|---|---|---|
| **Checkpointer mod** | Copies the 5-hour and weekly usage that Claude Code has already measured into a small local file. This also works when you use Claude Code in the Claude desktop app. | `%USERPROFILE%\.claude\skills\checkpointer-usage` |
| **Status line** | Shows the usage when you use Claude Code in a terminal. | `statusLine` in `%USERPROFILE%\.claude\settings.json` |
| **Limit alert** | Records only the time when a claude.ai usage limit stops a reply. | `StopFailure` hook in the same file |

What Checkpointer always does when it sets up Claude Code:
- It backs up `settings.json` before every change.
- It never replaces an existing status line, hook or skill folder.
- It never reads your Claude credentials.
- It does not start Claude, send prompts or create extra usage.

### Codex

Codex needs nothing to connect. Checkpointer reads the usage windows that Codex writes to its own session files (`%USERPROFILE%\.codex\sessions`). Use Codex once, and the AI Guard card fills in. When Codex reports that a limit was reached, the card shows when that happened. After a few hours the report is marked as no longer current.

### Blender

The wizard finds Blender installations in the usual places, or you can choose `blender.exe` yourself. Two parts of Checkpointer work with your Blender files:

- **Checkpoints.** Choose a **saved** `.blend` file and a destination folder. Then save a milestone, or turn on periodic copies (default: every 5 minutes, keeping 5).
- **Render Guard.** This page reads the event log of a render started through the Checkpointer bridge. The bridge runs inside your own Blender process, without an add-on. Use a new log file for each run:

  ```powershell
  $env:CHECKPOINTER_SOURCE = "D:\Projects\shot010.blend"          # the saved project
  $env:CHECKPOINTER_EVENTS = "D:\Projects\logs\shot010-run1.jsonl" # a new log for this run
  & "C:\Program Files\Blender Foundation\Blender 4.2\blender.exe" --background --factory-startup `
      --disable-autoexec --python-exit-code 1 `
      --python "C:\Tools\Checkpointer\app\lib\checkpointer_guard\render\bridge.py" -a
  ```

  The bridge script is inside the portable folder at `app\lib\checkpointer_guard\render\bridge.py`, and in a source checkout at `src\checkpointer_guard\render\bridge.py`. Then open the log in **Render Guard › Open log…**. The [technical reference](docs/REFERENCE.md#render-guard) explains frame checks and recovery planning.

## What is verified

Checkpointer is honest about the limits of what it knows. The following has been tested on real installations. Everything else is listed as unverified.

| Area | Verified | Not verified yet |
|---|---|---|
| Windows | Windows 10 22H2, 64-bit: install, uninstall, clean profile without Python, FFmpeg or Git | Windows 11, 32-bit, ARM64 |
| Claude Code | Live 5-hour and weekly usage through the mod, also inside the Claude desktop app. Status line bridge in a terminal. | A real limit event from the Claude desktop app. Claude Code inside VS Code. |
| Codex | Usage windows and reached-limit reports from local session files | Which account a reading belongs to (Checkpointer cannot verify ownership) |
| Blender | Background renders and checkpoints with Blender 2.91 and 4.2 LTS | Other versions, GPU or very long renders, very large scenes, copies taken while Blender is open |
| Platforms | Running from source on Python 3.10 and 3.13 (Windows) | macOS and Linux (code paths exist, no release) |

Things to know:
- **Quota sources.** Quotas are read from files that Claude Code and Codex write locally. Some of these formats are not documented and may change. When that happens, Checkpointer shows *unknown* or *stale* instead of guessing.
- **Advice, not enforcement.** Warnings are advisory. Checkpointer does not stop, pause or restart any AI tool. Automatic intervention is off.
- **Saved files only.** Checkpoints copy saved files. Unsaved changes in an open program are not included.
- **No internet.** The program makes no network connections. Updates are manual.

For the full security model, see [SECURITY.md](SECURITY.md).

## Run from source

You need Python 3.10 or newer with Tk 8.6. There are no third-party Python dependencies.

```powershell
git clone https://github.com/OWNER/checkpointer.git   # replace OWNER with the GitHub account
cd checkpointer
python Checkpointer.pyw                                  # start the desktop app
$env:PYTHONPATH = "src"; python -m unittest discover -s tests   # run the test suite
py -3.13 -I -B packaging/windows/build.py                # build the Windows release (Windows, CPython 3.13)
```

The command line tools (`checkpointer snapshot`, `render-scan`, `render-status`, `ai-status` and more) are described in the [technical reference](docs/REFERENCE.md). The design is described in [ARCHITECTURE.md](ARCHITECTURE.md) and future plans in [ROADMAP.md](ROADMAP.md).

## Contributing and support

Bug reports and ideas are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems privately, as described in [SECURITY.md](SECURITY.md).

## Licence

Checkpointer is released under the [MIT licence](LICENSE). The Windows release bundles Python and Tcl/Tk under their own licences, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Claude and Claude Code are trademarks of Anthropic. Codex is a trademark of OpenAI. Blender is a trademark of the Blender Foundation. Checkpointer is an independent project and is not affiliated with or endorsed by them.
