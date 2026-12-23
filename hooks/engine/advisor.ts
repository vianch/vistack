import { atom, read, update } from 'claude-code'

import { adviceHead, advisorSteps, consultsFromApi, consultsFromTranscript } from '../lib/advisor'
import { addUp, recordStep } from '../lib/ledger'
import { CONSULT_CAP, consultsFrom, mergeConsults } from '../lib/org'
import { addComm, tail } from './comms'
import { DEFAULTS } from './defaults'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { DeckConsult, DeckStep } from '../../types'

const advisor = atom({ plugin: 'vistack', key: 'advisor' } as const, DEFAULTS.advisor)
const steps = atom({ plugin: 'vistack', key: 'steps' } as const, DEFAULTS.steps)

// The main transcript's advisor rows. `$1` is the session id, the file's name in whichever project
// directory holds it; grep reads past $.fs.read's 4 MiB cap.
const ADVISOR_ROWS = [
  `grep -h -s -F -e '"advisor_tool_result"' -e '"name":"advisor"'`,
  '-- "${CLAUDE_CONFIG_DIR:-$HOME/.claude}"/projects/*/"$1".jsonl',
].join(' ')
const SESSION_ID = /^[\w-]+$/

// A fallback advisor agent still at work: its consult ends with the agent's turn. A consult read
// back from the session may never have been seen to start, so only these keep the seat advising.
export const isAgentAdvising = (consult: DeckConsult): boolean => consult.source === 'agent' && consult.endedAt === undefined

export async function startConsult($: Dollar, consult: DeckConsult): Promise<void> {
  await update($, advisor, value => ({
    consults: [...value.consults.filter(one => one.id !== consult.id), consult].slice(-CONSULT_CAP),
    isAdvising: true,
    since: consult.at,
  }))
}

// Posts new advice to the comms, except a fallback agent's: its report already carries it.
export async function endConsult($: Dollar, id: string, at: number, found: Partial<DeckConsult> = {}): Promise<void> {
  const known = (await read($, advisor)).consults.find(consult => consult.id === id)

  await update($, advisor, value => {
    const consults = value.consults.map(consult =>
      consult.id === id ? { ...consult, ...found, endedAt: at, ms: Math.max(0, at - consult.at) } : consult,
    )

    return { ...value, consults, isAdvising: consults.some(isAgentAdvising) }
  })
  if (found.advice !== undefined && known !== undefined && known.advice === undefined && known.source !== 'agent') {
    await addComm($, { at, from: 'advisor', kind: 'advice', text: tail(found.advice), to: 'coordinator' })
  }
}

export const agentConsult = (own: readonly DeckStep[], answer: string): Partial<DeckConsult> => {
  const totals = addUp(own)
  const model = own[own.length - 1]?.model
  const advice = answer.trim()

  return {
    ...(model === undefined
      ? {}
      : {
          cacheRead: totals.cacheRead,
          cacheWrite: totals.cacheWrite,
          input: totals.input,
          model,
          output: totals.output,
          usd: totals.isPartial ? null : totals.usd,
        }),
    ...(advice === '' ? {} : { advice, adviceHead: adviceHead(advice) }),
  }
}

// '' when the file or grep is missing, which leaves the consults unpriced.
async function readAdvisorRows($: Dollar): Promise<string> {
  const id = session.sessionId === '' ? await $.session.id().catch(() => '') : session.sessionId

  if (!SESSION_ID.test(id)) {
    return ''
  }

  const ran = await $.process.run(['sh', '-c', ADVISOR_ROWS, 'sh', id], { timeoutMs: 10_000 }).catch(() => null)

  return ran?.stdout ?? ''
}

const isSameStep = (known: DeckStep | undefined, step: DeckStep): boolean =>
  known !== undefined && (Object.keys(step) as (keyof DeckStep)[]).every(key => known[key] === step[key])

// One priced step per server consult, so the per-model table counts the advisor. A fallback
// agent's own steps already price it.
async function recordAdvisorSteps($: Dollar, consults: readonly DeckConsult[]): Promise<void> {
  const found = advisorSteps(consults.filter(consult => consult.source !== 'agent'))

  await update($, steps, list =>
    found.reduce((next, step) => (isSameStep(next.find(one => one.key === step.key), step) ? next : recordStep(next, step)), list),
  )
}

// A server consult whose model and tokens the transcript has not given yet; an error has none.
const isUnpriced = (consult: DeckConsult): boolean =>
  consult.source !== undefined && consult.source !== 'agent' && consult.model === undefined && consult.error === undefined

// Server consults read back from the session: the api form gives each result, the transcript the
// advisor's model and tokens. The rows give a client advisor tool's advice.
export async function scanAdvisor($: Dollar): Promise<void> {
  const at = await $.clock.now()
  const session = [
    ...consultsFromApi(await $.session.messages({ as: 'api' }).catch(() => [])),
    ...consultsFrom(await $.session.messages().catch(() => [])),
  ]
  const isPricing = mergeConsults((await read($, advisor)).consults, session, at).consults.some(isUnpriced)
  const found = isPricing ? [...session, ...consultsFromTranscript(await readAdvisorRows($))] : session

  if (found.length === 0) {
    return
  }

  const { advised } = mergeConsults((await read($, advisor)).consults, found, at)

  await update($, advisor, value => ({ ...value, consults: mergeConsults(value.consults, found, at).consults }))
  await recordAdvisorSteps($, (await read($, advisor)).consults)
  for (const consult of advised) {
    await addComm($, { at, from: 'advisor', kind: 'advice', text: tail(consult.advice ?? ''), to: 'coordinator' })
  }
}
