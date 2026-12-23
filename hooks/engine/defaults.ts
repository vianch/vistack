import { DEFAULT_KEEP_AWAKE } from '../lib/awake'
import { DEFAULT_SETTINGS } from '../lib/theme'

import type {
  DeckActivity,
  DeckAdvisor,
  DeckAgent,
  DeckAwake,
  DeckComm,
  DeckEdit,
  DeckForkLayer,
  DeckGit,
  DeckHistoryTally,
  DeckLazygit,
  DeckMonitor,
  DeckPick,
  DeckPrs,
  DeckReviewWatch,
  DeckSettings,
  DeckSkill,
  DeckStep,
  DeckTab,
  DeckTodo,
  DeckTool,
  DeckTurn,
  DeckUsage,
  DeckWorkflow,
  KeepAwake,
} from '../../types'

export const PLUGIN = 'vistack'
export const PANE = 'vistack-deck'
export const DEFAULT_FOLDS: Readonly<Record<string, boolean>> = { 'loop-form': true, 'monitors-ended': true }

// What each atom reads as before its first write. A file declares again the atoms it uses, as
// `claude plugin validate .` requires, and takes the default from here.
export const DEFAULTS = {
  activity: {} as Record<string, DeckActivity>,
  advisor: { consults: [], isAdvising: false } as DeckAdvisor,
  agents: [] as DeckAgent[],
  asking: '',
  awake: { isHeld: false } as DeckAwake,
  comms: [] as DeckComm[],
  confirm: '',
  deckSettings: DEFAULT_SETTINGS as DeckSettings,
  edits: [] as DeckEdit[],
  folds: DEFAULT_FOLDS as Record<string, boolean>,
  forkFilter: '',
  forkLayer: null as DeckForkLayer | null,
  frame: 0,
  git: null as DeckGit | null,
  historyPicks: [] as DeckPick[],
  historyTally: null as DeckHistoryTally | null,
  isBandOpen: false,
  keepAwake: DEFAULT_KEEP_AWAKE as KeepAwake,
  lazygit: { isOpen: false } as DeckLazygit,
  loopInterval: '',
  loopPrompt: '',
  model: '',
  monitors: [] as DeckMonitor[],
  openId: '',
  picks: [] as DeckPick[],
  prs: { checkedAt: 0, items: [], state: 'off' } as DeckPrs,
  reviewWatch: null as DeckReviewWatch | null,
  selected: '',
  skills: [] as DeckSkill[],
  steps: [] as DeckStep[],
  tab: 'board' as DeckTab,
  todos: [] as DeckTodo[],
  tools: [] as DeckTool[],
  turns: [] as DeckTurn[],
  usage: null as DeckUsage | null,
  workflow: null as DeckWorkflow | null,
}
