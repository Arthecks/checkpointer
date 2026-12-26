# Checkpointer architecture

## Phase 9.5 · Disposable Business verification

The Windows-only [manual runner](tests/business_smoke.py) is outside test discovery and the installed package. It starts its own Codex 0.177.1 App Server in a temporary directory. The original rollout identifies the expected user and workspace and supplies an excluded thread ID. Only the new ephemeral root can be addressed. Preflight waits for startup notifications, verifies an idle root and samples both windows with the new thread ID between login checks. Without `--run-business` it stops there.

The explicit live path uses a single fixed PowerShell counter. [Thread shell commands](https://learn.chatgpt.com/docs/app-server#run-a-thread-shell-command) run outside the thread sandbox. The runner accepts no command text, prompts or resume targets. It checks actual file activity, a matching user shell item, active thread state and fresh quota with stable resets. Only this launch gets a local ceiling below current five-hour usage. The private process, thread and turn must match the authority target.

The regular prompt path and this shell test share `_Session.monitor`, checkpoint verification, dispatch and terminal validation. The runner also checks the stopped item, original bytes, milestone and digest, then observes the idle thread and counter past the expected finish time. It revokes the authority and closes its own stream. It never retries a command.

## Workspace authority

Phase 9.4 separates read-only identity checks from control. No credential store, raw event spool or persistent identity cache is introduced. A process-random key makes in-memory comparisons of user and workspace scoped to one process. The opaque account generation changes for every managed launch, even when the same person switches back.

### Read-only identity

The optional Codex probe uses a separate stdio App Server. It requires matching host and root rollout IDs plus the observed `account_scoped`, `creator_user_id` and `creator_account_id` fields. These are version-sensitive local metadata. The [App Server](https://developers.openai.com/codex/app-server) thread response itself has no equivalent owner fields. A separate connection can report an unloaded thread even while the desktop is active.

After startup, correlate `account/read` without refresh, experimental `accountSession/list` without workspace refresh, `thread/read` without turns and `account/rateLimits/read`. Read the account and login selection again. Require one active session, the same user, selected workspace, matching routing when provided, and the same account ID on the quota. Reject conflicting workspace kinds. The installed client can omit the kind. Accept only compatible `plus` or `team`/`business` plans and a standard Codex bucket with independent 300- and 10,080-minute windows. Compare resets with a fresh local event. Percentages can move between reads. Account notifications during the comparison invalidate the result.

The local reader keeps its metadata fast path. A scoped rollout with a conflicting plan, unknown quota source or older workspace sample cannot supply current quota in that cache. Alert deduplication resets when the observed workspace or plan changes. Silent changes outside the observed stream cannot be inferred. Neither the local cache nor the standalone check supplies control evidence.

### One generation per managed turn

The trusted host can create `WorkspaceAuthority.codex(account, sessions)` or `WorkspaceAuthority.claude(status)` from correlated login evidence before a launch. Pass the authority to `ai.managed.run` and await its `ready` event on the same loop. A missing `target` means the generation ended. Independently verify the target against the owned process, authenticated connection, root operation and original measurement before calling `publish(owner, observed=..., account=..., quota=..., sessions=...)`. Never echo a target with an untrusted measurement.

- Codex requires the account and session results again, plus the matching rate-limit response. Recheck ordinary usage permission. Reject incompatible plans, crossed IDs, bucket conflicts and spend-control projections.
- Claude requires a first-party subscription login with a future expiry. A trusted host must independently attest `email`, `orgId`, `subscriptionType`, `extraUsage=false`, `session_id`, `command_uuid` and both `rate_limits` windows on the same connection. These additional fields form a host projection. The [Claude status line](https://code.claude.com/docs/en/statusline) alone cannot supply them. Do not infer a user from Desktop organization history.

Call `revoke()` immediately on any account, workspace or login change, disconnect or loss of trust. An unsigned quota notification clears the snapshot and requires a later verified observation. Malformed, conflicting or expired evidence revokes the generation. Changes during checkpoint preparation suppress delivery. Completion clears the generation. A submitted request sets `manual_resume_required` even if its outcome remains unconfirmed.

## Phase 9.3 · Managed turns

`ai.managed.run` creates one child with private stdin and stdout, no shell and no attach or resume path. The caller supplies an absolute trusted binary, directory and dedicated environment. Request consent and a per-launch policy are independent. The policy does not persist. Normal desktop imports, refresh intervals and caches are unchanged. No watcher or file I/O for protection starts when it is disabled.

| Transport | Required binding | Interrupt and confirmation |
| --- | --- | --- |
| Claude Code 2.1.330 | New random session and user command UUIDs, matching command start, initialization version and working directory. One streaming request, no session persistence, built-in tools disabled. | The [SDK interrupt control request](https://github.com/anthropics/claude-agent-sdk-python/blob/main/src/claude_agent_sdk/_internal/query.py) goes to the exclusive stream. Require a matching control response and a [terminal abort](https://code.claude.com/docs/en/agent-sdk/python) naming exactly that user command and session. The wire format is version-sensitive. |
| Codex 0.177.1 | Private [App Server](https://developers.openai.com/codex/app-server) stdio connection, matching initialization and ephemeral root thread, session ID, directory, turn start response and notification. Read-only sandbox with no permission approvals. | One `turn/interrupt` names that thread and turn. Require the matching empty acknowledgement and `turn/completed` with status `interrupted`. Either can arrive first. |

### Verified account and quota contract

The trusted embedding host supplies a dedicated `Authority` per launch. Its `account` is a nonempty opaque label unique to the authenticated account generation, captured before launch. Its `changed` is an exclusive `asyncio.Event`. On the same event loop, publish a new snapshot and signal the event for every change or revocation. Account changes invalidate the generation permanently. No polling, network fetch or blocking work belongs in `read_owned(target)`.

The target is a challenge for comparison. Return `None` unless the host has independently verified that the account and both measurements belong to this connection, child process and active operation. Returning the supplied target with counters from a local file defeats the trust boundary. The product has no generic live billing identity service. A trusted host must supply this evidence externally. The isolated client test supplies synthetic evidence only.

Return immutable `OwnedLimits` with the original UTC observation time, two `Observation` values and the exact target including its in-memory instance. Use the signal fields in the Phase 9 contract below. Keep a stable snapshot until a genuine update. Samples must be from this run, less than five minutes old, with plausible future resets. Missing data, conflicting same-time updates and clock reversal cannot authorize delivery. A changed snapshot during preparation consumes the attempt.

The reader continues processing terminal events while a worker saves a non-rotating milestone. The checkpoint manager compares source and copy digests and publishes a SHA-256 sidecar. The worker reopens and verifies the result. The event loop checks file identities, ownership, connection state, deadline and latest evidence again in the same dispatch step. Only one control write is possible. A three-second preparation budget limits dispatch, and a separate three-second confirmation deadline bounds the wait after submission. A slow file copy can outlast the budget. No OS signal, forced termination, retry or automatic restart is used.

An acknowledgement alone leaves the outcome unconfirmed. A completion may race a request at the remote endpoint. A matched abort does not prove causation or stop work in other clients. The checkpoint covers one saved file. Unsaved buffers, transcript state, billing and recovery remain outside this operation.

## Phase 9.1 · Binding and fallback

The paired launcher assigns an ephemeral UUID to a new CLI session and passes it to the monitor via its child environment. The Claude reader checks the requested session, exact transcript path, root assistant event and freshness. The v2 bridge uses a SHA-256 digest of the transcript path and UTC reply timestamp to isolate simultaneous replies. It stores up to eight associations under a local writer lock with atomic replacement. A digest prevents accidental cross-session joins. It provides no authentication. Timestamp-only v1 records cannot supply quota. An explicit session must match uniquely. No fallback to a different session is allowed.

The optional Desktop history reader recognizes version 2 with strictly increasing millisecond timestamps, one organization and bounded integer fh/sd percentages. It reads at most 512 KiB of one local file. The organization is discarded. The field interpretation is experimental and isolated from observations, alerts, checkpoints and authorization. Explicit Claude profiles or sessions skip this fallback.

Codex checks UUID-bearing rollout headers even for unbound discovery, rejects conflicting aliases and child indicators, and searches a small set of date partitions around older UUIDv7 creation times. Evidence of an ID match is separate from live process liveness and billing authority. Never infer ownership from a local log, session variable or Desktop history. The optional host gate remains disabled.

## Phase 9 · Local observation and owned turns

The desktop checks both providers on one worker every five seconds when available. Foreground work and dialogs take priority. A manual import suspends automatic replacement for that provider. A cache hit uses file metadata and a process-local key, without rereading content. Codex uses the bounded rollout reader. Claude limits discovery to 1,024 direct project and file entries and 128 KiB of one top-level JSONL tail. Ties, incomplete writes, conflicting session IDs and unsupported shapes are unavailable. The latest Claude assistant record provides per-reply counters. This file format is an implementation detail. The optional status-line bridge compares the session and transcript path and associates quota with a reply-specific digest. This is a freshness proxy. It cannot authenticate an account or the age of an upstream cache.

Desktop alerts require one unambiguous local account window, an observation less than five minutes old, a valid future reset within the window duration plus one minute of tolerance, and a threshold crossing or an initial elevated sample. Deduplication is in memory per provider and duration. The higher level can issue one more notification before reset. Imports, simulations and unavailable data cannot initiate an automatic checkpoint. This is a single saved-file milestone, with no unsaved editor buffers or conversation state.

`ai.protection.TurnGuard` is a disabled-by-default embedding API. Only an exclusive client controller can supply the trusted host interface. It must create a unique Target per turn with independent account, session, process and turn ownership. `read_owned()` must return an immutable OwnedLimits from that connection with both verified account percentages (source `owned-connection`, windows `five_hour` and `seven_day`, default bucket), or None when uncertain. Local files and the desktop have no such authority. Do not convert a file capture into an attestation.

The host creates one TurnGuard for the approved turn and exact client version, with `enabled=True` only for explicit consent. Call `attempt(host, prompt=raw)` synchronously at an authenticated prompt boundary or `attempt(host)` on a quota event. The host supplies `cwd` for prompts, `checkpoint(target)` for a verified local snapshot, and `commit(target, reading, command)` for serialized delivery. The latter must recheck identity, account generation and current quota under the controller lock, then immediately deliver only to the owned connection. The Claude SDK marker denotes a direct method call. Never evaluate it as code. Reserve the Codex request ID on the isolated stream. A three-second dispatch budget rejects late preparation but cannot preempt blocking host code. No retries. Submission alone cannot confirm cancellation. Require a matching terminal event. Already incurred costs remain and in-flight work may continue consuming quota.

The shipped desktop and neutral command hooks cannot supply these ownership guarantees. They do not call TurnGuard or attach to unrelated sessions.

## Desktop

The Python desktop client imports the existing readers, quota policy, render event parser and checkpoint manager. A single executor serializes local file jobs. Tk owns all widget updates. Numeric observations expire on scheduled boundaries. Imported snapshots retain their provenance. The desktop never imports hook setup or interrupt adapters.

Canvas uses empty V3.2 surface textures, native text and finite elapsed-time spring updates. The application has no embedded browser. One optional FFmpeg child composites bundled VP9 alpha frames over the matching blank panel crop and pipes RGB pixels to a three-frame queue. The fixed geometry in CLIPS controls both the crop and the Canvas position. No intermediate frame files are written. Closing a view releases only this owned decoder. Motion off or window unmapping ends tweens and releases the child. Windows also checks nine canvas hit points every 350 ms while motion is enabled, because a covered window can remain mapped. This is an approximation for partial coverage. On other systems Tk visibility events are used. Periodic backup consent is separate from decorative motion.

Glass sheets share the main Canvas. A flat text input preserves editing and selection. The application delegates file selection to native pickers. Language is resolved when drawing so existing activity and filters survive language changes. Pointer updates coalesce over 15 ms, move cached light textures and stop after a finite entrance. A stationary pointer schedules no repeating hover loop.

Static imagery, per-state button faces and elastic marker sprites reuse the approved design. Canvas approximates the optical response. It does not reproduce arbitrary background refraction or stylus force. No synthetic usage trends or render history are generated.

## Render Guard

The standard-library modules under `checkpointer_guard/render/` run independently of AI policy. The host uses Python 3.10+. The bridge, asset scanner and lease module also run in Blender's bundled Python. Discovery checks PATH, standard locations and supplied roots without executing candidates. It makes no version claims from directory names.

### Saved projects

`Manager` partitions a private store by normalized source path hash. One nonblocking OS lock serializes cooperating writers per project. The watcher skips unchanged file metadata. Each copy is flushed and synced in a unique partial directory, hashed against the source, checked for metadata changes and published by same-directory rename after syncing its checksum. A failed save removes its own partial directory; only a crash leaves one behind. After a restart, the watcher and the desktop app skip a source that still matches the newest owned periodic copy. Rotation targets verified periodic entries only. Milestones, incomplete entries and suspicious contents may exceed the cap. Audit after failures. File sync and rename cannot guarantee directory durability through a hardware failure. A stable but unfinished source can pass a byte comparison. Work from completed saves.

Each new periodic entry gets a separate store receipt bound to its generated name, directory identity, payload and checksum file metadata and expected digest. Rotation requires a matching receipt, regular single-link files, an exact file set, a full payload verification and a second identity check. A crash before receipt creation leaves an unowned copy. Audit reports byte integrity independently of eligibility for deletion. The receipt protects against accidental substitution. A writer with full store access could forge it or race filesystem operations. Use a dedicated local directory with private permissions.

### Adapter contract

One exclusive JSON Lines file per animation. The version 1 header carries `start`, `end`, `step`, `format` and a nullable `fingerprint`. A completed write contributes `frame`, `seconds` and a nullable `sha256`. A final `status` is `complete` or `cancelled`. Use nonnegative unique frame numbers. Future Remotion or HyperFrames writers can implement this contract and hold the same adjacent lock. They are currently unimplemented.

The bridge uses Blender's [application handlers](https://docs.blender.org/api/current/bpy.app.handlers.html?highlight=handler) for initialization, write completion, cancellation and completion. It resolves [frame paths](https://docs.blender.org/api/4.2/bpy.types.RenderSettings.html) through Blender. Respect [argument order](https://docs.blender.org/manual/en/latest/advanced/command_line/render.html). Background 2.91 reported [dirty state](https://docs.blender.org/api/current/bpy.types.BlendData.html?highlight=is_dirty) immediately after loading. The isolated loader instead checks file hashes around [opening with scripts disabled](https://docs.blender.org/api/4.2/bpy.ops.wm.html) and compares the initial fingerprint at render start. Optional engine fields allow older Cycles and newer Eevee APIs.

The reader ignores an unfinished final line and rejects duplicate or out-of-range events. It computes mean wall time between writes including startup on the first frame. ETA uses that mean times remaining frames. An unlocked lease without a terminal event indicates unexpected exit or lost final telemetry. A missing lease gives unknown status. No idle timeout, process signals, persistent watcher or restart. This cannot diagnose hangs. Each status query reads the event history once and retains one record per written frame. Hashing costs sequential disk reads and can slow large renders.

### Recovery boundary

The project digest, dependency manifest, Blender version, scene, frame range, engine, dimensions, image settings, color transform and selected sampling options bind recorded output to a fresh probe. Refuse reuse without matching fingerprints, a recorded matching frame hash and successful structural validation. Hash PNG bytes in the structural pass. Hashes do not authenticate a maliciously rewritten log or store.

The bridge collects unpacked [Blender paths](https://docs.blender.org/api/3.4/bpy.utils.html), image paths and linked libraries. It hashes each distinct supported path and its content once per load. Only the aggregate fingerprint leaves the process. Per-frame checks use file metadata and invalidate subsequent reuse on detected changes. An independent probe rebuilds the manifest from bytes. Missing files, unsupported image sequences or tiles, directories and sets above 4,096 files disable fingerprints. Use trusted local inputs only. Mounts, external scripts, runtime edits, procedural assets, unreported dependencies and concurrent changes that evade metadata checks remain risks. Neither the watcher nor this manifest copies external dependencies.

The isolated `blender_copy.py` experiment uses [save_as_mainfile with copy enabled](https://docs.blender.org/api/current/bpy.ops.wm.html?highlight=append). A synchronous guard rejects reentry and interactive use. Each save has its own partial directory. It checks Blender's return value, active path, saved source metadata and nonempty payload, syncs the payload and SHA-256 sidecar and publishes by directory rename. These copies never enter periodic rotation. Failed copies remain partial. Use a private disposable directory. The smoke test independently reopens all three checkpoints and verifies the original source hash. Remapped paths with parent components are normalized only if strict filesystem resolution agrees. Interactive save handlers, dirty state, undo, packing and real power loss still need validation.

Only single-view numbered PNGs such as `0001.png` qualify. The scanner streams chunks, CRCs and deflate output and checks scanline lengths, filters and termination. Supported inputs use 8 or 16 bits, grayscale or RGB with optional alpha, no interlacing and at most 512 MiB of inflated scanlines. This is a structural check with no visual quality guarantee. Other formats need their own validators. The legacy `render-scan` remains a presence check. Staging rehashes each temporary copy before publishing it. Existing frames are never repaired in place.

## AI Guard

### Claude metrics

The optional OTLP decoder consumes [Claude Code metrics](https://code.claude.com/docs/en/monitoring-usage) already available to a local caller. It accepts one resource named `claude-code` or `claude-code-desktop`. Require `session.id` and an unambiguous `app.entrypoint` of `claude-vscode`, `claude-desktop` or `claude-desktop-3p`. The dedicated Desktop service can identify the surface without the optional entrypoint. Reject mixed session IDs, intervals, temporalities, conflicting surfaces and duplicate model/type series. A collector may need to isolate one interval first. Logs and traces are outside this input.

Only monotonic sums for `claude_code.token.usage` and `claude_code.cost.usage` are used. The decoder keeps cache reads and writes separate and never combines successive exports. Session IDs and model labels are used only in memory. No rate-limit percentages are inferred. Missing or differently configured telemetry can produce no usable observation. Claude status line input remains a separate path for quota windows.

### Codex host snapshot

The [App Server](https://learn.chatgpt.com/docs/app-server) contract was checked against local Codex 0.177.1 TypeScript schema generation with and without experimental fields. The following JSON object is a Checkpointer projection assembled by a host from correlated replies on one connection. It is not a Codex wire method. Keep it in memory and discard on disconnect, account update, turn change or mismatched response IDs.

| Field | Source and permitted contents |
| --- | --- |
| `account` | `account/read` with refresh disabled. Retain only `type` equal to `chatgpt`. |
| `thread` | `thread/read` without history or resume. Retain `id`, `sessionId`, `parentThreadId` and `status` containing only `type`. Require active status, null parent and both identifiers equal to the host root thread. This deliberately excludes child threads. |
| `limits` | Existing `account/rateLimits/read` result. Keep `rateLimits` or `rateLimitsByLimitId`, optional `accountId` and `ordinaryUsageAllowed`. Project buckets to `limitId`, `primary` and `secondary` and windows to `usedPercent`, `windowDurationMins` and `resetsAt`. An explicit false or null permission fails the comparison. |
| `identity` (optional) | Experimental `accountSession/list` output reduced to `activeSessionId` and `sessions` plus `userId` from `account/read`. Keep only `sessionId`, `userId`, `isActive` and `selectedWorkspaceAccountId` per login. No emails, names, images, authentication data, previews or turns. |

An optional identity comparison requires one active login, matching active login and user IDs, and a selected workspace matching the quota response's account ID. The login ID and thread session ID belong to different namespaces. The thread schema lacks an independently comparable account owner. Imported status and timestamps can be forged or replayed. The comparator therefore reports only advisory evidence. It never sets `account_verified` or enables a hook. An `account/updated` notification invalidates a mixed JSONL import.

### Validation before any live control

Follow the [isolated procedure](HOOK_VALIDATION.md) for prerequisites, negative tests and cleanup.

1. Run offline `hook-check` and `interrupt-check` with exact supported versions, synthetic ceilings, stale and mismatched sessions. Exercise the neutral observer in an isolated interpreter. Require exit 0 and empty stdout and stderr. Rehearse fixture rollback and compare the original bytes.
2. For passive verification only, compare metadata already supplied by a host. `--claude-session` requires stdin and an independent session ID from the host environment. Require original measurement time and [status line windows](https://code.claude.com/docs/en/statusline). A local Codex match is an advisory thread correlation. Neither environment variables nor local files attest to the signed-in account. Never replay raw conversations or write IDs to disk.
3. A future live observer requires separate consent and an isolated, supported client. Verify that a neutral callback passes through normally with no visible output and no additional model request. If no free passive event exists, stop at the synthetic test. Do not change a running user's configuration.
4. Before a future interruption trial, require explicit scope and authorization, independently verified account and controller ownership, exact session and turn, a fresh complete account quota and a disposable target. Recheck after checkpointing. Use a mock transport until a provider-supported zero-cost test exists. Record only sanitized outcomes. Require the terminal event, suppress retries on timeout and never resume automatically. A request acknowledgement alone cannot establish a successful interruption.

**Phase 4 interruption rehearsal implemented · 2026-12-12**
See current behavior and [delivery phases](ROADMAP.md). The offline evaluator, read-only adapters, isolated hook rehearsals and interruption simulator are implemented. Live prompt enforcement, cross-process quota persistence and interruption remain inactive.

## Decision

Start with a short-lived, offline Python process that explains a decision for one observed action. Keep the existing CLI stable. Add blocking only at tested boundaries that the user has explicitly enabled. No daemon, hosted service, credential store, model request or change to provider limits is required.

A simulation can show how a client-specific adapter would decline a new prompt. It cannot guarantee a final bill, stop work on another device or reverse work already performed.

## Components and data flow

The policy and data model live under `checkpointer_guard/ai/`. The manual entry point remains in `checkpointer_guard/cli.py`. Use the Python 3.10 standard library. Keep provider imports out of `core.py` and leave snapshot and frame scanning independent.

| Component | Responsibility |
| --- | --- |
| `cli.py` and `ai/status.py` | Accept manual budgets or read-only status options. Isolate provider input errors and produce a single versioned JSON report. |
| `ai/adapters/common.py`, `claude.py`, `codex.py`, `local.py` | Bound input, identify supported formats and turn numeric metadata into scoped observations. No provider process or connection is needed. |
| `models.py` | Immutable observations, required signals, findings and decisions. Keep values, units, timestamps, source and scope together. |
| `policy.py` | Pure evaluation with an injected clock. Reuse `core.budget` for valid comparable scalars. No file, process or network access. |
| Planned `state.py` | Optional exchange of minimal observations between separate local invocations. Start in memory. |
| `ai/report.py` | Apply the phase 1 quota policy and describe freshness, coverage, advisory action and fixed reason codes. Reporting is separate from hook stdout. |
| `ai/hooks/claude.py` and `codex.py` | Pin exact simulation profiles and create provider-specific command entries and inert denial responses. |
| `ai/hooks/preview.py` and `cli.py` | Check synthetic scope, evidence and thresholds. Print a non-executable summary for the user. |
| `ai/hooks/__main__.py` | Read a bounded command event and return silently without launching, denying or restarting anything. |
| `ai/simulation.py` | Share strict synthetic quota validation between prompt and interruption checks. |
| `ai/interrupt/` | Model provider-specific request and completion formats, one-attempt control and dry-run CLI reporting. |
| `ai/hooks/setup.py` | Preview, stage and reverse a single insertion in a disposable configuration fixture. |

Proposed flow for a future, separately authorized live hook

1. Identify the provider, client version, event and local mode from trusted configuration. Reject unexpected shapes. Never execute instructions from event data.
2. Read observations for the same scope. Check freshness and units independently for each required window.
3. Evaluate the most restrictive applicable rule. Report the limiting window, source, observation time, reset time if known, reason and available action.
4. In advisory mode, return no blocking instruction. In an enabled gate, respond only to a supported event. Keep the recommendation, response sent and confirmed outcome separate.

## Measurement contract

| Signal | Meaning | Policy use |
| --- | --- | --- |
| Provider quota used (%) | Fraction consumed in one identified bucket and window. Keep each reset separate. | Compare each window to its own threshold. Convert remaining to used only when the source explicitly defines remaining percent. |
| Context occupied (%) | Capacity taken by the current model context. Compaction can change it. | Informational only. Never substitute it for account quota. |
| Tokens | Counts scoped to an attempt, turn, context or session. Preserve input, output and cache categories. | Compare to a user-defined token budget at the same scope. Do not add cache hits or reasoning tokens twice. |
| Estimated API cost | Provider estimate or a local calculation using model, dated price table, currency and disjoint token categories. | Label as an estimate. Missing rates or ambiguous categories give an unknown estimate. No automatic price downloads. |
| Actual charges | Subscription fee, purchased credits, overage and API invoice are distinct billing records. A balance alone cannot establish a charge. | Unavailable to the offline guard. Refer users to provider billing records. Never derive a charge from another row. |

Represent numbers with finite `Decimal` values or nonnegative integer counts. Validate bounds and reject unit mismatches. Keep a metric kind, unit, opaque local scope, provider, source, bucket, window, observation time in UTC, optional reset time, value and measurement basis. Do not use email addresses or account IDs as keys.

Use one authoritative source per metric and scope. Replace snapshots, never sum percentages or cumulative counters. Count distinct deltas only when a stable event identity exists. If ordering, deduplication or attribution is uncertain, mark the aggregate unknown. Local totals can miss concurrent sessions, background work or other devices.

## Read-only adapter contracts

The CLI processes each provider separately. An in-memory `Capture` holds observations, a timestamp, a source category and fixed issue codes. Each signal source includes the origin and the format, so fixtures and imports cannot match a local signal. Origin is selected by the acquisition path. A JSON field cannot promote an import to local. The client cannot authenticate a local file or verify a caller's timestamp. Reports do not persist across calls.

| Source | Accepted evidence | Interpretation |
| --- | --- | --- |
| Claude [status line](https://code.claude.com/docs/en/statusline) | Optional five-hour, seven-day and gateway spend windows, reset epochs, context counters and estimated USD | Context totals already include cache input. Prefer combined counts when available. Empty context after compaction supplies no new count. Preserve gateway dollar ceiling separately. |
| Claude [SDK result](https://code.claude.com/docs/en/agent-sdk/typescript) | `type=result`, `usage` and `total_cost_usd` | Main-loop tokens can exclude other work covered by the cumulative estimate. Never add model subtotals or resumed totals again. |
| Codex [exec JSONL](https://developers.openai.com/codex/noninteractive) | Last completed turn's usage | A following start or failure invalidates the earlier turn. Cached input and reasoning output are breakdowns. |
| Codex [App Server](https://learn.chatgpt.com/docs/app-server) | Existing response or notification, including [thread totals](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/schema/typescript/v2/ThreadTokenUsage.ts) | Prefer the multi-bucket view to its compatibility copy. Use primary and secondary windows separately. Project nonstandard IDs to report-local labels. Retain the last rate event and last token snapshot, with no cross-event addition. |
| Codex [local protocol](https://github.com/openai/codex/blob/main/codex-rs/protocol/src/protocol.rs) | A complete `event_msg` containing `token_count`, event time, optional `info.total_token_usage` and `rate_limits` | Best-effort metadata. The event time does not prove that a server refreshed every field. The on-disk format may change independently of public client APIs. |

### Compatibility and resource boundaries

- Claude status payloads accept recognizable fields with absent version or a version shaped like 1.x.y or 2.x.y. Unknown major versions are rejected. Codex supports the documented exec and v2 shapes, with an absent or 2.0 JSON-RPC marker. This is field-based compatibility, not certification of every release.
- Supply one capture per provider and scope. For mixed-age events, import separately. A timestamp applies to the entire import. No inference from the current clock, file name or file modification time is allowed. An unavailable import, unsupported schema, invalid number, missing observation time or future observation cannot establish fresh usage.
- Imports are bounded to 512 KiB per provider, 2,048 nonempty JSONL records and 32 rate buckets. Reject malformed or duplicate JSON keys. A failure produces a fixed issue code. Newly added unrelated fields are ignored. Costs absent from Codex usage remain unsupported. The report never infers a price from tokens.
- Only `--codex-local` selects the local reader. Use `CODEX_HOME` or the default user location. Check at most 512 entries under today's and yesterday's directories, by local date (as Codex names them) and by UTC date. Reject linked session subdirectories and candidate files. If the host supplies `CODEX_THREAD_ID`, require a unique matching filename and matching session metadata in the first line (up to 512 KiB). Reject conflicting event IDs. Without this hint, report the newest unique rollout only as unverified. Search the last 16 KiB first, expanding up to 512 KiB if necessary. Partial writes, unstable reads, oversized headers and absent events can return unknown. Long-running sessions outside the date range are unsupported. These local fields are version-sensitive.
- Raw input may contain private fields. Only fixed labels, numbers, timing and issue codes reach the report. No raw identifiers, file paths, account details, exception contents, prompts or model responses are logged. The command never writes capture files, edits client settings, launches jobs or sends hook responses.

## Provider boundaries

The following reference includes capabilities outside phase 2. No interventions are active. They describe local client surfaces. Desktop, IDE, remote and unattended flows require separate evidence.

### Claude Code

- For manual checks, use the plan section of [`/usage`](https://code.claude.com/docs/en/costs). The session dollar figure is an estimate. Credits can extend use beyond the included allowance.
- An opt-in [status line](https://code.claude.com/docs/en/statusline) can receive `rate_limits.five_hour` and `rate_limits.seven_day` with `used_percentage` and epoch-second `resets_at`. Availability depends on plan and response history. Keep any gateway spend limit separate. Treat `context_window` as current context and `cost.total_cost_usd` as estimated session cost. Redrawing the same payload cannot prove the quota was refreshed. Never send a probe prompt to populate missing data.
- [Local sessions](https://code.claude.com/docs/en/how-claude-code-works) can store plaintext JSONL under `~/.claude/projects/`. Only the bounded local reader above inspects a Claude transcript tail. A [blocked prompt](https://code.claude.com/docs/en/hooks) may remain in client history even if its display is suppressed.
- For an interactive operation the user can [interrupt with Ctrl+C](https://code.claude.com/docs/en/interactive-mode). Never simulate keystrokes. In print mode [`--max-budget-usd`](https://code.claude.com/docs/en/cli-reference) uses estimated spend and can overshoot. It does not cap subscription charges.

### Codex

- For manual checks use [`/status` or the usage dashboard](https://learn.chatgpt.com/docs/pricing). Limits and shared allowances depend on the plan. Extra credits and API billing are separate. Never hard-code a fixed message count.
- A connected [App Server client](https://learn.chatgpt.com/docs/app-server) can receive `account/rateLimits/updated` and `thread/tokenUsage/updated`. The documented `account/rateLimits/read` method fetches account data and is outside the offline baseline. Prefer `rateLimitsByLimitId` when present, with `rateLimits` as a fallback. Preserve primary and secondary windows, `usedPercent`, `windowDurationMins` and `resetsAt` separately. Do not assume a standalone hook sees these events or controls an existing desktop session.
- [Non-interactive JSONL](https://developers.openai.com/codex/noninteractive) can report `turn.completed.usage` for an existing run. [Model request hooks](https://learn.chatgpt.com/docs/hooks) are diagnostic. `PostModelRequest.token_usage` can be null and retries can yield multiple attempts. Never combine these overlapping sources into one total or launch a run to collect data.
- [Local history](https://developers.openai.com/codex/config-advanced) under `CODEX_HOME` can be disabled. Persisted thread rollouts can be archived, and ephemeral runs can omit them. Neither history nor raw rollout files are a stable billing interface. Do not inspect auth files.

## Policy and failure behavior

The manual CLI and the evaluator share `Thresholds` and `assess_budget`. The defaults warn at 80% and recommend stopping at 100%. A margin of 10% lowers the stop point to 90% of the original limit. The warning stays at 80% unless explicitly changed. Both comparisons include equality. Invalid configurations raise `ValueError`. No threshold changes the provider account.

### Implemented snapshot rules

- `evaluate(rules, observations, now=...)` returns a `Decision` with one `Finding` per rule in input order. Findings contain a signal, state and fixed reason code. The caller supplies UTC time and a positive maximum age for every rule.
- All supplied rules are required. An empty rule set yields unknown. Each observation must match the provider, local scope, source, metric, unit, window and bucket exactly. Unrequested signals do not influence matching. Malformed unscoped records make non-stop findings unknown.
- Keep the latest timestamp per matching signal within one evaluation. Identical copies at that time count once. Disagreement on value or reset at that time gives unknown. Invalid or future observation timestamps invalidate that signal. A missing or invalid latest value cannot fall back to an older value. Age equal to the maximum age or reaching a reset gives stale. The evaluator has no history across calls.
- Values accept at most 64 decimal digits and an absolute decimal exponent up to 1000. Booleans, floats, non-finite and negative usage are invalid. Quota percentages range from 0 to 100. Token counts are whole numbers. Estimated cost uses an explicit three-letter currency code. Context and actual charges cannot be used for offline budget decisions.
- The priority from highest to lowest is `stop`, `unknown`, `stale`, `warn`, `ok`. An independent fresh stop survives uncertainty in another window. The evaluator never reserves quota, sums concurrent spending or requests a stop.

### Phase 3 simulation behavior

| Evidence for required signals | Advisory result | Simulated UserPromptSubmit response |
| --- | --- | --- |
| All fresh and below warning | `ok` | No objection |
| Fresh warning, no stop or uncertainty | `warn` | No objection, show a local warning |
| Complete, fresh, matching test evidence and any stop | `stop` | Build an in-memory denial specimen only |
| Missing, invalid, conflicting or unscoped | `unknown` | No denial, report disabled or unverified |
| At or beyond the configured lifetime or reset | `stale` | No denial, request fresh evidence |

The advisory evaluator preserves independent stop recommendations. The simulator additionally requires every expected window to be validated before producing a refusal. Optional missing metrics do not veto unrelated rules. A reset invalidates a sample. It never proves zero usage or authorizes resumption. Require a positive freshness lifetime for each gated source. An implausible future timestamp, clock reversal or unverifiable observation time cannot qualify as fresh. An expired value can be displayed with its age only.

Example with synthetic data and a 100% ceiling. A five-hour window at 42% and a weekly window at 91% yield a weekly warning. If the weekly sample expires, the assessment becomes stale even if the five-hour sample still reads 42%. An estimated USD 3.20 remains an estimate in both cases. Actual charges remain unknown.

## Isolation of simulated and host paths

The synthetic controller supplies a separate expected provider, exact client version, session, working directory, required window set and Codex turn. Its quota capture must have simulation origin and the expected source, account scope and bucket. A reset is required. Identifiers are synthetic and remain in memory. There is no cross-process cache, transcript lookup, identifier log or mutable current-session slot. Repeated callbacks have no side effects. The simulator cannot establish real account ownership.

- The [Claude Code hook contract](https://code.claude.com/docs/en/hooks) allows a JSON block decision on `UserPromptSubmit`. Its simulated response uses a fixed reason and suppresses the original prompt in the block message. This does not control the client's own history. Claude may also submit scheduled or background messages through this event. Reject known automation markers. Absence of a marker does not prove manual origin.
- The [Codex hook contract](https://learn.chatgpt.com/docs/hooks) defines a turn identifier for this event. The adapter requires a matching turn in addition to the session. A subagent may share its parent's session ID. The simulated refusal contains only a block decision and a fixed reason. Codex hook trust, policy and user review remain outside this tool.
- A simulated refusal stays inside Python. A user report has no top-level hook decision. The actual observer is a separate module with no activation switch or quota reader. It consumes at most 512 KiB plus one overflow byte, returns 0 and emits no text for valid, malformed or unrelated callbacks. It never sends a `Stop` response. Host cancellation, a failed launch or timeouts may prevent any observation. No protection is claimed.
- The fixture command uses the current interpreter with `-I -B` and the installed module. Claude uses executable and argument fields. Codex receives a fixed command string with restricted executable path characters. The three-second timeout bounds host waiting when the host honors it. No prompt data enters a shell command.

### Setup and recovery boundary

Only the two hard-coded fixture names in the [rehearsal instructions](docs/REFERENCE.md) are eligible. Parse strict UTF-8 JSON, reject duplicate keys and unsafe fixture files, and preserve the original byte sequence by inserting one JSON fragment. Never replace a status line or register for `Stop`. Conflicting registrations and disabled or managed-only Claude settings prevent staging.

An exclusive lock coordinates cooperating writers. Save a checksummed inverse edit before replacing a fixture through a temporary sibling. Verify the input again before replacement. Rollback checks the staged hash, reconstruction, original hash and expected registration before restoring the bytes. No second copy of the original settings is kept in the undo record. This is a reversible edit, not disaster recovery. Filesystem metadata and concurrent writers outside this protocol are beyond the guarantee. An interrupted update can leave a lock or recovery record. Real settings migration requires separate design review and user approval.

## Safe intervention

Use independent response encoders for [Claude Code](https://code.claude.com/docs/en/hooks) and [Codex](https://learn.chatgpt.com/docs/hooks). Never wire the exit code of `ai-check` directly to a hook.

| Boundary | Permitted future behavior |
| --- | --- |
| `UserPromptSubmit` on either client | Return a documented JSON block decision with a short fixed reason for the submitted prompt. On pass, omit a decision. Never grant permissions or add model context. |
| `PreToolUse` | A supported denial targets one tool call. The model may continue or retry. Never treat a tool denial as cancellation. |
| Claude `PostToolBatch` | On supported versions a block can end the loop before another model request after tools finish. It cannot undo the batch. Defer until coverage and payload handling are tested. |
| Codex `PreModelRequest` | Observation only. It cannot enforce a per-request budget. |
| `Stop` or `Interrupt` | Observe only. A blocking Stop response can cause another model turn. Never return a continuation or retry instruction. |
| Active Codex turn | A future authorized controller may send [`turn/interrupt`](https://learn.chatgpt.com/docs/app-server) for its own exact thread and turn. Wait for matching `turn/completed` with status `interrupted`. An acknowledgement alone leaves the outcome pending. |

If hooks are disabled, untrusted, incompatible or time out, the host may proceed. A malformed Codex tool hook can fail open. Report unavailable protection when detectable. An offline policy cannot enforce anything when its process never runs. Never kill processes by name or PID. On uncertain cancellation, report an unconfirmed outcome and leave control with the user. No retries, automatic resumes, credit use, quota resets or billing changes by the guard.

## Phase 4 interruption contracts

A rehearsal owns a single synthetic turn. The rehearsal CLI has no client transport, interrupt endpoint, OS signal sender, keyboard emulator or automatic retry. The separate Phase 9.3 manager never accepts a rehearsal as authority. The provider profiles describe documented mechanisms and do not certify installed applications.

| Surface | Supported simulation | What establishes the outcome |
| --- | --- | --- |
| [Claude Agent SDK for Python](https://code.claude.com/docs/en/agent-sdk/python) | `ClaudeSDKClient.interrupt()` on an exclusively owned streaming client | The SDK call has no target parameter. Drain the correct stream to its matching session result. `aborted_streaming` or `aborted_tools` indicates an abort. Other causes can produce these reasons, so attribution to a particular request remains uncertain. |
| [Claude PostToolBatch](https://code.claude.com/docs/en/hooks) | A matching completed batch can return `continue=false` before the next model request | Record `boundary_only`. Already executed tools cannot be undone. No active cancellation is inferred. |
| [Codex App Server v2](https://learn.chatgpt.com/docs/app-server) | Model `turn/interrupt` with the exact thread and turn | Require the matching empty success response and a [turn completion](https://github.com/openai/codex/blob/main/codex-rs/app-server-protocol/schema/typescript/v2/TurnCompletedNotification.ts) for that same thread and turn with status `interrupted`. Either can arrive first. The isolated peer uses one request ID on a dedicated mock channel. |
| External CLI, VS Code or desktop session | No attach or forced stop | Never infer ownership from a binary, PID, path, window title or newest log. Claude's [interactive interrupt](https://code.claude.com/docs/en/interactive-mode) is a manual control. A [Codex Interrupt hook](https://learn.chatgpt.com/docs/hooks) observes an interruption. |

### Ownership and races

1. A `Target` carries a provider, surface, anonymous account label, session or thread, operation, PID and a unique in-memory instance. A replacement process gets a different instance even if the OS recycles the PID. A mock controller supplies its active target and the target associated with the measurement separately. Both must match the owner, and exclusive control must be explicit.
2. Only simulated captures from the expected provider, source, scope and bucket qualify. The complete required window set must be present with valid times and resets, age below five minutes and at least one stop condition. Imported data and the local rollout reader never qualify. This comparison checks fixture consistency. It cannot authenticate a real account or bind a client by itself.
3. Reserve the one attempt under a lock. Validate, optionally checkpoint outside the lock, then read ownership and quota again. A change of turn, account, process generation, quota, expiry or a completion during preparation can invalidate the attempt. A terminal event wins over a pending reservation. No automatic retries are possible within that controller.
4. Return at most one inert request. Accept evidence only from the owner. Completion, failure, disconnection and uncertain results do not authorize another attempt. The monotonic three-second rehearsal deadline is checked at state transitions and inspection. There is no polling loop. Late responses never reopen a terminal outcome.

The deadline cannot preempt a blocked local filesystem call or a misbehaving test callback. The controller does not coordinate separate processes or separate instances. A future live integration would require a trusted process handle, authoritative account and quota provenance, exclusive stream ownership, bounded I/O and an atomic provider-side target check where supported. Real clients lacking that evidence must remain untouched.

### Local checkpoint before a simulated request

The optional checkpoint callback runs after the first ownership check and before a second one. The isolated integration test uses `core.snapshot` with a disposable saved file and a separate backup directory. Snapshotting uses a unique folder, a temporary copy and SHA-256 verification of the source and copy. The callback returns success only after the saved work is verified. A failed requested checkpoint suppresses the request. A good copy survives a subsequent binding failure. No model call, workspace-wide scan, account data, transcript, authentication material or automatic resume is needed. The CLI does not select or copy real files during an interruption preview.

An interruption does not refund previous usage. Work already in progress can continue consuming tokens, credits or tool resources until the provider stops it. A model turn ending does not prove that every child task stopped or that external side effects were rolled back. Recovery and any restart remain separate user decisions.

## Privacy and local state

- Default to memory only. Parse bounded input from a trusted local channel. Drop prompts, paths, commands, model output, tool results, arbitrary errors, credentials and raw identifiers before logging or persistence. Use fixed reason codes. Never echo raw payloads on failure.
- If a later gate needs cross-process state, use a private per-user directory outside projects and a small SQLite database with transactional updates, schema versioning and expiry. Store only necessary numeric observations, timestamps, fixed labels and opaque local scope keys. Invalidate on scope change. If secure access or identity separation cannot be established, disable caching and report unknown.
- Treat repository configuration as untrusted. Use fixed executable paths, bounded execution time and no shell interpolation of event fields. Preserve existing status lines and hooks. Provide a reviewable integration example and a removal procedure before any opt-in installation.
- Keep the offline path independent of network access, paid SDKs, telemetry, account credentials and background polling. Test all decisions with disposable data first.
