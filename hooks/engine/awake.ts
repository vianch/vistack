import { atom, read, update } from 'claude-code'

import { AWAKE_LINGER_MS, awakePlan, shouldHoldAwake } from '../lib/awake'
import { isSessionWorking } from '../lib/monitors'
import { DEFAULTS } from './defaults'
import { session } from './session'

import type { EngineInterface as Dollar, HookStream, ProcessSpawnChunk, ProcessSpawnResult } from 'claude-code'
import type { DeckAwake, KeepAwake } from '../../types'

const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const awake = atom({ plugin: 'vistack', key: 'awake' } as const, DEFAULTS.awake)
const keepAwake = atom({ plugin: 'vistack', key: 'keepAwake' } as const, DEFAULTS.keepAwake)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)

type AwakeHold = { how: string; stream: HookStream<ProcessSpawnChunk, ProcessSpawnResult> }

export const KEEP_AWAKE_KEY = 'deckKeepAwake'

// The sleep-lock child; returning its stream kills it.
let awakeHold: AwakeHold | null = null
// Why the lock cannot be held; no child starts again until the setting changes.
let awakeFailure: string | null = null
let awakePlatform: string | null = null
let isSyncingAwake = false
let lastWorkAt = Number.NEGATIVE_INFINITY

const awakeNow = (): DeckAwake => {
  if (awakeHold !== null) {
    return { how: awakeHold.how, isHeld: true }
  }

  return awakeFailure === null ? { isHeld: false } : { isHeld: false, reason: awakeFailure }
}

export async function showAwake($: Dollar): Promise<void> {
  const now = awakeNow()
  const shown = await read($, awake)

  if (shown.isHeld !== now.isHeld || shown.how !== now.how || shown.reason !== now.reason) {
    await update($, awake, () => now)
  }
}

export const releaseAwake = async (): Promise<void> => {
  const held = awakeHold

  awakeHold = null
  await held?.stream.return({ code: null, signal: null }).catch(() => undefined)
}

export const resetAwake = (): void => {
  void releaseAwake()
  awakeFailure = null
  awakePlatform = null
  isSyncingAwake = false
  lastWorkAt = Number.NEGATIVE_INFINITY
}

// A child that ends while still held (it exited, or never started) leaves its reason.
async function holdAwake($: Dollar, hold: AwakeHold): Promise<void> {
  let end: ProcessSpawnResult | undefined
  let failure: string | null = null

  try {
    let piece = await hold.stream.next()

    while (piece.done !== true) {
      piece = await hold.stream.next()
    }
    end = piece.value
  } catch (error) {
    failure = `${hold.how} did not start: ${String(error)}`
  }
  if (awakeHold !== hold) {
    return
  }
  awakeHold = null
  awakeFailure = failure ?? `${hold.how} ended (${end?.signal ?? `exit ${end?.code}`})`
  await showAwake($)
}

async function readPlatform($: Dollar): Promise<string> {
  const ran = await $.process.run(['uname', '-s'], { timeoutMs: 5000 }).catch(() => null)

  return ran?.exitCode === 0 ? ran.stdout : ''
}

async function startAwake($: Dollar): Promise<void> {
  awakePlatform ??= await readPlatform($)

  const plan = awakePlan(awakePlatform)

  if (plan.argv === null) {
    awakeFailure = plan.reason

    return
  }

  const hold = { how: plan.how, stream: $.process.spawn({ argv: plan.argv }) }

  awakeHold = hold
  void holdAwake($, hold)
}

export async function syncAwake($: Dollar, at: number): Promise<void> {
  if (isSyncingAwake) {
    return
  }
  isSyncingAwake = true
  try {
    const isWorking = isSessionWorking({
      agents: await read($, agents),
      isTurnRunning: session.currentTurnId !== undefined,
      monitors: await read($, monitors),
      now: at,
    })

    if (isWorking) {
      lastWorkAt = at
    }
    if (!shouldHoldAwake(await read($, keepAwake), at - lastWorkAt <= AWAKE_LINGER_MS)) {
      await releaseAwake()
    } else if (awakeHold === null && awakeFailure === null) {
      await startAwake($)
    }
    await showAwake($)
  } finally {
    isSyncingAwake = false
  }
}

export async function saveKeepAwake($: Dollar, mode: KeepAwake): Promise<void> {
  await update($, keepAwake, () => mode)
  awakeFailure = null
  await $.store.set(KEEP_AWAKE_KEY, mode).catch((error: unknown) => $.ui.log(`vistack-deck keep-awake: ${String(error)}`, { to: 'debug' }))
  await syncAwake($, await $.clock.now())
}
