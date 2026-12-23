import { describe, expect, mock, test } from 'claude-code/testing'

import { historyPicksOf } from '../hooks/lib/history'
import { DEFAULT_ROSTER } from '../hooks/lib/jev'
import { recordTurn, startTool } from '../hooks/lib/ledger'
import { HISTORY_PATH, pane, startDeck } from './support/session'

import type { DeckPick, DeckTool } from '../types'

const MEBIBYTE = 1024 * 1024

const row = (id: string, timestamp: string, source: string): string =>
  JSON.stringify({
    context: { metadata: { source }, task: { request: `ask ${id}` } },
    decision: { action: 'ready', backend: 'deterministic', confidence: 0.9, decision_id: id, decision_type: 'grooming', outputs: {} },
    kind: 'decision',
    timestamp,
  })

describe('decision history', () => {
  test('a row from before the session or from the deck is passed over', async () => {
    const history = [row('old', '2026-11-03T09:00:00Z', 'cli'), row('own', '2026-11-03T11:00:00Z', 'main-turn'), row('kept', '2026-11-03T11:00:00Z', 'cli')].join('\n')

    expect(historyPicksOf(history, Date.parse('2026-11-03T10:00:00Z'), DEFAULT_ROSTER, []).map(pick => pick.decisionId)).toEqual(['kept'])
  })

  test('a row stamped only by its decision, and an unreadable twin of a later row, still count', async () => {
    const stamped = { decision: { action: 'ready', confidence: 0.9, created_at: '2026-11-03T11:00:00Z', decision_id: 'd1', decision_type: 'grooming' }, kind: 'decision' }
    const broken = { decision: { created_at: '2026-11-03T11:00:00Z', decision_id: 'd1', decision_type: 'grooming' }, kind: 'decision' }
    const picks = historyPicksOf([JSON.stringify(broken), JSON.stringify(stamped)].join('\n'), 0, DEFAULT_ROSTER, [])

    expect(picks.map(pick => pick.decisionId)).toEqual(['d1'])
  })

  test('a file past the read limit says so on the Decisions tab, and a missing one does not', async ($, on) => {
    const clock = mock.clock(on, { now: 1_000 })
    const sizes: Record<string, number> = { [HISTORY_PATH]: 5 * MEBIBYTE }

    await startDeck($, on, { sizes })
    await clock.advance(300)

    const ui = await $.ui.mount(pane())

    await ui.press({ key: 'tab-decisions' })
    expect(await ui.find({ text: /history too large: 5\.0 MiB/ })).toBeDefined()
    delete sizes[HISTORY_PATH]
    await ui.press({ key: 'fork-refresh' })
    await clock.advance(300)
    expect(await ui.find({ text: /history too large/ })).toBeUndefined()
    await ui.press({ key: 'tab-board' })
    await ui.unmount()
  })
})

const tool = (name: string, detail: string): DeckTool => ({ detail, id: `t-${name}`, startedAt: 0, status: 'running', tool: name })

describe('what the deck keeps of long text', () => {
  test('a pasted prompt keeps its first 4000 characters', async () => {
    const [turn] = recordTurn([], { startedAt: 0, text: `new task: ${'x'.repeat(50_000)}`, turnId: 't1' })

    expect(turn?.text).toHaveLength(4_000)
    expect(turn?.text.startsWith('new task: x')).toBe(true)
    expect(recordTurn([], { startedAt: 0, text: 'short', turnId: 't1' })[0]?.text).toBe('short')
  })

  test('a tool keeps the first 400 characters of its detail, and a file path whole', async () => {
    const path = `/repo/${'deep/'.repeat(200)}.claude/state/s1.json`

    expect(startTool([], tool('Bash', 'x'.repeat(5_000)))[0]?.detail).toHaveLength(400)
    expect(startTool([], tool('Grep', 'short'))[0]?.detail).toBe('short')
    for (const name of ['Read', 'Edit', 'MultiEdit', 'Write', 'NotebookEdit']) {
      expect(startTool([], tool(name, path))[0]?.detail).toBe(path)
    }
  })

  test('a fork row keeps the same prefix of the prompt it was asked about', async ($, on) => {
    const clock = mock.clock(on, { now: 1_000 })
    const subjects: number[] = []

    on('state.set', { key: 'picks', plugin: 'vistack' }, (_engine, e, next) => {
      subjects.push(...(e.value as readonly DeckPick[]).map(pick => pick.subject.length))

      return next(e)
    })
    await startDeck($, on)
    await clock.advance(300)
    await $.turn.start({ text: 'fix it '.repeat(8_000), turnId: 't1' })
    await clock.advance(300)
    expect([...new Set(subjects)]).toEqual([4_000])
  })
})
