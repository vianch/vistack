import { describe, expect, test } from 'claude-code/testing'

import { mergeMonitors } from '../hooks/lib/monitor-row'
import { fromCronList, fromRuns } from '../hooks/lib/monitor-sources'

import type { DeckMonitor, DeckRun } from '../types'

const shell: DeckMonitor = { canCancel: false, canStop: true, detail: '', id: 'b1', kind: 'shell', label: 'b1', source: 'tool', startedAt: 0, status: 'running' }

const run = (monitor: string): DeckRun => ({ monitor, root: '/repo/.claude/state', slices: [], slug: 's1' })

describe('reading the same source again', () => {
  test('a finished run monitor keeps the end time it was first seen with', async () => {
    const first = fromRuns([], [run('done')], 10)

    expect(first[0]?.endedAt).toBe(10)
    expect(fromRuns(first, [run('done')], 20)[0]?.endedAt).toBe(10)
    expect(fromRuns(fromRuns(first, [run('done')], 20), [run('done')], 30)[0]?.endedAt).toBe(10)
  })

  test('a run that ends another way, or ends again after a restart, gets a new end time', async () => {
    const stopped = fromRuns([], [run('stopped')], 10)
    const failed = fromRuns(stopped, [run('failed')], 20)[0]
    const again = fromRuns(fromRuns(stopped, [run('active')], 20), [run('stopped')], 30)[0]

    expect([failed?.status, failed?.endedAt]).toEqual(['dead', 20])
    expect([again?.status, again?.endedAt]).toEqual(['stopped', 30])
  })

  test('an identical read hands back the same row objects, and a changed field makes a new one', async () => {
    const runs = fromRuns([], [run('done')], 10)
    const crons = fromCronList([], [{ cron: '0 9 * * *', humanSchedule: 'daily', id: 'c1', prompt: 'check CI' }], 0)

    expect(fromRuns(runs, [run('done')], 20)[0]).toBe(runs[0])
    expect(fromCronList(crons, [{ cron: '0 9 * * *', humanSchedule: 'daily', id: 'c1', prompt: 'check CI' }], 5)[0]).toBe(crons[0])
    expect(mergeMonitors([shell], [{ ...shell, startedAt: 9 }])[0]).toBe(shell)

    const renamed = mergeMonitors([shell], [{ ...shell, label: 'dev server' }])[0]

    expect([renamed === shell, renamed?.label]).toEqual([false, 'dev server'])
  })
})
