import { applyChange } from '../lib/monitor-row'
import { withLoopArgs } from '../lib/relaunch'
import { scanAdvisor } from './advisor'
import { askAgent, draftPrompt, fireAgent, killAgent, rehire, stopTurn, syncAgents } from './agents'
import { loadAbout, loadModel, refreshUsage } from './facts'
import { decideAgent, decideTurn, loadDecisionScript, readForkLayer, readHistory, settlePick } from './forks'
import { checkLazygit, previewGit, refreshGit, toggleLazygit } from './git'
import { detach } from './host'
import {
  applyNotes,
  relaunchMonitor,
  reviseMonitors,
  scanMonitorNotes,
  startLoop,
  stopAllMonitors,
  stopMonitor,
  syncAgentMonitors,
  syncCrons,
} from './monitors'
import { forkChain, mainChain, nextJob, noteFinished, stopChain } from './queue'
import { syncReviewWatch, turnWatchOff } from './review-watch'
import { refreshPrs, refreshWorkflow } from './workflow'

import type { EngineInterface as Dollar } from 'claude-code'
import type { Chain, Job } from './queue'

async function runJob($: Dollar, job: Job): Promise<void> {
  switch (job.kind) {
    case 'usage':
      return refreshUsage($, job.isForced)
    case 'workflow':
      return refreshWorkflow($)
    case 'prs':
      return refreshPrs($)
    case 'agents':
      await syncAgents($)

      return syncAgentMonitors($)
    case 'script':
      return loadDecisionScript($)
    case 'about':
      return loadAbout($)
    case 'model':
      return loadModel($)
    case 'advisor-scan':
      return scanAdvisor($)
    case 'lazygit-check':
      return checkLazygit($)
    case 'lazygit-toggle':
      return toggleLazygit($)
    case 'decide-turn':
      return decideTurn($, job.turnId, job.text, job.at)
    case 'decide-agent':
      return decideAgent($, job)
    case 'fork-history':
      return readHistory($)
    case 'settle':
      return settlePick($, job.pickId, job.result, job.usd)
    case 'kill':
      return killAgent($, job.agentId)
    case 'fire':
      return fireAgent($, job.agentId)
    case 'hire':
      return rehire($, job.agentId, job.isReload)
    case 'ask-agent':
      return askAgent($, job.agentId, job.text)
    case 'draft':
      return draftPrompt($, job.text)
    case 'stop-turn':
      return stopTurn($)
    case 'monitor-change':
      return reviseMonitors($, list => applyChange(list, job.change))
    case 'monitor-notes':
      return applyNotes($, job.notes)
    case 'monitor-scan':
      return scanMonitorNotes($)
    case 'monitor-crons':
      return syncCrons($)
    case 'monitor-stop':
    case 'wakeup-stop':
      return stopMonitor($, job.id)
    case 'monitor-stop-all':
      return stopAllMonitors($)
    case 'monitor-relaunch':
      return detach($, job.kind, relaunchMonitor($, job.id))
    case 'loop-create':
      return detach($, job.kind, startLoop($, job.args))
    case 'loop-tie':
      return reviseMonitors($, list => withLoopArgs(list, job.args, job.at))
    case 'review-watch':
      return syncReviewWatch($)
    case 'review-watch-off':
      return turnWatchOff($)
    case 'fork-status':
      return readForkLayer($)
    case 'git':
      return refreshGit($)
    case 'git-preview':
      return previewGit($, job.path, job.area)
  }
}

async function drain($: Dollar, chain: Chain): Promise<void> {
  if (chain.running !== null) {
    return
  }
  try {
    for (let job = nextJob(chain); job !== undefined; job = nextJob(chain)) {
      const { kind } = job

      chain.running = job
      await runJob($, job).catch((error: unknown) => $.ui.log(`vistack-deck ${kind}: ${String(error)}`, { to: 'debug' }))
      noteFinished(kind)
    }
  } finally {
    chain.running = null
  }
}

export function drainAll($: Dollar): void {
  void drain($, stopChain)
  void drain($, mainChain)
  void drain($, forkChain)
}
