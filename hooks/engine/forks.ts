import { atom, read, update } from 'claude-code'

import { historyPicksOf } from '../lib/history'
import {
  DEFAULT_ROSTER,
  askedOf,
  decidingPick,
  decisionContext,
  forkCallOf,
  forkLayerOf,
  frontmatterModel,
  isMatchPath,
  settledPick,
  statusArgs,
} from '../lib/jev'
import { TURN_TEXT_CAP } from '../lib/ledger'
import { promptNonSliceOf, skippedPick, spawnNonSliceOf } from '../lib/non-slice'
import { historyTallyOf } from '../lib/type-overview'
import { DEFAULTS } from './defaults'
import { PROCESS_TIMEOUT_MS, exists, fileSize, pluginRoots, readText } from './host'
import { enqueueOnce } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { Asked } from '../lib/jev'
import type { Job } from './queue'
import type { DeckPick } from '../../types'

const forkLayer = atom({ plugin: 'vistack', key: 'forkLayer' } as const, DEFAULTS.forkLayer)
const historyPicks = atom({ plugin: 'vistack', key: 'historyPicks' } as const, DEFAULTS.historyPicks)
const historyTally = atom({ plugin: 'vistack', key: 'historyTally' } as const, DEFAULTS.historyTally)
const picks = atom({ plugin: 'vistack', key: 'picks' } as const, DEFAULTS.picks)
const steps = atom({ plugin: 'vistack', key: 'steps' } as const, DEFAULTS.steps)
const turns = atom({ plugin: 'vistack', key: 'turns' } as const, DEFAULTS.turns)

const FS_READ_LIMIT_BYTES = 4 * 1024 * 1024

export async function loadDecisionScript($: Dollar): Promise<void> {
  for (const root of pluginRoots($)) {
    const path = `${root}/scripts/vistack-decision.py`

    if (await exists($, path)) {
      session.script = path

      const mechanical = frontmatterModel((await readText($, `${root}/agents/implementer.md`)) ?? '')
      const complex = frontmatterModel((await readText($, `${root}/agents/senior-implementer.md`)) ?? '')

      session.roster = { complex: complex ?? DEFAULT_ROSTER.complex, mechanical: mechanical ?? DEFAULT_ROSTER.mechanical }

      return
    }
  }
  session.script = null
}

// The fork layer's history and switch file live in the consuming repo when it uses viStack.
async function decisionFlags($: Dollar): Promise<string[]> {
  const stateDir = `${session.cwd}/.claude/vistack`

  if (!(await exists($, stateDir))) {
    return ['--no-history']
  }

  const decisions = `${stateDir}/decisions.json`

  return ['--history', `${stateDir}/decision-history.jsonl`, ...((await exists($, decisions)) ? ['--config', decisions] : [])]
}

export async function forkCall($: Dollar, decisionType?: string) {
  return forkCallOf(session.script, session.script === null ? [] : await decisionFlags($), decisionType)
}

export async function decide($: Dollar, argv: string[] | null, request: string, source: string, decisionType?: string): Promise<Asked> {
  if (argv === null) {
    return askedOf('script not found', 0)
  }

  const startedAt = await $.clock.now()
  const ran = await $.process
    .run(argv, { cwd: session.cwd, stdin: decisionContext(request, source), timeoutMs: 20_000 })
    .catch((error: unknown) => String(error))

  return askedOf(ran, (await $.clock.now()) - startedAt, decisionType)
}

export async function addPick($: Dollar, pick: DeckPick): Promise<void> {
  await update($, picks, list => [...list.filter(one => one.id !== pick.id), pick].slice(-80))
}

async function patchPick($: Dollar, id: string, patch: (pick: DeckPick) => DeckPick): Promise<void> {
  await update($, picks, list => list.map(pick => (pick.id === id ? patch(pick) : pick)))
}

async function recordOutcome($: Dollar, pick: DeckPick): Promise<void> {
  if (session.script === null || pick.decisionId === undefined || !(await exists($, `${session.cwd}/.claude/vistack`))) {
    return
  }

  const evidence = `actual=${pick.actual ?? '?'} recommended=${pick.recommended} usd=${(pick.usd ?? 0).toFixed(4)}`
  const ran = await $.process
    .run(
      [
        'python3',
        session.script,
        'outcome',
        pick.decisionId,
        pick.result ?? 'unknown',
        '--evidence',
        evidence,
        '--history',
        `${session.cwd}/.claude/vistack/decision-history.jsonl`,
      ],
      { cwd: session.cwd, timeoutMs: 10_000 },
    )
    .catch(() => null)

  if (ran?.exitCode === 0) {
    await patchPick($, pick.id, one => ({ ...one, outcomeRecorded: true }))
  }
}

type ForkAsk = Omit<Parameters<typeof decidingPick>[0], 'command' | 'history' | 'mode'>

// The row shows while the script runs; its answer, or why there is none, settles it in place.
async function askFork($: Dollar, ask: ForkAsk, request: string, source: string): Promise<boolean> {
  const call = await forkCall($, ask.decisionType)

  await addPick($, decidingPick({ ...ask, ...call.shown, mode: session.config.jevMode }))

  const asked = await decide($, call.argv, request, source, ask.decisionType)
  const ladder = (await read($, forkLayer))?.ladder ?? []

  await patchPick($, ask.id, pick => settledPick(pick, asked, session.roster, ladder))

  const isRecorded = call.shown.history !== undefined && call.shown.history !== 'off'

  return isRecorded
}

const readHistoryAfter = (recorded: readonly boolean[]): void => {
  if (recorded.includes(true)) {
    enqueueOnce({ kind: 'fork-history' })
  }
}

function skipFork($: Dollar, ask: ForkAsk, why: string): Promise<void> {
  return addPick($, skippedPick(decidingPick({ ...ask, mode: session.config.jevMode }), why))
}

export async function decideTurn($: Dollar, turnId: string, text: string, at: number): Promise<void> {
  const firstStep = (await read($, steps)).find(step => step.agentId === undefined && step.turnId === turnId)
  const ask = { at, id: `turn-${turnId}`, scope: 'main' as const, subject: text.slice(0, TURN_TEXT_CAP), trigger: 'prompt' as const, turnId }
  const why = promptNonSliceOf(text)

  if (why !== undefined) {
    return skipFork($, ask, why)
  }

  const recorded = [await askFork($, firstStep === undefined ? ask : { ...ask, actual: firstStep.model }, text, 'main-turn')]

  if (isMatchPath(await read($, turns), turnId, text)) {
    recorded.push(await askFork($, { ...ask, decisionType: 'playbook-selection', id: `${ask.id}-playbook` }, text, 'main-turn'))
    recorded.push(await askFork($, { ...ask, decisionType: 'intake-analysis', id: `${ask.id}-intake` }, text, 'main-turn'))
  }
  readHistoryAfter(recorded)
}

export async function decideAgent($: Dollar, job: Extract<Job, { kind: 'decide-agent' }>): Promise<void> {
  const { agentId, at, hasCallerModel, model: actual, request, subagentType, subject } = job
  const ask = { actual, agentId, at, hasCallerModel, id: `agent-${agentId}`, scope: 'agent' as const, subagentType, subject, trigger: 'spawn' as const }
  const why = spawnNonSliceOf(subagentType)

  if (why !== undefined) {
    return skipFork($, ask, why)
  }
  readHistoryAfter([await askFork($, ask, request, 'agent-spawn')])
}

export async function readHistory($: Dollar): Promise<void> {
  const path = `${session.cwd}/.claude/vistack/decision-history.jsonl`
  const text = await readText($, path)
  const size = text === null ? await fileSize($, path) : 0
  const startedAt = (await $.session.usage().catch(() => null))?.startedAt ?? Number.POSITIVE_INFINITY
  const ladder = (await read($, forkLayer))?.ladder ?? []

  await update($, historyPicks, () => historyPicksOf(text, startedAt, session.roster, ladder))
  await update($, historyTally, () => ({ ...historyTallyOf(text), ...(size > FS_READ_LIMIT_BYTES ? { tooLargeBytes: size } : {}) }))
}

export async function settlePick($: Dollar, pickId: string, result: string, cost: number | null): Promise<void> {
  const found = (await read($, picks)).find(pick => pick.id === pickId)

  if (found === undefined) {
    return
  }

  const settled = { ...found, result, usd: cost }

  await patchPick($, pickId, () => settled)
  await recordOutcome($, settled)
}

// `decisions status` sends nothing off the machine. Skipped while suggestions are off or no script
// was found; the fork layer then says which. The decision history is read either way.
export async function readForkLayer($: Dollar): Promise<void> {
  const base = { ladder: [] as string[], mode: session.config.jevMode, readAt: await $.clock.now(), ...(session.script === null ? {} : { script: session.script }) }
  const switchFile = `${session.cwd}/.claude/vistack/decisions.json`
  const argv = session.script === null ? null : statusArgs(session.script, (await exists($, switchFile)) ? switchFile : undefined)
  const ran =
    session.config.jevMode === 'off' || argv === null
      ? null
      : await $.process.run(argv, { cwd: session.cwd, timeoutMs: PROCESS_TIMEOUT_MS }).catch((error: unknown) => String(error))

  const layer = ran === null ? base : forkLayerOf(base, ran)

  await update($, forkLayer, () => layer)
  await readHistory($)
}
