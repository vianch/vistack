import { atom, read, update } from 'claude-code'

import { nickname, roleOf } from '../lib/crew'
import { decidingPick, mayApply, rosterModel, settledPick } from '../lib/jev'
import { partyOf } from '../lib/org'
import { guardSpawn } from '../lib/seat-guard'
import { startConsult } from './advisor'
import { AGENT_CAP } from './agents'
import { addComm, tail } from './comms'
import { DEFAULTS, PLUGIN } from './defaults'
import { addPick, decide, forkCall } from './forks'
import { enqueue } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar, EventResult } from 'claude-code'
import type { ArgOf, NextOf } from './events'
import type { DeckAgent } from '../../types'

const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const forkLayer = atom({ plugin: 'vistack', key: 'forkLayer' } as const, DEFAULTS.forkLayer)

const PROMPT_CAP = 8000

export async function onAgentSpawn($: Dollar, e: ArgOf<'agent.spawn'>, next: NextOf<'agent.spawn'>): Promise<EventResult<'agent.spawn'>> {
  // The deck's own hire and reload come back through here; the job that made them records them.
  const isOwn = next.origin.plugin === PLUGIN
  const request = `${e.description}\n\n${e.prompt}`
  const call = !isOwn && mayApply(session.config.jevMode, e.subagentType, e.model) ? await forkCall($) : null
  const asked = call === null ? null : await decide($, call.argv, request, 'agent-spawn')
  const choice = asked === null || asked.decision === null ? undefined : rosterModel(session.roster, asked.decision)
  const started = await next(guardSpawn(choice === undefined ? e : { ...e, model: choice }, await $.session.model().catch(() => '')))

  if (started.deny !== undefined || started.agentId === undefined) {
    return started
  }

  const agentId = started.agentId
  const at = await $.clock.now()
  const subject = `${e.subagentType}: ${e.description}`

  await update($, agents, list => {
    const agent: DeckAgent = {
      agentId,
      description: e.description,
      generation: 1,
      model: started.model,
      nickname: nickname(e.subagentType, agentId, list.map(one => one.nickname)),
      prompt: e.prompt.slice(0, PROMPT_CAP),
      startedAt: at,
      status: 'running',
      toolUseId: e.tool_use_id,
      type: e.subagentType,
      ...(e.parentAgentId === undefined ? {} : { parentId: e.parentAgentId }),
    }

    return [...list.filter(one => one.agentId !== agentId), agent].slice(-AGENT_CAP)
  })
  if (isOwn) {
    return started
  }
  // A fallback advisor agent. The deck's own hires step past these hooks, so their end never
  // arrives to close a consult.
  if (roleOf(e.subagentType) === 'advisor') {
    const turnId = e.parentAgentId === undefined ? session.currentTurnId : undefined

    await startConsult($, { at, id: agentId, source: 'agent', ...(turnId === undefined ? {} : { turnId }) })
  }
  await addComm($, { at, from: e.parentAgentId ?? 'coordinator', kind: 'dispatch', text: tail(e.description), to: agentId })
  if (call !== null && asked !== null) {
    const ask = decidingPick({
      ...call.shown,
      actual: started.model,
      agentId,
      at,
      hasCallerModel: false,
      id: `agent-${agentId}`,
      mode: session.config.jevMode,
      scope: 'agent',
      subagentType: e.subagentType,
      subject,
      trigger: 'spawn-apply',
    })

    await addPick($, { ...settledPick(ask, asked, session.roster, (await read($, forkLayer))?.ladder ?? []), isApplied: choice !== undefined })
  } else if (session.config.jevMode !== 'off') {
    enqueue({ agentId, at, hasCallerModel: e.model !== undefined, kind: 'decide-agent', model: started.model, request, subagentType: e.subagentType, subject })
  }

  return started
}

export async function onSessionSend($: Dollar, e: ArgOf<'session.send'>, next: NextOf<'session.send'>): Promise<EventResult<'session.send'>> {
  const sent = await next(e)

  if (!sent.isDelivered) {
    return sent
  }

  const isDeck = e.origin.kind === 'plugin' && e.origin.name === PLUGIN

  await addComm($, {
    from: isDeck ? 'deck' : (e.agentId ?? 'coordinator'),
    kind: 'message',
    text: tail(e.text),
    to: partyOf(e.to, await read($, agents)),
  })

  return sent
}
