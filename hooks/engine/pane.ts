import { atom, read, update } from 'claude-code'

import { DEFAULT_SETTINGS, readSettings } from '../lib/theme'
import { DEFAULTS, PANE } from './defaults'
import { enqueue, enqueueGit } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { IconName } from '../lib/theme'
import type { DeckPlacement, DeckSettings, DeckTab } from '../../types'

const confirm = atom({ plugin: 'vistack', key: 'confirm' } as const, DEFAULTS.confirm)
const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const isBandOpen = atom({ plugin: 'vistack', key: 'isBandOpen' } as const, DEFAULTS.isBandOpen)
const tab = atom({ plugin: 'vistack', key: 'tab' } as const, DEFAULTS.tab)

const PANE_COLUMNS = 64
export const STORE_KEY = 'deckSettings'
// Kept apart from the look settings so Reset leaves them alone.
export const REALM_KEY = 'deckRealm'

export const TABS: readonly { id: DeckTab; label: string; hotkey: string; icon: IconName }[] = [
  { hotkey: '1', icon: 'tab-board', id: 'board', label: 'Board' },
  { hotkey: '2', icon: 'tab-agents', id: 'agents', label: 'Agents' },
  { hotkey: '3', icon: 'tab-cost', id: 'cost', label: 'Cost' },
  { hotkey: '4', icon: 'tab-session', id: 'session', label: 'Session' },
  { hotkey: '5', icon: 'tab-changes', id: 'changes', label: 'Changes' },
  { hotkey: '6', icon: 'tab-timeline', id: 'timeline', label: 'Timeline' },
  { hotkey: '7', icon: 'tab-workflow', id: 'workflow', label: 'Flow' },
  { hotkey: '8', icon: 'tab-decisions', id: 'decisions', label: 'Decisions' },
  { hotkey: '9', icon: 'tab-settings', id: 'settings', label: 'Settings' },
]

export function openPane($: Dollar) {
  return $.ui.open({ columns: PANE_COLUMNS, id: PANE, title: 'viStack' })
}

export async function isPaneUp($: Dollar): Promise<boolean> {
  return (await $.ui.panes()).some(pane => pane.id === PANE)
}

export async function isDeckVisible($: Dollar, placement: DeckPlacement): Promise<boolean> {
  if (placement === 'bottom') {
    return read($, isBandOpen)
  }

  return placement === 'right' && isPaneUp($)
}

async function place($: Dollar, placement: DeckPlacement): Promise<void> {
  await update($, isBandOpen, () => placement === 'bottom')
  if (placement === 'right') {
    await openPane($)

    return
  }
  if (await isPaneUp($)) {
    await $.ui.close({ id: PANE })
  }
}

export async function saveSettings($: Dollar, patch: Partial<DeckSettings>): Promise<void> {
  const before = await read($, deckSettings)
  const next = readSettings({ ...before, ...patch })
  const { realm, ...look } = next
  const logError = (error: unknown) => $.ui.log(`vistack-deck settings: ${String(error)}`, { to: 'debug' })

  await update($, deckSettings, () => next)
  await $.store.set(STORE_KEY, look).catch(logError)
  if (realm !== before.realm) {
    session.deckRealm = realm
    await $.store.set(REALM_KEY, realm).catch(logError)
    enqueue({ kind: 'prs' })
    enqueue({ kind: 'workflow' })
  }
  if (next.placement !== before.placement) {
    await place($, next.placement).catch((error: unknown) => $.ui.log(`vistack-deck placement: ${String(error)}`, { to: 'debug' }))
  }
}

export async function resetSettings($: Dollar): Promise<void> {
  await saveSettings($, { ...DEFAULT_SETTINGS, realm: (await read($, deckSettings)).realm })
}

export async function switchTab($: Dollar, next: DeckTab): Promise<void> {
  await update($, confirm, () => '')
  await update($, tab, () => next)
  if (next === 'changes') {
    enqueueGit()
  }
}
