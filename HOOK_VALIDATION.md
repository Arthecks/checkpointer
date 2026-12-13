# Isolated hook validation

This procedure separates a working callback from a verified client integration. Only the offline stage was performed in Phase 6.1. Nothing here authorizes a client configuration change, model call, refusal, interruption or restart.

## 1. Offline callback and rollback

Use a temporary directory, synthetic input, no real credentials and the local package on the Python path. Run these from the source tree.

```sh
python -B -m unittest discover -s tests -p "test_hook*.py" -v
python -B -m unittest discover -s tests -p "test_prompt_hooks.py" -v
python -B -m unittest discover -s tests -p "test_interrupt*.py" -v
```

Run the observer tests for Claude Code 2.1.330, Claude Code 2.1.345 and Codex 0.177.1. The subprocess case uses disposable home and configuration paths. Inspect only return codes, stream lengths and file counts. Never capture real callback input.

| Check | Pass condition |
| --- | --- |
| Neutral callback with synthetic UserPromptSubmit and Stop | Exit 0, zero bytes on both streams, no new files |
| Unexpected versions, stale readings and crossed sessions | No provider decision emitted |
| Duplicate, late or reordered interruption events | No second request or automatic restart |
| Synthetic stage and rollback | Original fixture bytes restored. Refuse rollback after unrelated edits |
| Ceiling simulation | A positive preview is allowed only with enforcement disabled and nothing sent |

A CLI report is never a callback. Never register ai-status, hook-check, interrupt-check or a fixture as a live hook.

## 2. Future provider-hosted observation

**Requires separate permission for the specific client and disposable environment.** No user profile, running session, real repository, paid request or existing hook chain may participate.

1. Recheck the exact installed binary and the current [Claude hook reference](https://code.claude.com/docs/en/hooks) or [Codex hook reference](https://developers.openai.com/codex/hooks/). Verify the event, argument syntax, exit codes, timeout and whether the selected Desktop or editor surface actually runs that hook.
2. Require a documented, offline, host-generated test event. A prompt submission can trigger inference even with an empty observer response. If the host cannot guarantee a zero-use test, mark host verification unavailable and stop. Do not submit a prompt to discover the behavior.
3. Use a disposable OS profile and empty workspace without credentials, network access, inherited settings or extensions. Confirm profile isolation first. Use synthetic event data only. Record baseline fixture hashes and observer invocation count.
4. With approval, use only the neutral observer in that profile. Compare the same offline host event with and without the observer. An independent test harness may count launches and output bytes in memory. Do not retain prompts, paths, identities or command arguments. Require one invocation per event, no decisions, no added context, no retries and identical host behavior.
5. If an account prompt, network dependency, unexpected callback or model action appears, stop the trial before proceeding. Never kill a live user process. Restore disposable settings and verify hashes. Record version, surface, pass/fail and a fixed reason only.

A successful observation does not authorize blocking. Active interruption requires independent controller, account, session, turn and quota evidence, an additional explicit decision and a supported zero-cost target. Keep using the mock transport until then.
