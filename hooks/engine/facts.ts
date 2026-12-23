import { atom, update } from 'claude-code'

import { field } from '../lib/read'
import { DEFAULTS } from './defaults'
import { readText } from './host'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'

const model = atom({ plugin: 'vistack', key: 'model' } as const, DEFAULTS.model)
const usage = atom({ plugin: 'vistack', key: 'usage' } as const, DEFAULTS.usage)

let lastUsageAt = 0

export async function refreshUsage($: Dollar, isForced: boolean): Promise<void> {
  const at = await $.clock.now()

  if (!isForced && at - lastUsageAt < 2000) {
    return
  }
  lastUsageAt = at

  const figures = await $.session.usage()

  await update($, usage, () => ({
    at,
    limits: figures.rateLimits.map(limit => ({
      kind: limit.kind,
      percent: limit.percentUsed,
      ...(limit.resetsAt === undefined ? {} : { resetsAt: limit.resetsAt }),
    })),
    startedAt: figures.startedAt,
    window: figures.context.window,
    ...(figures.context.percent === undefined ? {} : { contextPercent: figures.context.percent }),
    ...(figures.context.tokens === undefined ? {} : { contextTokens: figures.context.tokens }),
    ...(figures.cost === undefined ? {} : { usd: figures.cost.usd }),
  }))
}

// The session id and the viStack version the Settings tab shows.
export async function loadAbout($: Dollar): Promise<void> {
  session.sessionId = await $.session.id().catch(() => '')

  const manifest = await readText($, `${$.plugin.root}/.claude-plugin/plugin.json`)

  try {
    const version = field(JSON.parse(manifest ?? '{}'), 'version')

    session.deckVersion = typeof version === 'string' ? version : ''
  } catch {
    session.deckVersion = ''
  }
}

export async function loadModel($: Dollar): Promise<void> {
  const name = await $.session.model().catch(() => '')

  await update($, model, () => name)
}
