import { atom, read, update } from 'claude-code'

import { readKeepAwake } from '../lib/awake'
import { readSettings } from '../lib/theme'
import { FOLDS_KEY } from './actions'
import { KEEP_AWAKE_KEY, releaseAwake, showAwake } from './awake'
import { DEFAULTS, DEFAULT_FOLDS, PANE } from './defaults'
import { REALM_KEY, STORE_KEY, TABS, isPaneUp, openPane, saveSettings, switchTab } from './pane'
import { enqueue } from './queue'
import { session } from './session'
import { FORK_FILTER_KEY } from './tab-view'
import { startTimers, stopTimers } from './timers'

import type { EngineInterface as Dollar, EventResult } from 'claude-code'
import type { ArgOf, NextOf } from './events'

const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const folds = atom({ plugin: 'vistack', key: 'folds' } as const, DEFAULTS.folds)
const forkFilter = atom({ plugin: 'vistack', key: 'forkFilter' } as const, DEFAULTS.forkFilter)
const isBandOpen = atom({ plugin: 'vistack', key: 'isBandOpen' } as const, DEFAULTS.isBandOpen)
const keepAwake = atom({ plugin: 'vistack', key: 'keepAwake' } as const, DEFAULTS.keepAwake)

export async function onSessionStart($: Dollar, e: ArgOf<'session.start'>, next: NextOf<'session.start'>): Promise<EventResult<'session.start'>> {
  const started = await next(e)

  session.cwd = e.cwd
  session.isInteractive = e.isInteractive
  session.home = await $.env.get('HOME')
  startTimers($)
  await $.command.register({
    description: `Open or close the viStack deck: ${TABS.map(one => one.label).join(', ')}. /deck <tab> jumps to a tab.`,
    name: 'deck',
  })

  const stored = await $.store.get(STORE_KEY).catch(() => undefined)
  const prefs = readSettings({
    ...(typeof stored === 'object' && stored !== null ? stored : {}),
    realm: await $.store.get(REALM_KEY).catch(() => undefined),
  })

  session.deckRealm = prefs.realm
  await update($, deckSettings, () => prefs)
  const keep = readKeepAwake(await $.store.get(KEEP_AWAKE_KEY).catch(() => undefined))

  await update($, keepAwake, () => keep)

  const storedFolds = await $.store.get(FOLDS_KEY).catch(() => undefined)
  const savedFolds = Object.entries(typeof storedFolds === 'object' && storedFolds !== null ? storedFolds : {})

  await update($, folds, () => ({ ...DEFAULT_FOLDS, ...Object.fromEntries(savedFolds.filter(([, value]) => typeof value === 'boolean')) }))
  const storedFilter = await $.store.get(FORK_FILTER_KEY).catch(() => undefined)

  await update($, forkFilter, () => (typeof storedFilter === 'string' ? storedFilter : ''))
  enqueue({ kind: 'script' })
  enqueue({ kind: 'fork-status' })
  enqueue({ kind: 'about' })
  enqueue({ kind: 'model' })
  enqueue({ kind: 'workflow' })
  enqueue({ kind: 'prs' })
  enqueue({ isForced: true, kind: 'usage' })
  // After the workflow job, which reads the origin the watch's realm gate needs. Queued only: a
  // command cannot run inside a hook the session waits on.
  enqueue({ kind: 'review-watch' })
  if (session.config.isAutoOpen && e.isInteractive) {
    if (prefs.placement === 'right') {
      void openPane($)
    } else if (prefs.placement === 'bottom') {
      await update($, isBandOpen, () => true)
    }
  }

  return started
}

export async function onSessionEnd($: Dollar, e: ArgOf<'session.end'>, next: NextOf<'session.end'>): Promise<EventResult<'session.end'>> {
  stopTimers()
  await releaseAwake()
  await showAwake($)

  return next(e)
}

// A /loop the person typed. The deck's own $.command.run skips this hook; startLoop records those.
export async function onLoopTyped($: Dollar, e: ArgOf<'command.run'>, next: NextOf<'command.run'>): Promise<EventResult<'command.run'>> {
  const args = e.args.trim()

  if (args !== '') {
    session.pendingLoop = { args, at: await $.clock.now() }
  }

  return next(e)
}

// The decisions-on and -off commands change the switch file the status reads.
export async function onCommandRun($: Dollar, e: ArgOf<'command.run'>, next: NextOf<'command.run'>): Promise<EventResult<'command.run'>> {
  const ran = await next(e)

  if (/decisions-(?:on|off)$/.test(e.command)) {
    enqueue({ kind: 'fork-status' })
  }

  return ran
}

export async function onDeckCommand($: Dollar, e: ArgOf<'command.run'>): Promise<EventResult<'command.run'>> {
  const wanted = e.args.trim().toLowerCase()
  const match = TABS.find(one => one.id === wanted || one.label.toLowerCase() === wanted || one.hotkey === wanted)
  const prefs = await read($, deckSettings)
  const onTab = match === undefined ? '' : ` on ${match.label}`

  if (match !== undefined) {
    await switchTab($, match.id)
  }
  enqueue({ isForced: true, kind: 'usage' })
  enqueue({ kind: 'workflow' })
  if (prefs.placement === 'bottom') {
    const isOpen = match !== undefined || !(await read($, isBandOpen))

    await update($, isBandOpen, () => isOpen)

    return { text: isOpen ? `viStack deck open above the prompt${onTab}. ctrl+x tab focuses it.` : 'viStack deck closed.' }
  }
  if (prefs.placement === 'hidden') {
    await saveSettings($, { placement: 'right' })

    return { text: `viStack deck placed on the right again${onTab}. Keys 1-9 switch tabs.` }
  }
  if (match === undefined && (await isPaneUp($))) {
    await $.ui.close({ id: PANE })

    return { text: 'viStack deck closed.' }
  }

  const opened = await openPane($)

  if (!opened.isPlaced) {
    return { text: `viStack deck waits for room: ${opened.reason}` }
  }

  return { text: `viStack deck open${onTab}. Keys 1-9 switch tabs.` }
}
