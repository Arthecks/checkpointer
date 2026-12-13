import type { Register } from 'claude-code'

// Checkpointer usage bridge.
// After Claude Code measures a turn, copy the account's five_hour and seven_day
// windows, exactly as the engine reported them, to the local file Checkpointer
// reads. Nothing else is read or kept: no prompt, message, session id, path or
// credential. No model call, no network, no change to the conversation.
// Installed and removed only by Checkpointer after the user confirms.

const KINDS = ['five_hour', 'seven_day']

type Window = { used_percentage: number; resets_at: number | null }
type Limit = { kind: string; percentUsed: number; resetsAt?: string }

let target: string | null | undefined

async function feed($: any): Promise<string | null> {
  if (target !== undefined) return target
  target = null
  try {
    const config = JSON.parse(await $.fs.read(`${$.plugin.root}/target.json`))
    const path = config?.feed
    if (typeof path === 'string' && /^([A-Za-z]:[\\/]|\/)/.test(path) && /claude-usage\.json$/.test(path)) {
      target = path
    }
  } catch {
    target = null
  }
  return target
}

function windowsOf(limits: readonly Limit[]): Record<string, Window> {
  const windows: Record<string, Window> = {}
  for (const limit of limits) {
    if (!KINDS.includes(limit.kind)) continue
    const used = limit.percentUsed
    if (typeof used !== 'number' || !Number.isFinite(used) || used < 0 || used > 1000) continue
    const reset = limit.resetsAt ? Math.floor(Date.parse(limit.resetsAt) / 1000) : NaN
    windows[limit.kind] = { used_percentage: used, resets_at: Number.isFinite(reset) ? reset : null }
  }
  return windows
}

async function publish($: any, limits: readonly Limit[]): Promise<void> {
  const windows = windowsOf(limits)
  if (!Object.keys(windows).length) return
  const path = await feed($)
  if (!path) return
  const observed = Math.floor((await $.clock.now()) / 1000)
  const body = JSON.stringify({ schema: 1, source: 'claude-code-mod', observed_at: observed, windows })
  await $.fs.write(`${path}.tmp`, body)
  await $.fs.rename(`${path}.tmp`, path)
}

export const register: Register = on => {
  on('session.measure', async ($, e, next) => {
    const result = await next(e)
    try {
      await publish($, e.rateLimits ?? [])
    } catch {
      // Never disturb the session; Checkpointer treats a missing or old file as no data.
    }
    return result
  })
}
