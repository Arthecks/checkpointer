# Checkpointer roadmap

**2026-12-13 · Proposed sequence for the 0.1 alpha**

## Desktop milestones

- Phase 13 fixed Codex selection next to subagent rollouts, explained reached Codex limits, added a consent-based Claude Code status line bridge, a first-run integration wizard and Settings › Integrations, and placed the knot logo in the sidebar.
- Phase 12 prepared a standalone Windows release with the approved knot logo: single-file EXE, per-user setup and uninstall, portable ZIP, verified without an installed Python. Not published.
- Phase 11 completed offline release-safety checks: hardened checkpoint publication against redirection, replacement, disk-full and abrupt exit; removed a Tk timing flake; and ran an offline concurrent reader soak. No live AI intervention, provider request or publication.
- Phase 10 verified Render Guard on Blender 2.91.0 and 4.2.23 LTS, including live event display, deliberate worker exit, manual selective PNG recovery and measured bridge overhead.

- Phase 7 is preserved at the approved design tag `design-v3.2`.
- Phase 9.5 verified one real Codex Business shell turn with a disposable checkpoint, confirmed interruption and manual continuation required. Keep real model tests subject to separate approval. Keep Claude protection disabled until a trusted host can bind live quota to the specific command. Preserve the development session and the 8.2 Liquid Glass interface.
- Phase 9.4 correlates the Codex creator, selected workspace and quota source. The read-only findings distinguish the active workspace from older ones.
- Phase 9.3 adds opt-in managed protection for one launched Claude Code or Codex turn. Isolated verification used the installed clients and synthetic account evidence. Live use needs an independently verified host account and quota source plus separate request consent. Keep independent sessions advisory.
- Phase 9.2 verifies both quota windows and reset times against existing Claude Code terminal replies. Keep the evidence limits explicit. Compare a future normal successful session with the client display when available. Do not send a prompt to refresh a sample.
- Phase 9.1 adds isolated terminal pairing, concurrent reply isolation, Desktop history and end-to-end notification tests. Validate genuine callbacks separately on supported surfaces with explicit consent before any real model call.
- Phase 9 adds passive local polling, threshold notifications, opt-in single-file protection and an isolated controller contract. Outstanding work includes verifying real Claude status-line forwarding and proving ownership in a trusted host before any account intervention.
- Phase 8 delivers a native Windows-tested Tk client, six views, local preferences, offline packaging and bounded playback.
- Before release, check macOS and Linux visibility behavior, alternative display scales, keyboard accessibility and decoder availability. Validate the render view against more supported Blender builds. Keep all AI controls advisory and retain explicit schedule consent.

The baseline and four AI Guard phases are complete through isolated interruption rehearsal. Phase 5 adds local Render Guard tools. Phase 6 validates selected integrations and performance. The [architecture](ARCHITECTURE.md) defines the measurement and safety rules for each phase.

## Product priorities

1. Explain what was measured, how recently and what the local guard can do.
2. Prevent avoidable new work at explicitly enabled, tested boundaries.
3. Preserve progress and give the user control over recovery across AI and rendering workflows.

Keep development local and free of additional usage. Use synthetic fixtures and standard-library tests. Do not start provider jobs, change accounts, activate hooks, publish packages or restart stopped work as part of the test plan.

## Phase 1 · Offline decisions and regression tests (complete)

**Delivered.** The offline Python API evaluates scoped observations. The three existing commands retain their default behavior. Two optional `ai-check` percentages configure the warning and safety margin per invocation. See the [usage guide](docs/REFERENCE.md). No provider adapter, database or changes to client settings were introduced.

- Lock down CLI behavior for valid, warning, stop and invalid inputs. Cover zero and negative limits, invalid warning fractions, non-finite numbers and exact decimal boundaries.
- Model separate quota windows, manual budgets, token counts, estimates and unavailable charges. Inject the clock. Distinguish missing and stale evidence from zero.
- Test mixed windows, simultaneous warning and stop, expired resets, future timestamps, duplicate samples, conflicting scopes and incompatible units.

**Exit criteria.** All baseline tests and new tests pass on supported local interpreters. The same inputs and clock give identical results. No test requires a provider client, network, credentials or real project. No unknown input produces a false all-clear.

## Phase 2 · Read-only provider adapters (complete)

**Delivered.** [Read-only status](docs/REFERENCE.md) supports independent imports, isolated simulations and an explicit local Codex metadata check. A provider can fail without suppressing the other report. No hooks, provider account requests, new model turns or background services are required.

- Cover synthetic Claude status line and SDK result data, Codex completed-turn JSONL and simulated App Server notifications. Keep source versions explicit.
- Test missing first-response data, context compaction, optional windows, multiple buckets, cached tokens, repeated events, partial records, malformed input, oversized payloads and unknown versions.
- Provide an offline report showing source, unit, scope, age, reset, limiting rule and recommended action. Keep `enforced=false`. Exclude raw events from reports. A local Codex read selects a single metadata event from a bounded tail only on request.

**Exit criteria.** Golden fixtures match the documented fields. A replay cannot double-count usage. Synthetic secrets appear nowhere in reports, diagnostics or files written by the guard. Missing prices remain unknown. No extra call is made to fill a gap.

**Remaining validation.** Claude Code and App Server input formats have fixture coverage. A Windows Codex rollout was checked locally. Verify additional client versions, live Claude metadata and other operating systems when available. No simulated result qualifies a client for enforcement.

## Phase 3 · Prompt protection rehearsal (complete)

**Delivered.** Version-pinned Claude Code and Codex adapters simulate prompt refusals only. [Setup and rollback](docs/REFERENCE.md) are limited to disposable fixtures. Live settings remain unchanged and no production version is enabled.

- Test event-specific encoders for `UserPromptSubmit`. Simulate pass, refusal, stale data, disabled hooks, duplicate callbacks, timeouts and invalid responses. Never emit a blocking `Stop` decision.
- Keep simulations in memory and independent across concurrent sessions. No shared quota cache or automatic latest-session binding is assumed.
- Document manual setup, coexistence with existing hooks and status lines, a no-cost self-check and removal. Keep client configuration untouched by default.

**Exit criteria.** A compatibility table records client version, surface, OS, observed events and failure behavior. Only verified combinations may claim prompt blocking. Untested combinations remain advisory. A simulated refusal never sends another prompt or starts a process.

**Before live activation.** Verify account and event binding, user intent, trust restrictions, timeout behavior, command quoting and safe rollback on each target surface. Do not enable a gate based on a version match or synthetic test. Live activation requires explicit separate approval.

## Phase 4 · Interruption feasibility and dry runs (complete)

**Delivered.** Separate Claude and Codex simulators, a dry-run command, strict synthetic ownership checks, pre-request checkpoint tests and an AI Guard code review. The [compatibility limits](ARCHITECTURE.md) keep all real targets disabled.

- Exercise Claude streaming interruption, completed tool batches and Codex App Server turn cancellation with isolated peers. Cover PID reuse, account changes, delayed events, missing acknowledgements and concurrent attempts.
- Distinguish a request to stop from confirmed interruption. Explain that running tools and completed side effects may remain. Require a new user decision for any restart.

**Exit criteria.** No unrelated work is affected. Every ambiguous outcome is visible. No automatic retry, process termination, silent resume or provider setting change is possible. If reliable control cannot be demonstrated, retain manual interruption guidance.

**Before any live work.** Require separate approval, a trusted client controller, an independently verified account and target association, current quota data, bounded I/O and proof that a request cannot follow a completed turn into a different one. An active request may still consume additional resources. No interruption restores prior charges.

## Phase 5 · Render Guard

Keep this track independent of AI Guard. Use only disposable project copies and synthetic image sequences until explicitly approved.

1. Implemented saved-file checkpoints, independent milestones, periodic rotation and integrity audits.
2. Implemented a Blender event bridge, frame duration estimates and unexpected exit reporting.
3. Implemented PNG recovery previews and verified staging into a new directory.

**Verified on Windows with Blender 2.91.0.** Two disposable frames recovered to a new location with unchanged source and output hashes. Rerendering and resuming require explicit approval.

**Remaining validation.** Exercise macOS and Linux, large scenes, additional dependencies, partial save detection and other output formats. Future Remotion and HyperFrames adapters can reuse the local event contract.

## Phase 6 · Integration and reliability

- Verified read-only Codex thread correlation on Windows. Claude status line comparison remains fixture-tested. Live controls remain unavailable.
- Measured local CPU time, peak memory and process I/O. Reduced small rollout reads, combined PNG validation and hashing, and removed a redundant project hash pass.
- Added rotation receipts and dependency-aware fingerprints. Verified a disposable 2.91 copy of an unsaved edit and rejection of changed textures and linked libraries.

## Phase 6.1 · Critical integration checks

- Added bounded Claude Desktop and VS Code OTLP metrics import. Actual export availability remains unconfirmed.
- Checked Codex 0.177.1 schemas, added active root and experimental workspace comparisons, and rejected crossed accounts. Only the local rollout correlation was exercised against real session metadata.
- Ran the [offline hook validation](HOOK_VALIDATION.md). Provider-hosted verification remains pending a supported, free event and separate authorization.
- Reopened an untitled Blender 2.91 checkpoint and two edited copies from nested directories. Verified hashes and relative asset paths. No interactive handler was installed.

### Remaining release gates

- Validate existing Claude metrics and quota snapshots against their respective client displays without generating new traffic. Establish independent Codex account and turn ownership before considering any live controls. Follow the [validation procedure](ARCHITECTURE.md#validation-before-any-live-control).
- Validate interactive copy safety, more dependency types and large projects before expanding recovery claims.
- Benchmark long event logs and large asset sets on representative systems. Test physical storage faults, OS-specific locking, permissions and concurrent writers. Review store access controls.

## Differentiation to validate

[ccusage](https://ccusage.com/) already summarizes local usage and estimated costs across clients. [CodexBar](https://github.com/steipete/CodexBar) already presents provider limits, credits and reset windows. These are reference points, not a claim of exclusive features.

| Proposed advantage | How to demonstrate it |
| --- | --- |
| Explain whether a new action can be protected | Show a current quota, an expired window and an unsupported client side by side. State exactly what a gate can reject. |
| Minimize data collection | Run the offline checks with no credentials, transcript directory or network. Verify that only allowed numeric fields survive. |
| Connect cost awareness with creative recovery | Demonstrate a budget warning, a verified saved copy and a missing-frame plan in one local workflow. Leave every restart to the user. |

## Readiness checks

- Run regression tests on Windows, macOS and Linux, including Python 3.10 and a newer supported interpreter. Cover paths with spaces, Unicode, permissions and concurrent file access. Report untested combinations.
- Repeat the verified Windows Python 3.13 offline editable installation and entry point checks on other target systems. Review the distribution license before any future release. This tree has no license file.
- Recheck official provider contracts linked in the architecture against the intended client versions. Simulation alone does not certify real client behavior. Any live validation involving account access or additional usage is outside this plan.
- No GitHub or PyPI publication is scheduled.
