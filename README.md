# Checkpointer
Protect your progress.

Experimental alpha for local AI-assisted creative workflows. No paid APIs, telemetry or background services. Python 3.10+.

**Licence and platforms.** Checkpointer is MIT licensed ([LICENSE](LICENSE)). It has been verified on Windows 10 64-bit. Windows 11 should work but has not been verified. macOS and Linux are not verified. The Windows EXE is not code-signed, so SmartScreen asks for confirmation the first time it runs. See [SECURITY.md](SECURITY.md) for:
- what Checkpointer reads and writes;
- how it installs and uninstalls;
- which features are still unverified.

Third-party components and trademarks are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Desktop · Phase 9.1

Run `python Checkpointer.pyw` from the repository root with Tk 8.6 and Python 3.10+. On Windows the launcher also works with Python's .pyw association. The installed GUI entry point is `checkpointer-desktop`. The CLI remains independent of Tk. No browser, server or web account is required. The resizable window starts at 1080 × 675 and remembers its normal size and maximized state on close. Narrow windows collapse the sidebar to icons. Drag the scrollbars or use the wheel (Shift for horizontal scrolling). Existing FFmpeg with libvpx-vp9 on PATH enables decorative playback. Without it the three stills remain available.

- Use Ctrl+K to change views. Tab and Enter navigate controls. F5 refreshes the selected data source on supported views.
- AI Guard checks local client files about every five seconds while open, including when minimized. Imports stay pinned per provider until **Read local** or restart. The desktop reads bounded tails of local logs which may contain private text. Only numeric observations, fixed labels and times survive parsing. No provider is launched. See [local status](#read-only-provider-status).
- Fresh 5-hour and 7-day readings can trigger an eight-second local notification and an Activity entry. At the default settings the warning is 80% and the stop recommendation is 90%. **Settings → Checkpoint on alert** optionally saves one verified milestone of the selected on-disk file on the next stop alert from either provider. It starts off, requires confirmation and disarms on use, project change or exit. Account ownership is unverified. This option never stops an AI client.
- Render Guard opens an existing Checkpointer Blender event log. A running or unknown log is checked every five seconds while visible. Written frames are log entries. Use the CLI for integrity scans and recovery planning.
- Checkpoints takes a saved project and a destination directory. Selection audits existing copies. Creating a milestone and enabling periodic saves require confirmation. Enable periodic saves only for completed on-disk saves. Changing interval or retention disables the current schedule. No schedule resumes at launch.
- Activity is memory-only. Switch immediately between English and Turkish under **Settings → Language**. Ctrl+K searches the current language. Use the arrow keys and Enter to select a page, or Escape to cancel. Numeric settings accept typing and step buttons. File and directory pickers use the system language.
- Settings persist language, Motion, warning percentage, safety margin, interval and copy limit in `Checkpointer/desktop.json` under LocalAppData, macOS Application Support or XDG config. Existing preference files default to English. Graphite remains the fixed theme. Paths, exports and account data are excluded. Invalid preferences fall back to temporary defaults.

The launcher's other files must remain beside it in a source checkout. See [SECURITY.md](SECURITY.md) for platform limitations.

## Integrations · Phase 13

On first start a setup wizard detects Claude Code, Codex and Blender by checking known folders only. It explains each status with next steps and asks before the single change it can make, the Claude Code status line bridge. Codex needs no connection: Checkpointer reads the newest primary session and skips subagent rollouts. When Codex reports a reached limit without quota windows, the AI Guard card says so. Blender is recorded for Render Guard. No add-on is installed. Manage everything later in **Settings › Integrations**. Manual JSON import remains optional. `Checkpointer.exe --diagnose REPORT` writes a read-only status report without paths.

## Windows release · Phase 12

`py -3.13 -I -B packaging/windows/build.py` builds `FINAL-WINDOWS/` from this checkout without downloading anything: a single-file `Checkpointer-v0.1.0-alpha.1-win64.exe`, the same file as `…-Setup.exe` for a per-user installation, a portable ZIP, the logo files, licences and `SHA256SUMS.txt`. The runtime is a trimmed copy of the local 64-bit CPython 3.13 with Tcl/Tk, isolated by a `._pth` file. The launcher is compiled by the .NET Framework `csc.exe` included with Windows. Installation needs no administrator rights and adds a Start menu entry and an Apps entry. Uninstalling keeps settings in `%LOCALAPPDATA%\Checkpointer`. `--self-test REPORT` checks the bundled runtime. The build fails if a personal path, user name or common credential pattern would ship. Binaries are unsigned, so SmartScreen can warn. See [the user notes](packaging/windows/README-Windows.txt).

The approved logo is in [brand](brand): transparent PNG, SVG generated from the same geometry as the raster master, multi-size ICO, ICNS and a GitHub avatar.

## Try locally
In a project virtual environment with Python 3.10+, pip and setuptools 68+ already installed, use the offline installation below. Skip installation to run the source tests.
```sh
python -m pip install --no-index --no-deps --no-build-isolation -e .
checkpointer ai-check --used 80 --limit 100
checkpointer snapshot scene.blend backups
checkpointer render-scan frames --start 1 --end 240
```
The `ai-check` command is manual and advisory. It does not read provider quotas or block requests. Snapshots cover saved files only. Save Blender first. Frame scanning identifies missing and zero-byte files, not image integrity. No automatic restarts, overwrites or deletions of project files.

## Read-only provider status

Run from the installed environment. On this Windows checkout you can substitute `.\.venv\Scripts\checkpointer.exe` for `checkpointer`.

```sh
checkpointer ai-status
checkpointer ai-status --codex-local
checkpointer ai-status --claude-local --codex-local
```

The first command checks PATH without launching a provider. The second reads existing local metadata. When `CODEX_THREAD_ID` is present, both the rollout name and its session header must match. A missing, conflicting or ambiguous match yields unknown. Without a host ID the newest recent rollout is an unverified observation that may belong to another thread. The third command also checks one recent [Claude Code session](https://code.claude.com/docs/en/agent-sdk/sessions). If `CLAUDE_CODE_SESSION_ID` is present, only the matching session is eligible. Otherwise usage may be from a different session. Reply tokens refer to a single assistant message and cannot establish a subscription percentage.

### Paired Claude terminal

From this checkout, `python -I -B ClaudeMonitor.py` previews the detected executable. With `--start`, the launcher opens a **new** interactive Claude Code terminal session and a separate Checkpointer window tied to the same generated session ID. To specify the executable, use `--client` with an absolute Claude Code CLI path. On Windows the launcher can also detect a single VS Code bundled executable. This mode temporarily selects a Checkpointer status line using the [CLI settings and session flags](https://code.claude.com/docs/en/cli-reference). It leaves persistent client settings alone. No prompt is sent by the launcher. Normal interactive usage can consume your quota. This does not attach to a running session or automatically restart anything.

Use **AI Guard → Claude Code → Usage details** for reply counters and, where available, separate experimental Desktop history. History has no verified resets, session binding or alert authority. Terminal verification matched both windows to existing CLI replies. Native VS Code panel and Desktop forwarding remain unverified. A client error can leave older records on disk. They cannot establish the current quota. One prompt may generate multiple model requests, especially after output truncation.

**Optional Claude quota bridge.** A client that supplies the [status line](https://code.claude.com/docs/en/statusline) can send its existing stdin to `python -I -B -m checkpointer_guard.ai.adapters.claude_local` using an absolute Python executable with the package installed. This silent helper is a sidecar. Preserve the existing formatter and send it the same input. The first-run setup and **Settings › Integrations** can add it as your user status line after explicit confirmation: only `statusLine` changes, a backup goes to `%LOCALAPPDATA%\Checkpointer\backups`, another status line is never replaced and removal touches only Checkpointer's own entry. The packaged app uses `Checkpointer.exe --claude-statusline`, which prints `Checkpointer · 5h … · 7d …`. The Claude desktop app's Code tab does not run status line commands, so its quotas only arrive when Claude Code runs in a terminal; Checkpointer then says so instead of showing a blank quota. The optional **Checkpointer mod** (Settings › Integrations, installed into `~/.claude/skills/checkpointer-usage` after confirmation) is the desktop route: Claude Code's mod engine reports the 5-hour and weekly windows after each turn, and the mod copies only those figures and reset times to Checkpointer, dated by their measurement. An optional limit alert, a `StopFailure`/`rate_limit` hook running `Checkpointer.exe --claude-hook` and added only after confirmation, also works in the desktop app. It records only the time a usage limit stopped Claude and shows **Limit reached** until the next reply, for at most 5 hours, without a percentage. Otherwise Checkpointer does not edit client settings. A valid callback writes a per-reply digest, schema and numeric windows to `claude-limits.json` beside the desktop preferences. To remove the bridge, detach the sidecar and remove that file and its sibling `claude-limits.lock` after closing writers. A different reply invalidates the quota. The callback time cannot refresh old evidence. Some clients, plans and sessions supply no windows. No model call is made to fill gaps.

`checkpointer ai-status --claude-session` accepts an existing [Claude Code status line](https://code.claude.com/docs/en/statusline) on stdin when the invoking environment already has `CLAUDE_CODE_SESSION_ID`. Use `--claude-observed-at` only with the original observation time. Without the environment variable this mode returns `missing_host_session`. It does not install a status line or fetch quota. Normal imports work separately.

`session_evidence=id_match` means identifiers agreed. Check freshness separately. `account_verified=false` and `enforced=false` apply even to a fresh match. No command authenticates ownership or authorizes intervention. See the [validation procedure](ARCHITECTURE.md#validation-before-any-live-control).

To use **existing** captures, pass a Claude Code status line or SDK result object and a Codex exec JSONL or App Server response. Either input may be omitted. Use `-` for one stream on standard input. Prefer small usage-only inputs. Avoid saving full conversations, model output, credentials or session files.

```sh
checkpointer ai-status --claude-input claude-usage.json --codex-input codex-usage.jsonl
```

If you know the original measurement time, provide `--claude-observed-at` or `--codex-observed-at` with an ISO 8601 timestamp and offset. Supply a separate time for each import. Without it the CLI shows available numbers with unknown freshness. It never uses file modification time to establish freshness. The default maximum age is 300 seconds. Set `--max-age-seconds` to change it. A window becomes stale at its reset even if younger than the maximum age.

### Synthetic example

The following command works in PowerShell and POSIX shells. It needs no provider installation. The fixed historical timestamp deliberately demonstrates expired usage.

```sh
echo '{"rate_limits":{"five_hour":{"used_percentage":84,"resets_at":1767225900}}}' | checkpointer ai-status --simulate --claude-input - --claude-observed-at 2026-01-01T00:00:00Z
```

| Origin | Interpretation |
| --- | --- |
| `none` | No input requested. PATH availability does not establish account usage. |
| `simulation` | Explicit test input. No client detection or session access. Incompatible with `--codex-local`. |
| `imported` | Caller-supplied file or stdin. Authenticity is unverified. Use `--simulate` for all test data. |
| `local` | The explicit local Codex reader was selected. Consult issues and observation age before relying on a value. |

The JSON report lists each provider independently. Read `quota_state`, `limiting_window`, `observations` and `issues`. The quota state covers the reported windows only. Tokens are separate counters and can overlap. Estimates are in USD when the source supplies them. Actual charges remain unknown. Decimal fractions are emitted as strings to preserve precision. The command returns 0 for a completed report even when a provider is unavailable or a quota recommends stopping. `enforced` is always false.

### Claude Desktop and VS Code

`checkpointer ai-status --claude-input -` accepts an existing [Claude Code OpenTelemetry](https://code.claude.com/docs/en/monitoring-usage) metrics-only OTLP/JSON object on stdin. It never installs a collector, changes client settings or opens a network socket. Only supply a single resource, session and collection interval, up to 512 KiB. Keep the embedded timestamps. Do not set `--claude-observed-at` for OTLP.

The reader recognizes local Desktop Code and VS Code through their service and entrypoint labels. It reports separate token buckets and estimated cost when supplied. A delta covers its interval. A cumulative value covers the producer's counter lifetime. Neither establishes subscription usage. A missing export means unavailable data. For a manual comparison, use the existing client's usage display when available. Do not submit a model prompt, enable telemetry or share raw logs.

### Codex host evidence

`checkpointer ai-status --codex-context --codex-observed-at TIME` accepts a minimized snapshot on stdin from an existing host integration. See the [input contract](ARCHITECTURE.md#codex-host-snapshot). Never pipe complete account or thread responses. The host must supply the original measurement time and its own `CODEX_THREAD_ID`. The command does not start an App Server, refresh authentication or select an account.

An ID match is advisory. Even matching login and workspace fields do not establish that the current turn belongs to the same account. The experimental workspace comparison has only been tested with synthetic replies.

## Prompt protection rehearsal

**Live protection is disabled.** `ai-status` reports this separately from the usage recommendation. In particular, a recent Codex rollout cannot establish which session is submitting a prompt. The presence of a binary on PATH is independent of a hook installation.

Use `hook-check` to inspect an exact version or run an offline scenario. The version is an input to the simulator. The command never starts a client, reads its settings or sends a prompt.

```sh
checkpointer hook-check --provider claude --client-version 2.1.330
checkpointer hook-check --provider claude --client-version 2.1.345 --simulate-used 90 --safety-margin-percent 10
checkpointer hook-check --provider codex --client-version 0.177.1 --simulate-used 100 --age-seconds 300
```

The first command reports `no_verified_binding`. The second returns `would_block=true` for a synthetic ceiling. The third reports `stale` with no simulated refusal. All three report `enforced=false` and `live_verified=false`. Other versions are unverified. There is no enable switch. Do not register `hook-check`, `ai-status` or `ai-check` as hooks. Their output and exit codes are intended for people or reporting tools.

### Rehearse a configuration change

Use a disposable directory containing a synthetic JSON object such as `{}` in `claude.settings.fixture.json` or `codex.hooks.fixture.json`. Never use a copy containing real account details. The following example assumes the Claude fixture is in `demo`.

```sh
checkpointer hook-config --provider claude --client-version 2.1.330 --fixture-dir demo
checkpointer hook-config --provider claude --client-version 2.1.330 --fixture-dir demo --stage
checkpointer hook-config --provider claude --client-version 2.1.330 --fixture-dir demo --rollback
```

For Codex, substitute `--provider codex --client-version 0.177.1` and use the Codex fixture. Preview makes no writes. Staging appends one neutral observer to `UserPromptSubmit`. No existing command is executed. Settings, status lines and unrelated hooks remain intact. No provider configuration file is selected.

The adjacent `.undo.json` backup records the inverse edit, version and checksums. Keep the staged fixture and backup together. Use the same interpreter and version to roll back. If either changed, rollback refuses to overwrite the file. The backup cannot reconstruct a deleted or corrupted fixture. A leftover lock after a crash requires inspection before another rehearsal. Do not copy staged settings into a live client.

See the [isolated hook procedure](HOOK_VALIDATION.md) and compatibility checks before interpreting any preview.

## Workspace verification

The normal desktop stays offline. `ai-status --codex-local` reports a plan hint and the presence of creator metadata. It cannot see a silent account switch in a different application. The following optional checks run separately, from the installed package or with `PYTHONPATH` set to the source directory. Supply a trusted absolute executable path.

```sh
python -B -m checkpointer_guard.ai.workspace_check codex /absolute/path/to/codex
python -B -m checkpointer_guard.ai.workspace_check claude /absolute/path/to/claude
```

The Codex check requires the original host thread environment. It opens a separate [App Server](https://developers.openai.com/codex/app-server) connection for account, workspace, thread metadata and rate limits. This can access the network. It requests no turn history, token refresh, credit details, reserve fallback or workspace switch. No prompt is submitted. A successful comparison reports current percentages and check time. An unavailable or conflicting response returns an issue with exit code 1. A historical Plus reading never supplies a current Business percentage.

The Claude check uses [auth status](https://code.claude.com/docs/en/cli-reference) and optionally compares the organization in Desktop history. Even a match cannot prove that a quota sample belongs to the current Claude command. Both commands return `managed_authority=false`.

## Managed protection · Phase 9.3

**Off by default.** The optional Python API owns one new client and one turn. Existing terminals, ClaudeMonitor, desktop sessions and editor panels stay on their current monitoring and notification paths. The desktop and CLI cannot attach to a process or arm this API.

In an embedding application, construct a policy for a saved file and a private backup directory. This example starts no process.

```python
from checkpointer_guard.ai.managed import Protection

def policy_for(saved_file, backup_directory, user_ceiling, opted_in=False):
    return Protection(saved_file, backup_directory, user_ceiling, enabled=opted_in)
```

Use absolute `Path` values and an integer or `Decimal` percentage greater than zero and at most 100. Either five-hour or weekly usage at or above that ceiling qualifies only when **both** windows are verified and fresh. Checkpointer saves and verifies one milestone before requesting an interrupt. A failed save, changed measurement, lost binding or completed turn suppresses delivery. It never restarts the work.

The async entry point is `checkpointer_guard.ai.managed.run(provider, executable, prompt, *, cwd, env, policy=None, authority=None, approve_request=False)`. A request requires independent, explicit approval. With approval this function **can send a real prompt**, even if protection is off or unavailable. Only use it with a trusted, dedicated client environment. The interface returns a protection result and an optional checkpoint path. It does not retain conversation content.

The embedding host must implement the [verified account and quota contract](ARCHITECTURE.md#phase-93--managed-turns). The [workspace authority](ARCHITECTURE.md#workspace-authority) checks correlated provider evidence for one managed operation. Local readers cannot establish that contract. A first request can already consume quota before a qualifying observation arrives. Account-wide spend, other sessions, client retries and in-flight costs remain outside the guard.

After submission, `result.manual_resume_required` remains true even if confirmation was lost. Check the outcome and the saved file before explicitly initiating any further work. No restart is scheduled.

See the isolated client results and shell-turn test report. A real Codex shell turn stopped after a verified checkpoint. The disposable test sent zero model prompts. Interrupting active inference remains untested. Claude protection stays disabled pending proof of live quota ownership.

## Active interruption rehearsal

**The rehearsal CLI has no live interruption switch.** The default command reports `no_verified_controller`. A simulation uses a synthetic owner and quota. There is no option for a real PID, session, account, socket or provider executable.

```sh
checkpointer interrupt-check --provider codex
checkpointer interrupt-check --provider codex --simulate-used 100
checkpointer interrupt-check --provider claude --simulate-used 90 --safety-margin-percent 10
checkpointer interrupt-check --provider claude --surface post-tool-batch --simulate-used 100
checkpointer interrupt-check --provider codex --simulate-used 100 --age-seconds 300
```

| Output | Meaning |
| --- | --- |
| `would_request` | The synthetic case qualified for a request. No request was sent. |
| `boundary_only` | The Claude tool batch has already finished. Only a subsequent model request could be prevented at this boundary. |
| `stale`, `unverified_binding`, `unsupported` | The simulator cannot establish a safe target or mechanism. No action follows. |
| `below_ceiling` | The simulated quota did not reach the configured stop threshold. |

The CLI always reports `sent=false` and `enforced=false`. It never launches a model, signals a process, restarts work or switches to paid usage. The test harness separately checks how to distinguish a request acknowledgement from an interrupted turn.

**Costs and recovery.** Interrupting a turn cannot reverse costs already incurred. An in-flight request may consume additional tokens or credits while cancellation propagates. Tools may finish or leave partial output. A local checkpoint can preserve an explicitly selected, already-saved file. It cannot recover unsaved editor state, roll back external actions or guarantee a resumable model session. See the [interruption design](ARCHITECTURE.md) and test evidence.

## Manual budgets and the offline policy

Give both budget inputs in the same unit. The default warning is 80% of the limit. The default safety margin is zero. To warn at 70% and reserve the final 10% of a 200-unit budget, run

```sh
checkpointer ai-check --used 180 --limit 200 --warning-percent 70 --safety-margin-percent 10
```

The command reports `{"state": "stop", "source": "manual", "enforced": false}`. A warning starts at 140 and a stop recommendation starts at 180. Both thresholds are inclusive. Percentages can be decimal. The warning must be positive and strictly below 100 minus the nonnegative margin.

Exit codes are 0 for ok or warn, 2 for a stop recommendation and 1 for invalid numeric inputs. Missing required arguments produce the standard argparse usage error with exit 2. Read the JSON result before acting on an exit code. Never connect the exit code directly to a provider hook.

### Evaluate timestamped observations in Python

The offline Python API accepts snapshots supplied by the caller. It can also return `unknown` and `stale`. The manual CLI has no observation timestamps and cannot determine freshness.

```python
from datetime import datetime, timedelta, timezone
from checkpointer_guard.ai import Observation, Rule, Signal, Thresholds, evaluate

now = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
signal = Signal(provider="demo", scope="shared", source="fixture",
                metric="quota", unit="%", window="weekly")
rule = Rule(signal, limit=100, max_age=timedelta(minutes=5),
            thresholds=Thresholds(warning_percent=70, safety_margin_percent=10))
sample = Observation(signal, value=85, observed_at=now)

assert evaluate([rule], [sample], now=now).state == "warn"
assert evaluate([rule], [], now=now).state == "unknown"
later = now + timedelta(minutes=5)
assert evaluate([rule], [sample], now=later).state == "stale"
```

Use anonymous local labels and UTC timestamps. Supply absolute values as integers or `Decimal`. Each rule requires a matching observation. Keep account-wide quota windows and session-specific token counts separate. A missing observation never implies unused quota. See [architecture](ARCHITECTURE.md) for freshness and precedence, status for test evidence and [roadmap](ROADMAP.md) for planned integrations.

## Render Guard

Use a private local backup directory. The foreground watcher takes an immediate checkpoint of the saved file, then checks for changes every 300 seconds. Stop the watcher with Ctrl+C. A busy store or I/O error ends the command. Check its exit status before relying on coverage.

```sh
checkpointer checkpoint scene.blend backups --interval 300 --keep 5
checkpointer checkpoint scene.blend backups --milestone
checkpointer checkpoint scene.blend backups --audit
checkpointer blender-detect
```

Omit `--interval` for a single periodic copy. The default is five per source path. Keep each `.owner` receipt in place. Rotation skips milestones, older backups without receipts and entries with mismatched identities. They may take storage beyond the configured count. After a successful audit, copy a verified `project` payload to a **new** name ending in `.blend`. Use the original absolute source path for auditing even if the file is missing. Inspect failed `.partial` directories separately. The watcher backs up saved files only. The unsaved-copy experiment runs only in the disposable Blender test.

The isolated Blender 2.91 test now reopens an untitled checkpoint and two successive edits with remapped dependencies. This is a background-only experiment. No interactive auto-save handler is installed.

### Monitor one Blender animation

Discovery lists candidates without running them. Add `--root DIRECTORY` for a portable installation. Use a trusted, freshly saved project with a dedicated empty output directory, PNG sequence and `####` naming. Blender itself can overwrite existing output. Ensure no other process writes there. Use a new absolute log path for every run.

For a render you independently choose to run, set `CHECKPOINTER_SOURCE` to the absolute saved file and `CHECKPOINTER_EVENTS` to the new log path **only for that process**. In a fresh Blender command use `--background --factory-startup --disable-autoexec --python-exit-code 1 --python /absolute/path/to/bridge.py` before your own animation argument. The [bridge](src/checkpointer_guard/render/bridge.py) loads the project itself. Supply no positional project or later settings overrides. No add-on installation is needed. Use only trusted files and review linked assets.

```sh
checkpointer render-status run.jsonl
checkpointer render-plan frames run.jsonl
checkpointer render-plan frames run.jsonl --fingerprint CURRENT_SHA256 --stage new-frames
```

Repeat `render-status` for a fresh snapshot. Keep the adjacent `.lock` file. After the run, repeat the Blender command with just `CHECKPOINTER_SOURCE` and **without** `CHECKPOINTER_EVENTS` or any render argument. Use the printed `CHECKPOINTER_FINGERPRINT` as `CURRENT_SHA256`. Never copy the old key from the log. Omit the fingerprint if external assets or untracked overrides might differ. This conservatively schedules all frames for manual review.

The fresh probe now hashes local dependencies reported by Blender, including external textures and linked libraries. It does not package them. Old fingerprints are incompatible. Missing or unsupported dependencies can yield `None`. In that case omit `--fingerprint`. Omit it also for untracked changes, generated resources or uncertain render inputs.

`render-plan` prints frame numbers under `reuse` and `render`. Only `--stage` copies files, always into a new directory. Discard an unfinished staging result and choose a fresh destination if it fails. No production command starts or resumes Blender. See [validation limits](ARCHITECTURE.md#render-guard) and test results.

### Optional disposable checks

With the package available on the Python path, run `python -B tests/benchmark_local.py` for a synthetic local benchmark. It measures elapsed and CPU time, process peak memory and Windows process transfer counters. `python -B tests/blender_smoke.py PATH_TO_TRUSTED_BLENDER` explicitly launches temporary background processes and renders two 32 × 32 frames. Run it only when you intend to perform that test.

### Disposable render validation

Use a trusted absolute Blender executable, Tk and a private checkout with a fresh `build/render-trial-42` directory name. The runner creates that directory. For Blender 2.91 use label `291` instead of `42`. Run each step manually and inspect the previous result first.

1. `python -B tests/render_validation.py PATH_TO_TRUSTED_BLENDER prepare 42` creates a tiny fixture, exercises periodic and milestone copies, exits its private renderer after the third write and damages only the test outputs. Inspect the printed plan.
2. `python -B tests/render_validation.py PATH_TO_TRUSTED_BLENDER recover 42` explicitly renders the three planned frames into a new directory alongside the verified copy.
3. `python -B tests/render_validation.py PATH_TO_TRUSTED_BLENDER measure 42` runs short comparisons and checks the recovered sequence against the reference.

 These scripts leave local test evidence under the chosen build directory for inspection. They are separate from the desktop and unit test suite.

## Roadmap
- Extend compatibility tests for client versions and operating systems.
- Keep provider controls in rehearsal mode pending explicit approval and host validation.
- Expand Blender version coverage, asset tracking and image format validation.
- Manual approval before restarting stopped work.
- Windows and macOS integration tests before claiming support.

## Tests

After installation, run `python -m unittest discover -s tests -v`. To run directly from the project root without installation, use either command below in a fresh shell.

PowerShell

```powershell
$env:PYTHONPATH = (Resolve-Path -LiteralPath src).Path
python -B -m unittest discover -s tests -v
```

macOS and Linux

```sh
PYTHONPATH=src python3 -B -m unittest discover -s tests -v
```
