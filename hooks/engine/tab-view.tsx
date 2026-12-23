import { atom, read, update } from 'claude-code'

import { needsReply } from '../lib/board'
import { mergePicks } from '../lib/history'
import { isOpen } from '../lib/monitor-row'
import { isWatchLoop } from '../lib/review-watch'
import { agentsTab } from '../tabs/agents'
import { boardTab } from '../tabs/board'
import { changesTab } from '../tabs/changes'
import { costTab } from '../tabs/cost'
import { decisionsTab } from '../tabs/decisions'
import { sessionTab } from '../tabs/session'
import { settingsTab } from '../tabs/settings'
import { timelineTab } from '../tabs/timeline'
import { workflowTab } from '../tabs/workflow'
import { actOn, actOnMonitor, askParty, createLoop, saveLoopDraft, selectParty, toggleFold } from './actions'
import { saveKeepAwake } from './awake'
import { DEFAULTS } from './defaults'
import { resetSettings, saveSettings } from './pane'
import { enqueue, enqueueGit, refreshMonitors } from './queue'
import { pressWatchOff } from './review-watch'
import { isGitAllowed, realmNow, session } from './session'

import type { EngineInterface as Dollar, RenderElement } from 'claude-code'
import type { Kit } from '../tabs/parts'
import type { DeckTab } from '../../types'

const activity = atom({ plugin: 'vistack', key: 'activity' } as const, DEFAULTS.activity)
const advisor = atom({ plugin: 'vistack', key: 'advisor' } as const, DEFAULTS.advisor)
const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const asking = atom({ plugin: 'vistack', key: 'asking' } as const, DEFAULTS.asking)
const awake = atom({ plugin: 'vistack', key: 'awake' } as const, DEFAULTS.awake)
const comms = atom({ plugin: 'vistack', key: 'comms' } as const, DEFAULTS.comms)
const confirm = atom({ plugin: 'vistack', key: 'confirm' } as const, DEFAULTS.confirm)
const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const edits = atom({ plugin: 'vistack', key: 'edits' } as const, DEFAULTS.edits)
const folds = atom({ plugin: 'vistack', key: 'folds' } as const, DEFAULTS.folds)
const forkFilter = atom({ plugin: 'vistack', key: 'forkFilter' } as const, DEFAULTS.forkFilter)
const forkLayer = atom({ plugin: 'vistack', key: 'forkLayer' } as const, DEFAULTS.forkLayer)
const git = atom({ plugin: 'vistack', key: 'git' } as const, DEFAULTS.git)
const historyPicks = atom({ plugin: 'vistack', key: 'historyPicks' } as const, DEFAULTS.historyPicks)
const historyTally = atom({ plugin: 'vistack', key: 'historyTally' } as const, DEFAULTS.historyTally)
const keepAwake = atom({ plugin: 'vistack', key: 'keepAwake' } as const, DEFAULTS.keepAwake)
const lazygit = atom({ plugin: 'vistack', key: 'lazygit' } as const, DEFAULTS.lazygit)
const loopInterval = atom({ plugin: 'vistack', key: 'loopInterval' } as const, DEFAULTS.loopInterval)
const loopPrompt = atom({ plugin: 'vistack', key: 'loopPrompt' } as const, DEFAULTS.loopPrompt)
const model = atom({ plugin: 'vistack', key: 'model' } as const, DEFAULTS.model)
const monitors = atom({ plugin: 'vistack', key: 'monitors' } as const, DEFAULTS.monitors)
const openId = atom({ plugin: 'vistack', key: 'openId' } as const, DEFAULTS.openId)
const picks = atom({ plugin: 'vistack', key: 'picks' } as const, DEFAULTS.picks)
const prs = atom({ plugin: 'vistack', key: 'prs' } as const, DEFAULTS.prs)
const reviewWatch = atom({ plugin: 'vistack', key: 'reviewWatch' } as const, DEFAULTS.reviewWatch)
const selected = atom({ plugin: 'vistack', key: 'selected' } as const, DEFAULTS.selected)
const skills = atom({ plugin: 'vistack', key: 'skills' } as const, DEFAULTS.skills)
const steps = atom({ plugin: 'vistack', key: 'steps' } as const, DEFAULTS.steps)
const todos = atom({ plugin: 'vistack', key: 'todos' } as const, DEFAULTS.todos)
const tools = atom({ plugin: 'vistack', key: 'tools' } as const, DEFAULTS.tools)
const turns = atom({ plugin: 'vistack', key: 'turns' } as const, DEFAULTS.turns)
const usage = atom({ plugin: 'vistack', key: 'usage' } as const, DEFAULTS.usage)
const workflow = atom({ plugin: 'vistack', key: 'workflow' } as const, DEFAULTS.workflow)

export const FORK_FILTER_KEY = 'deckForkFilter'

export async function renderTab($: Dollar, kit: Kit, active: DeckTab, columns: number, at: number): Promise<RenderElement> {
  switch (active) {
    case 'board': {
      const toolList = await read($, tools)
      const turnList = await read($, turns)
      const agentList = await read($, agents)
      const monitorList = await read($, monitors)

      return boardTab(
        kit,
        {
          activity: await read($, activity),
          advisor: await read($, advisor),
          agents: agentList,
          folds: await read($, folds),
          monitors: {
            awake: await read($, awake),
            confirm: await read($, confirm),
            keepAwake: await read($, keepAwake),
            loop: { interval: await read($, loopInterval), prompt: await read($, loopPrompt) },
            monitors: monitorList,
            now: at,
            selected: await read($, selected),
          },
          now: at,
          openId: await read($, openId),
          picks: await read($, picks),
          prs: await read($, prs),
          replies: needsReply(toolList, turnList, agentList),
          reviewWatch: await read($, reviewWatch),
          steps: await read($, steps),
          todos: await read($, todos),
          tools: toolList,
          turns: turnList,
          usage: await read($, usage),
          watchLoop: monitorList.filter(monitor => isOpen(monitor) && isWatchLoop(monitor)).sort((left, right) => right.startedAt - left.startedAt)[0],
          workflow: await read($, workflow),
        },
        {
          monitors: {
            act: (action, id) => void actOnMonitor($, action, id),
            createLoop: args => void createLoop($, args),
            refresh: () => refreshMonitors(),
            relaunch: id => void actOnMonitor($, 'relaunch', id),
            select: key => void selectParty($, key),
            setKeepAwake: mode => void saveKeepAwake($, mode),
            setLoop: draft => void saveLoopDraft($, draft),
          },
          fold: id => void toggleFold($, id),
          refreshPrs: () => enqueue({ kind: 'prs' }),
          toggle: id => void update($, openId, current => (current === id ? '' : id)),
          turnWatchOff: () => void pressWatchOff($),
        },
        columns,
      )
    }
    case 'agents':
      return agentsTab(
        kit,
        {
          activity: await read($, activity),
          advisor: await read($, advisor),
          agents: await read($, agents),
          asking: await read($, asking),
          comms: await read($, comms),
          confirm: await read($, confirm),
          model: await read($, model),
          now: at,
          picks: await read($, picks),
          selected: await read($, selected),
          skills: await read($, skills),
          steps: await read($, steps),
          tools: await read($, tools),
          turns: await read($, turns),
          usage: await read($, usage),
        },
        {
          act: (action, party) => void actOn($, action, party),
          ask: (party, text) => void askParty($, party, text),
          select: party => void selectParty($, party),
        },
        columns,
      )
    case 'cost':
      return costTab(
        kit,
        {
          agents: await read($, agents),
          now: at,
          picks: await read($, picks),
          steps: await read($, steps),
          tools: await read($, tools),
          turns: await read($, turns),
          usage: await read($, usage),
        },
        columns,
      )
    case 'session':
      return sessionTab(
        kit,
        {
          agents: await read($, agents),
          now: at,
          steps: await read($, steps),
          tools: await read($, tools),
          usage: await read($, usage),
        },
        columns,
      )
    case 'changes':
      return changesTab(
        kit,
        { edits: await read($, edits), git: await read($, git), home: session.home, isGitAllowed: isGitAllowed(), lazygit: await read($, lazygit), now: at },
        {
          preview: (path, area) => enqueue({ area, kind: 'git-preview', path }),
          refreshGit: () => enqueueGit(),
          toggleLazygit: () => enqueue({ kind: 'lazygit-toggle' }),
        },
        columns,
      )
    case 'timeline':
      return timelineTab(
        kit,
        { now: at, steps: await read($, steps), tools: await read($, tools), turns: await read($, turns) },
        columns,
      )
    case 'workflow':
      return workflowTab(
        kit,
        { now: at, workflow: await read($, workflow) },
        { refresh: () => enqueue({ kind: 'workflow' }) },
        columns,
      )
    case 'decisions':
      return decisionsTab(
        kit,
        {
          agents: await read($, agents),
          filter: await read($, forkFilter),
          forkLayer: await read($, forkLayer),
          jevMode: session.config.jevMode,
          now: at,
          openId: await read($, openId),
          picks: mergePicks(await read($, picks), await read($, historyPicks)),
          tally: await read($, historyTally),
        },
        {
          refresh: () => enqueue({ kind: 'fork-status' }),
          setFilter: filter => void update($, forkFilter, () => filter).then(() => $.store.set(FORK_FILTER_KEY, filter)).catch(() => undefined),
          toggle: id => void update($, openId, current => (current === id ? '' : id)),
        },
        columns,
      )
    case 'settings': {
      const flow = await read($, workflow)
      const realm = realmNow()

      return settingsTab(
        kit,
        {
          about: {
            branch: flow?.branch ?? '',
            project: flow?.repoRoot ?? session.cwd,
            realm: realm.realm,
            realmSource: realm.source,
            remote: flow?.remote ?? '',
            sessionId: session.sessionId,
            version: session.deckVersion,
          },
          settings: await read($, deckSettings),
        },
        {
          reset: () => void resetSettings($),
          set: patch => void saveSettings($, patch),
        },
        columns,
      )
    }
  }
}
