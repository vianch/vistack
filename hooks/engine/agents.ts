import { atom, read, update } from 'claude-code'

import { isLive, nickname } from '../lib/crew'
import { patchAgent } from '../lib/ledger'
import { isWorking, nextGeneration, seatName } from '../lib/org'
import { agentConsult, endConsult, isAgentAdvising } from './advisor'
import { addComm } from './comms'
import { DEFAULTS } from './defaults'
import { enqueue } from './queue'
import { session } from './session'

import type { AgentSpawnResult, EngineInterface as Dollar } from 'claude-code'
import type { DeckAgent } from '../../types'

const advisor = atom({ plugin: 'vistack', key: 'advisor' } as const, DEFAULTS.advisor)
const agents = atom({ plugin: 'vistack', key: 'agents' } as const, DEFAULTS.agents)
const selected = atom({ plugin: 'vistack', key: 'selected' } as const, DEFAULTS.selected)
const steps = atom({ plugin: 'vistack', key: 'steps' } as const, DEFAULTS.steps)

export const AGENT_CAP = 60

export async function syncAgents($: Dollar): Promise<void> {
  const known = await read($, agents)

  if (!known.some(agent => isLive(agent.status) || agent.status === 'waiting')) {
    return
  }

  const listed = await $.agent.list()
  const at = await $.clock.now()

  await update($, agents, list => {
    let next = list

    for (const info of listed) {
      const found = next.find(agent => agent.agentId === info.id)

      if (found === undefined) {
        const added: DeckAgent = {
          agentId: info.id,
          description: info.description,
          model: '',
          nickname: nickname(info.type, info.id, next.map(agent => agent.nickname)),
          startedAt: at,
          status: info.status,
          toolUseId: '',
          type: info.type,
          ...(info.parentId === undefined ? {} : { parentId: info.parentId }),
        }

        next = [...next, added]
      } else if (found.status !== info.status) {
        next = patchAgent(next, info.id, {
          status: info.status,
          ...(isLive(info.status) || info.status === 'waiting' ? {} : { endedAt: found.endedAt ?? at }),
        })
      }
    }

    return next.slice(-AGENT_CAP)
  })

  // A fallback advisor that ended with no turn.complete would leave the seat advising.
  const ended = new Set(listed.filter(info => !isLive(info.status) && info.status !== 'waiting').map(info => info.id))
  const open = (await read($, advisor)).consults.filter(consult => isAgentAdvising(consult) && ended.has(consult.id))

  for (const consult of open) {
    await endConsult($, consult.id, at, agentConsult((await read($, steps)).filter(step => step.agentId === consult.id), ''))
  }
}

// TaskStop on the agent; the reason it refused, or null once it stopped.
async function stopAgent($: Dollar, agentId: string): Promise<string | null> {
  try {
    const ran = await $.tool.call({ task_id: agentId, tool: 'TaskStop' })

    if (ran.deny !== undefined) {
      return ran.deny
    }

    return ran.isError === true ? (ran.text ?? 'TaskStop failed') : null
  } catch (error) {
    return String(error)
  }
}

const stopFailure = (agent: DeckAgent, reason: string): string =>
  `Could not stop ${agent.nickname}: ${reason}${
    session.currentTurnId === undefined ? '' : ". If it runs in the foreground, stop the coordinator's turn instead (select it, press x)."
  }`

export async function findAgent($: Dollar, agentId: string): Promise<DeckAgent | undefined> {
  return (await read($, agents)).find(agent => agent.agentId === agentId)
}

export async function killAgent($: Dollar, agentId: string): Promise<void> {
  const agent = await findAgent($, agentId)

  if (agent === undefined) {
    return
  }

  const reason = await stopAgent($, agentId)

  if (reason !== null) {
    $.ui.toast(stopFailure(agent, reason))

    return
  }
  await addComm($, { from: 'deck', kind: 'action', text: 'stop', to: agentId })
  $.ui.toast(`Stopping ${agent.nickname}.`)
  enqueue({ kind: 'agents' })
}

export async function fireAgent($: Dollar, agentId: string): Promise<void> {
  const agent = await findAgent($, agentId)

  if (agent === undefined) {
    return
  }
  if (isWorking(agent)) {
    const reason = await stopAgent($, agentId)

    if (reason !== null) {
      $.ui.toast(stopFailure(agent, reason))

      return
    }
  }

  const at = await $.clock.now()

  await update($, agents, list => patchAgent(list, agentId, { leftAt: at, leftHow: 'fired' }))
  await update($, selected, current => (current === agentId ? '' : current))
  await addComm($, { at, from: 'deck', kind: 'action', text: 'fire', to: agentId })
  $.ui.toast(`${agent.nickname} fired.`)
}

// Hire gives the same job to a new agent beside the old one; reload replaces the old one
// with the seat's next generation.
export async function rehire($: Dollar, agentId: string, isReload: boolean): Promise<void> {
  const old = await findAgent($, agentId)
  const verb = isReload ? 'reload' : 'hire for'

  if (old?.prompt === undefined) {
    $.ui.toast(`Cannot ${verb} ${old?.nickname ?? agentId}: its prompt is unknown.`)

    return
  }
  if (isReload && isWorking(old)) {
    const reason = await stopAgent($, agentId)

    if (reason !== null) {
      $.ui.toast(stopFailure(old, reason))

      return
    }
  }

  const started = await $.agent
    .spawn({ description: old.description, prompt: old.prompt, subagentType: old.type })
    .catch((error: unknown): AgentSpawnResult => ({ deny: String(error) }))

  if (started.deny !== undefined || started.agentId === undefined) {
    $.ui.toast(`Could not ${verb} ${old.nickname}: ${started.deny ?? 'no agent started'}`)

    return
  }

  const hiredId = started.agentId
  const at = await $.clock.now()
  const list = await read($, agents)
  const found = list.find(agent => agent.agentId === hiredId)
  const generation = isReload ? nextGeneration(list, old) : 1
  const name = isReload
    ? `${seatName(old.nickname)} v${generation}`
    : (found?.nickname ?? nickname(old.type, hiredId, list.map(agent => agent.nickname)))
  const hired: DeckAgent = {
    ...(found ?? {
      agentId: hiredId,
      description: old.description,
      model: started.model,
      startedAt: at,
      status: 'running',
      toolUseId: '',
      type: old.type,
    }),
    generation,
    hiredFrom: old.agentId,
    nickname: name,
    prompt: old.prompt,
  }

  await update($, agents, current => {
    const kept = isReload ? patchAgent(current, old.agentId, { leftAt: at, leftHow: 'reloaded' }) : current

    return [...kept.filter(agent => agent.agentId !== hiredId), hired].slice(-AGENT_CAP)
  })
  if (isReload) {
    await update($, selected, current => (current === old.agentId ? hiredId : current))
  }
  await addComm($, { at, from: 'deck', kind: 'action', text: `${isReload ? 'reload' : 'hire'} → ${name}`, to: old.agentId })
  $.ui.toast(isReload ? `${old.nickname} reloaded as ${name}.` : `${name} hired to ${old.description || old.type}.`)
}

export async function askAgent($: Dollar, agentId: string, text: string): Promise<void> {
  const name = (await findAgent($, agentId))?.nickname ?? agentId

  try {
    const sent = await $.session.send({ text, to: { agentId } })

    $.ui.toast(sent.isDelivered ? `Sent to ${name}.` : `Not delivered to ${name}: ${sent.reason}`)
  } catch (error) {
    $.ui.toast(`Not delivered to ${name}: ${String(error)}`)
  }
}

export async function draftPrompt($: Dollar, text: string): Promise<void> {
  try {
    const filled = await $.prompt.fill({ mode: 'replace', text })

    $.ui.toast(filled.isFilled ? 'Draft in your prompt: press Enter to send it.' : 'The prompt box did not take the draft.')
  } catch (error) {
    $.ui.toast(`The prompt box did not take the draft: ${String(error)}`)
  }
}

export async function stopTurn($: Dollar): Promise<void> {
  if (session.currentTurnId === undefined) {
    $.ui.toast('No coordinator turn is running.')

    return
  }
  try {
    await $.turn.abort({ turnId: session.currentTurnId })
    await addComm($, { from: 'deck', kind: 'action', text: 'stop the turn', to: 'coordinator' })
  } catch (error) {
    $.ui.toast(`Could not stop the turn: ${String(error)}`)
  }
}
