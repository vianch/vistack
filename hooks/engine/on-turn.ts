import { atom, read, update } from 'claude-code'

import { consultsFromStep } from '../lib/advisor'
import { addUp, makeStep, patchAgent, patchTurn, recordStep, recordTurn } from '../lib/ledger'
import { ADVISOR_TOOL, mergeConsults } from '../lib/org'
import { agentConsult, endConsult, isAgentAdvising, startConsult } from './advisor'
import { findAgent } from './agents'
import { addComm, setActivity, tail } from './comms'
import { DEFAULTS } from './defaults'
import { enqueue } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar, EventResult, TurnStepChunk, TurnStepResult } from 'claude-code'
import type { ArgOf, NextOf } from './events'
import type { DeckActivity } from '../../types'

const advisor = atom({ plugin: 'vistack', key: 'advisor' } as const, DEFAULTS.advisor)
const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const openId = atom({ plugin: 'vistack', key: 'openId' } as const, DEFAULTS.openId)
const picks = atom({ plugin: 'vistack', key: 'picks' } as const, DEFAULTS.picks)
const steps = atom({ plugin: 'vistack', key: 'steps' } as const, DEFAULTS.steps)
const turns = atom({ plugin: 'vistack', key: 'turns' } as const, DEFAULTS.turns)

// What one streamed chunk says the loop is doing; null for the chunks that change nothing.
const chunkActivity = (chunk: TurnStepChunk): Pick<DeckActivity, 'kind' | 'detail'> | null => {
  switch (chunk.kind) {
    case 'thinking':
      return { detail: '', kind: 'thinking' }
    case 'text':
      return { detail: '', kind: 'writing' }
    case 'tool':
      return { detail: chunk.name, kind: 'tool' }
    default:
      return null
  }
}

export async function onTurnStart($: Dollar, e: ArgOf<'turn.start'>, next: NextOf<'turn.start'>): Promise<EventResult<'turn.start'>> {
  const started = await next(e)
  const at = await $.clock.now()

  session.currentTurnId = e.turnId
  if (session.pendingLoop !== null && session.pendingLoop.turnId === undefined) {
    session.pendingLoop = { ...session.pendingLoop, turnId: e.turnId }
  }
  await update($, turns, list => recordTurn(list, { startedAt: at, text: e.text, turnId: e.turnId }))
  await update($, openId, () => '')
  if (e.text.trim() !== '') {
    await addComm($, { at, from: 'user', kind: 'prompt', text: tail(e.text), to: 'coordinator' })
  }
  enqueue({ kind: 'model' })
  if (session.config.jevMode !== 'off' && e.text.trim() !== '') {
    enqueue({ at, kind: 'decide-turn', text: e.text, turnId: e.turnId })
  }

  return started
}

export async function* onTurnStep($: Dollar, e: ArgOf<'turn.step'>, next: NextOf<'turn.step'>): AsyncGenerator<TurnStepChunk, TurnStepResult> {
  const startedAt = await $.clock.now()
  const key = e.agentId ?? 'main'
  const stream = next(e)
  let kind: DeckActivity['kind'] | null = null
  const consultIds: string[] = []

  let result: TurnStepResult | undefined

  try {
    for (;;) {
      const item = await stream.next()

      if (item.done === true) {
        result = item.value
        break
      }

      const chunk = item.value

      try {
        const seen = chunkActivity(chunk)

        // Written when the kind changes or a new tool call begins, never per text delta.
        if (seen !== null && (seen.kind !== kind || seen.kind === 'tool')) {
          const at = await $.clock.now()

          kind = seen.kind
          await setActivity($, key, { ...seen, since: at })
          if (chunk.kind === 'tool' && ADVISOR_TOOL.test(chunk.name)) {
            consultIds.push(chunk.id)
            await startConsult($, { at, id: chunk.id, turnId: e.turnId })
          }
        }
      } catch (error) {
        $.ui.log(`vistack-deck turn.step: ${String(error)}`, { to: 'debug' })
      }
      yield chunk
    }
  } finally {
    // An aborted stream ends here too: no loop is left showing work it stopped doing. A consult
    // the stream started ends here, never at a change of chunk kind.
    const stoppedAt = await $.clock.now()

    for (const id of consultIds) {
      await endConsult($, id, stoppedAt).catch(() => undefined)
    }
    await setActivity($, key, null).catch(() => undefined)
  }

  const endedAt = await $.clock.now()
  // The API's own calls, main loop only: a subagent's transcript carries no advisor tokens. One
  // cut short before its result closes with the step.
  const served = e.agentId === undefined ? consultsFromStep(result).map(found => ({ endedAt, ...found })) : []

  if (served.length > 0) {
    await update($, advisor, value => ({ ...value, consults: mergeConsults(value.consults, served, endedAt).consults }))
    enqueue({ kind: 'advisor-scan' })
  }
  const step = makeStep({
    endedAt,
    hasStop: result.stopReason !== null,
    index: e.index,
    model: e.model,
    startedAt,
    turnId: e.turnId,
    usage: result.usage,
    ...(e.agentId === undefined ? {} : { agentId: e.agentId }),
  })

  await update($, steps, list => recordStep(list, step))
  await update($, picks, list =>
    list.map(pick =>
      pick.actual === undefined &&
      ((pick.scope === 'main' && step.agentId === undefined && pick.turnId === step.turnId) ||
        (pick.scope === 'agent' && pick.agentId === step.agentId))
        ? { ...pick, actual: step.model }
        : pick,
    ),
  )
  enqueue({ isForced: false, kind: 'usage' })

  return result
}

export async function onTurnComplete($: Dollar, e: ArgOf<'turn.complete'>, next: NextOf<'turn.complete'>): Promise<EventResult<'turn.complete'>> {
  const done = await next(e)
  const at = await $.clock.now()
  const stepList = await read($, steps)

  if (e.agentId === undefined) {
    const cost = addUp(stepList.filter(step => step.agentId === undefined && step.turnId === e.turnId))

    await update($, turns, list =>
      patchTurn(list, e.turnId, { answer: e.answer.slice(-4000), durationMs: e.durationMs, reason: e.reason }),
    )
    session.currentTurnId = undefined
    if (session.pendingLoop?.turnId === e.turnId) {
      enqueue({ args: session.pendingLoop.args, at: session.pendingLoop.at, kind: 'loop-tie' })
      session.pendingLoop = null
    }
    if (e.answer.trim() !== '') {
      await addComm($, { at, from: 'coordinator', kind: 'answer', text: tail(e.answer), to: 'user' })
    }
    enqueue({ kind: 'settle', pickId: `turn-${e.turnId}`, result: e.reason, usd: cost.isPartial ? null : cost.usd })
    enqueue({ kind: 'advisor-scan' })
    enqueue({ kind: 'monitor-scan' })
    enqueue({ kind: 'monitor-crons' })
  } else {
    const agentId = e.agentId
    const own = stepList.filter(step => step.agentId === agentId)
    const cost = addUp(own)
    const status = e.reason === 'answer' ? 'completed' : e.reason === 'aborted' ? 'killed' : 'failed'
    const parent = (await findAgent($, agentId))?.parentId ?? 'coordinator'
    const consult = (await read($, advisor)).consults.find(one => one.id === agentId && one.source === 'agent')

    await update($, agents, list => patchAgent(list, agentId, { answer: e.answer.slice(-2000), endedAt: at, status }))
    if (e.answer.trim() !== '') {
      await addComm($, { at, from: agentId, kind: 'report', text: tail(e.answer), to: parent })
    }
    // The agent list may have closed it first, without the answer.
    if (consult !== undefined && (isAgentAdvising(consult) || consult.advice === undefined)) {
      await endConsult($, agentId, at, agentConsult(own, e.answer))
    }
    enqueue({ kind: 'settle', pickId: `agent-${agentId}`, result: e.reason, usd: cost.isPartial ? null : cost.usd })
  }
  enqueue({ isForced: true, kind: 'usage' })

  return done
}
