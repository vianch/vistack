import { expect, mock, test } from 'claude-code/testing'

import { gate, pane, startDeck } from './support/session'

import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import type { Host } from './support/session'

const FIRST_WAKE = 900_000
const NEXT_WAKE = 1_800_000
const NEW_PR = { command: 'gh pr create --draft', tool: 'Bash' } as never
const CRON = { cron: '*/5 * * * *', prompt: 'check CI', recurring: true, tool: 'CronCreate' } as never
const WATCH = { command: 'tail -f log', description: 'watch', timeout_ms: 600_000, tool: 'Monitor' } as never

const wakeup = (delaySeconds: number) => ({ delaySeconds, prompt: '/check', reason: 'check later', tool: 'ScheduleWakeup' }) as never

type Held = { cronList: Promise<void>; gh: Promise<void> }

const answerToolsRecordingStops = (on: On, held: Held): unknown[] => {
  const stopped: unknown[] = []

  on('tool.call', async (_engine, e) => {
    const call = e as unknown as Record<string, unknown>

    switch (call.tool) {
      case 'Monitor':
        return { result: { taskId: 'm1', timeoutMs: 600_000 }, text: 'watching' } as never
      case 'CronCreate':
        return { result: { humanSchedule: 'every 5 minutes', id: 'c1', recurring: true }, text: 'scheduled' } as never
      case 'CronList':
        await held.cronList

        return { result: { jobs: [{ cron: '*/5 * * * *', humanSchedule: 'every 5 minutes', id: 'c1', prompt: 'check CI', recurring: true }] }, text: '1 job' } as never
      case 'CronDelete':
        stopped.push(call.id)
        break
      case 'TaskStop':
        stopped.push(call.task_id)
        break
      case 'ScheduleWakeup':
        if (call.stop !== true) {
          return { result: { scheduledFor: call.delaySeconds === 900 ? FIRST_WAKE : NEXT_WAKE }, text: 'scheduled' } as never
        }
        stopped.push('wakeups')
        break
    }

    return { result: {}, text: 'ok' } as never
  })

  return stopped
}

const startHeld = ($: Engine, on: On, held: Held): Promise<Host> =>
  startDeck($, on, {
    heldUntil: {
      get gh() {
        return held.gh
      },
    },
    stored: { deckFolds: { 'monitors-ended': false }, deckRealm: 'github.com/acme' },
  })

test('stopping a monitor, an agent and the turn does not wait for a PR search', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const search = gate()
  const held: Held = { cronList: Promise.resolve(), gh: Promise.resolve() }
  const stopped = answerToolsRecordingStops(on, held)
  const aborted: string[] = []

  on('agent.spawn', () => ({ agentId: 'a1', model: 'x' }))
  on('turn.abort', (_engine, e) => {
    aborted.push(e.turnId)

    return { value: undefined }
  })

  const { ran } = await startHeld($, on, held)

  await clock.advance(600)
  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await $.agent.spawn({ description: 'map it', prompt: 'Map it.', subagentType: 'Explore' } as never)
  await $.tool.call(WATCH)
  await clock.advance(600)
  held.gh = search.isOpen
  ran.length = 0
  await $.tool.call(NEW_PR)
  await clock.advance(300)
  expect(ran.some(argv => argv[0] === 'gh')).toBe(true)

  const ui = await $.ui.mount(pane())

  await ui.press({ key: 'sel-mon-m1' })
  await ui.press({ key: 'mon-stop-m1' })
  await ui.press({ key: 'mon-stop-m1' })
  await ui.press({ key: 'tab-agents' })
  await ui.press({ key: 'sel-a1' })
  await ui.press({ key: 'kill-a1' })
  await ui.press({ key: 'kill-a1' })
  await ui.press({ key: 'sel-coordinator' })
  await ui.press({ key: 'stop-coordinator' })
  await ui.press({ key: 'stop-coordinator' })
  await clock.advance(300)
  expect({ aborted, stopped }).toEqual({ aborted: ['t1'], stopped: ['m1', 'a1'] })
  search.open()
  await ui.unmount()
})

test('a cron list read before a cancel does not bring the cron back', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const list = gate()
  const held: Held = { cronList: Promise.resolve(), gh: Promise.resolve() }
  const stopped = answerToolsRecordingStops(on, held)

  await startHeld($, on, held)
  await $.tool.call(CRON)
  await clock.advance(600)
  held.cronList = list.isOpen
  await $.turn.start({ text: 'go on', turnId: 't1' })
  await $.turn.complete({ answer: 'done', durationMs: 5, isAborted: false, reason: 'answer', turnId: 't1' })
  await clock.advance(300)

  const ui = await $.ui.mount(pane())

  await ui.press({ key: 'sel-mon-c1' })
  await ui.press({ key: 'mon-cancel-c1' })
  await ui.press({ key: 'mon-cancel-c1' })
  await clock.advance(300)
  expect(stopped).toEqual(['c1'])
  list.open()
  await clock.advance(600)
  expect(await ui.find({ text: /^ canceled $/ })).toBeDefined()
  expect(await ui.find({ text: /0 running · 0 active/ })).toBeDefined()
  await ui.unmount()
})

const pressWithNextWakeupQueued = async ($: Engine, on: On, press: readonly string[]) => {
  const clock = mock.clock(on, { now: 1_000 })
  const search = gate()
  const held: Held = { cronList: Promise.resolve(), gh: Promise.resolve() }
  const stopped = answerToolsRecordingStops(on, held)

  on('ui.toast', () => ({ value: undefined }))
  await startHeld($, on, held)
  await $.tool.call(wakeup(900))
  await clock.advance(600)
  held.gh = search.isOpen
  await $.tool.call(NEW_PR)
  await clock.advance(300)
  await $.tool.call(wakeup(1800))

  const ui = await $.ui.mount(pane())

  for (const key of press) {
    await ui.press({ key })
  }
  await clock.advance(300)
  search.open()
  await clock.advance(600)

  return { stopped, ui }
}

test('Stop all also ends a /loop wakeup whose start was still queued', async ($, on) => {
  const { stopped, ui } = await pressWithNextWakeupQueued($, on, ['mon-stop-all', 'mon-stop-all'])

  expect(stopped).toEqual(['wakeups'])
  expect(await ui.find({ text: /0 running · 0 active/ })).toBeDefined()
  await ui.unmount()
})

test('Cancel on a /loop wakeup replaced while the press waited is refused and leaves the new one active', async ($, on) => {
  const row = `wakeup:${FIRST_WAKE}`
  const { stopped, ui } = await pressWithNextWakeupQueued($, on, [`sel-mon-${row}`, `mon-cancel-${row}`, `mon-cancel-${row}`])

  expect(stopped).toEqual([])
  expect(await ui.find({ text: /0 running · 1 active/ })).toBeDefined()
  await ui.unmount()
})
