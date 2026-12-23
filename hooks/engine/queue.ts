import type { DeckGitFile, MonitorChange, MonitorEndNote } from '../../types'

export type Job =
  | { kind: 'usage'; isForced: boolean }
  | { kind: 'workflow' }
  | { kind: 'prs' }
  | { kind: 'agents' }
  | { kind: 'script' }
  | { kind: 'about' }
  | { kind: 'model' }
  | { kind: 'advisor-scan' }
  | { kind: 'lazygit-check' }
  | { kind: 'lazygit-toggle' }
  | { kind: 'decide-turn'; turnId: string; text: string; at: number }
  | { kind: 'decide-agent'; agentId: string; request: string; subject: string; model: string; at: number; subagentType: string; hasCallerModel: boolean }
  | { kind: 'fork-history' }
  | { kind: 'settle'; pickId: string; result: string; usd: number | null }
  | { kind: 'kill'; agentId: string }
  | { kind: 'fire'; agentId: string }
  | { kind: 'hire'; agentId: string; isReload: boolean }
  | { kind: 'ask-agent'; agentId: string; text: string }
  | { kind: 'draft'; text: string }
  | { kind: 'stop-turn' }
  | { kind: 'monitor-change'; change: MonitorChange }
  | { kind: 'monitor-notes'; notes: MonitorEndNote[] }
  | { kind: 'monitor-scan' }
  | { kind: 'monitor-crons' }
  | { kind: 'monitor-stop'; id: string }
  | { kind: 'monitor-stop-all' }
  | { kind: 'wakeup-stop'; id: string }
  | { kind: 'monitor-relaunch'; id: string }
  | { kind: 'loop-create'; args: string }
  | { kind: 'loop-tie'; args: string; at: number }
  | { kind: 'review-watch' }
  | { kind: 'review-watch-off' }
  | { kind: 'fork-status' }
  | { kind: 'git' }
  | { kind: 'git-preview'; path: string; area: DeckGitFile['area'] }

// Jobs of one chain run one at a time. Forks have their own, and a turn's or an agent's end is
// settled there, behind the fork it settles. Stops have one too, so they never wait on a poll.
// `wakeup-stop` and `monitor-stop-all` stay on the main chain: a start still queued there must
// apply first, or the stop misses it and a stopped /loop shows as active.
export type Chain = { jobs: Job[]; running: Job | null }

export const mainChain: Chain = { jobs: [], running: null }
export const forkChain: Chain = { jobs: [], running: null }
export const stopChain: Chain = { jobs: [], running: null }
const FORK_KINDS: ReadonlySet<Job['kind']> = new Set(['decide-turn', 'decide-agent', 'settle'])
const STOP_KINDS: ReadonlySet<Job['kind']> = new Set(['kill', 'monitor-stop', 'stop-turn'])
let forksAwait: 'script' | 'fork-status' | null = 'script'

export const clearQueue = (): void => {
  mainChain.jobs = []
  forkChain.jobs = []
  stopChain.jobs = []
  forksAwait = 'script'
}

const chainOf = (kind: Job['kind']): Chain => {
  if (FORK_KINDS.has(kind)) {
    return forkChain
  }

  return STOP_KINDS.has(kind) ? stopChain : mainChain
}

export const enqueue = (job: Job): void => {
  if (job.kind === 'script') {
    forksAwait = 'script'
  }
  chainOf(job.kind).jobs.push(job)
}

// For a read that repeats: one still waiting to run will see everything this one would.
export const enqueueOnce = (job: Job): void => {
  if (!chainOf(job.kind).jobs.some(queued => queued.kind === job.kind)) {
    enqueue(job)
  }
}

export const enqueueGit = (): void => enqueueOnce({ kind: 'git' })

export const nextJob = (chain: Chain): Job | undefined => (chain === forkChain && forksAwait !== null ? undefined : chain.jobs.shift())

export const noteFinished = (kind: Job['kind']): void => {
  if (kind === forksAwait) {
    forksAwait = kind === 'script' ? 'fork-status' : null
  }
}

export const refreshMonitors = (): void => {
  enqueue({ kind: 'monitor-crons' })
  enqueue({ kind: 'monitor-scan' })
  enqueue({ kind: 'agents' })
  enqueue({ kind: 'workflow' })
}

export const refreshAll = (): void => {
  enqueue({ isForced: true, kind: 'usage' })
  enqueue({ kind: 'prs' })
  enqueue({ kind: 'advisor-scan' })
  enqueue({ kind: 'model' })
  refreshMonitors()
  enqueue({ kind: 'review-watch' })
  enqueue({ kind: 'fork-status' })
  enqueueGit()
}
