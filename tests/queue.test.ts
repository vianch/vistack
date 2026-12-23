import { expect, mock, test } from 'claude-code/testing'

import { clearQueue, enqueue, forkChain, nextJob, noteFinished } from '../hooks/engine/queue'
import { HISTORY_PATH, gate, pane, startDeck } from './support/session'

const RUN_FILE = '/work/.claude/state/s1.json'

const DECISION_CALL = { command: 'python3 scripts/vistack-decision.py decision tier-selection', tool: 'Bash' } as never

const verbs = (ran: string[][]): string[] => ran.filter(argv => argv[0] === 'python3').map(argv => argv[2] ?? '')

test('Stop pressed while a fork is pending stops the monitor at once', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const fork = gate()
  const stopped: unknown[] = []

  on('tool.call', (_engine, e) => {
    const call = e as unknown as Record<string, unknown>

    if (call.tool === 'Monitor') {
      return { result: { taskId: 'm1', timeoutMs: 600_000 }, text: 'watching' } as never
    }
    stopped.push(call.task_id)

    return { result: {}, text: 'stopped' } as never
  })

  const { ran } = await startDeck($, on, { heldUntil: { decision: fork.isOpen } })

  await clock.advance(300)
  await $.tool.call({ command: 'tail -f log', description: 'watch', timeout_ms: 600_000, tool: 'Monitor' } as never)
  await clock.advance(300)
  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await clock.advance(300)
  expect(verbs(ran)).toContain('decision')

  const ui = await $.ui.mount(pane())

  await ui.press({ key: 'sel-mon-m1' })
  await ui.press({ key: 'mon-stop-m1' })
  await ui.press({ key: 'mon-stop-m1' })
  await clock.advance(300)
  expect(stopped).toEqual(['m1'])
  fork.open()
  await ui.unmount()
})

test('a turn that ends while its fork is pending is settled after the fork, with its outcome recorded', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const fork = gate()
  const { ran } = await startDeck($, on, { files: { [HISTORY_PATH]: '' }, heldUntil: { decision: fork.isOpen } })

  await clock.advance(300)
  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await clock.advance(300)
  await $.turn.complete({ answer: 'done', durationMs: 5, isAborted: false, reason: 'answer', turnId: 't1' })
  await clock.advance(300)
  expect(verbs(ran)).not.toContain('outcome')
  fork.open()
  await clock.advance(300)

  const recorded = ran.find(argv => argv[2] === 'outcome')

  expect(recorded?.slice(2, 5)).toEqual(['outcome', 'dec_held', 'answer'])
  expect(verbs(ran).lastIndexOf('decision')).toBeLessThan(verbs(ran).indexOf('outcome'))
})

test('a prompt sent before the first timer tick still finds the decision script', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const status = gate()
  const { ran } = await startDeck($, on, { heldUntil: { decisions: status.isOpen } })

  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await clock.advance(300)
  expect(verbs(ran)).toEqual(['decisions'])
  status.open()
  await clock.advance(600)
  expect(verbs(ran)).toContain('decision')

  const ui = await $.ui.mount(pane())

  await ui.press({ key: 'tab-decisions' })
  expect(await ui.find({ text: /script not found/ })).toBeUndefined()
  await ui.press({ key: 'tab-board' })
  await ui.unmount()
})

test('a poll already queued is not queued again while a slow job holds the queue', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const search = gate()

  on('agent.spawn', () => ({ agentId: 'a1', model: 'x' }))

  const host = await startDeck($, on, { heldUntil: { gh: search.isOpen }, stored: { deckRealm: 'github.com/acme' } })

  await $.agent.spawn({ description: 'map it', prompt: 'Map it.', subagentType: 'Explore' } as never)
  await clock.advance(9_000)
  expect([host.ran.some(argv => argv[0] === 'gh'), host.agentLists]).toEqual([true, 0])
  search.open()
  await clock.advance(250)
  expect(host.agentLists).toBe(1)
})

test('a run file read again unchanged writes no monitors and keeps the first end time', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  let writes = 0

  on('state.set', { key: 'monitors', plugin: 'vistack' }, (_engine, e, next) => {
    writes += 1

    return next(e)
  })
  await startDeck($, on, { files: { [RUN_FILE]: JSON.stringify({ monitor: { status: 'done' }, playbook: 'feature', slices: {} }) } })
  await clock.advance(300)
  expect(writes).toBe(1)
  await clock.advance(60_000)
  expect(writes).toBe(1)
})

test('a fork and its settle run while a later status read is still out', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const status = gate()
  let hold = Promise.resolve()

  on('tool.call', () => ({ result: {}, text: 'ok' }) as never)

  const { ran } = await startDeck($, on, {
    files: { [HISTORY_PATH]: '' },
    heldUntil: {
      get decisions() {
        return hold
      },
    },
  })

  await clock.advance(600)
  hold = status.isOpen
  await $.tool.call(DECISION_CALL)
  await clock.advance(300)
  ran.length = 0
  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await $.tool.call(DECISION_CALL)
  await clock.advance(300)
  await $.turn.complete({ answer: 'done', durationMs: 5, isAborted: false, reason: 'answer', turnId: 't1' })
  await clock.advance(300)
  expect(verbs(ran)).toEqual(['decision', 'decision', 'decision', 'outcome'])
  status.open()
})

test('decision calls in one tick share one status read', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })

  on('tool.call', () => ({ result: {}, text: 'ok' }) as never)

  const { ran } = await startDeck($, on)

  await clock.advance(600)
  ran.length = 0
  for (let call = 0; call < 3; call += 1) {
    await $.tool.call(DECISION_CALL)
  }
  await clock.advance(600)
  expect(verbs(ran)).toEqual(['decisions'])
})

test('a first status read that fails still lets the forks run', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const logged: string[] = []

  on('ui.log', (_engine, e) => {
    logged.push(e.text)

    return { value: undefined }
  })
  on('state.set', { key: 'forkLayer', plugin: 'vistack' }, () => ({ deny: 'state is out' }))

  const { ran } = await startDeck($, on)

  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  await clock.advance(600)
  expect(logged.filter(line => line.includes('fork-status'))).toHaveLength(1)
  expect(verbs(ran)).toContain('decision')
})

test('forks wait for a script, then for a status read that finished after it, and again after a new script', async () => {
  const fork = { at: 1, kind: 'decide-turn', text: 'go', turnId: 't1' } as const

  clearQueue()
  enqueue({ kind: 'script' })
  enqueue(fork)
  noteFinished('fork-status')
  expect(nextJob(forkChain)).toBeUndefined()
  noteFinished('script')
  expect(nextJob(forkChain)).toBeUndefined()
  noteFinished('fork-status')
  enqueue({ kind: 'fork-status' })
  expect(nextJob(forkChain)).toEqual(fork)
  enqueue(fork)
  enqueue({ kind: 'script' })
  expect(nextJob(forkChain)).toBeUndefined()
})

test('a prompt whose forks each outlast a tick reads the decision history once', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000 })
  const forks: ReturnType<typeof gate>[] = []

  const { ran, reads } = await startDeck($, on, {
    files: { [HISTORY_PATH]: '' },
    heldUntil: {
      get decision() {
        const fork = gate()

        forks.push(fork)

        return fork.isOpen
      },
    },
  })

  await clock.advance(600)
  reads.length = 0
  await $.turn.start({ text: 'fix the failing upload test', turnId: 't1' })
  for (let round = 0; round < 3; round += 1) {
    await clock.advance(600)
    forks[round]?.open()
  }
  await clock.advance(600)
  expect([verbs(ran).filter(verb => verb === 'decision').length, reads.filter(path => path === HISTORY_PATH).length]).toEqual([3, 1])
})
