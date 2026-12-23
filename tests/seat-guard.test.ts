import { describe, expect, test } from 'claude-code/testing'

import { guardSpawn, isFable } from '../hooks/lib/seat-guard'

import type { SpawnAsk } from '../hooks/lib/seat-guard'

const FABLE_ID = 'claude-fable-5-1'
const OPUS_ID = 'claude-opus-5-6'

const CASES: readonly { name: string; ask: SpawnAsk; main: string; model: string | undefined }[] = [
  { ask: { subagentType: 'vistack:advisor' }, main: FABLE_ID, model: 'fable', name: 'the advisor seat is named when the main session runs Fable' },
  { ask: { subagentType: 'vistack:advisor' }, main: OPUS_ID, model: undefined, name: 'the advisor seat keeps its own pin under another main model' },
  { ask: { model: 'opus', subagentType: 'vistack:advisor' }, main: FABLE_ID, model: 'opus', name: 'a model named for the advisor seat stays' },
  { ask: { model: 'fable', subagentType: 'vistack:advisor' }, main: OPUS_ID, model: 'fable', name: 'Fable asked for the advisor seat stays' },
  { ask: { model: '', subagentType: 'vistack:advisor' }, main: FABLE_ID, model: 'fable', name: 'an empty model counts as none for the advisor seat' },
  { ask: { model: 'fable', subagentType: 'vistack:implementer' }, main: OPUS_ID, model: undefined, name: 'an own role asked with Fable falls back to its pin' },
  { ask: { subagentType: 'vistack:implementer' }, main: FABLE_ID, model: undefined, name: 'an own role with no model keeps its pin' },
  { ask: { model: 'sonnet', subagentType: 'vistack:implementer' }, main: FABLE_ID, model: 'sonnet', name: 'an own role with another model keeps it' },
  { ask: { model: FABLE_ID, subagentType: 'Explore' }, main: OPUS_ID, model: 'opus', name: 'an outside type asked with Fable runs Opus' },
  { ask: { model: 'Claude-Mythos-1', subagentType: 'Explore' }, main: OPUS_ID, model: 'opus', name: 'the Mythos family counts as Fable, whatever its case' },
  { ask: { subagentType: 'Explore' }, main: FABLE_ID, model: 'opus', name: 'an outside type would inherit Fable, so it runs Opus' },
  { ask: { subagentType: 'Explore' }, main: '', model: 'opus', name: 'an outside type under an unreadable main model runs Opus' },
  { ask: { subagentType: 'Explore' }, main: OPUS_ID, model: undefined, name: 'an outside type inherits a main model that is not Fable' },
  { ask: { model: 'haiku', subagentType: 'Explore' }, main: FABLE_ID, model: 'haiku', name: 'an outside type with another model keeps it' },
]

describe('guardSpawn', () => {
  for (const { ask, main, model, name } of CASES) {
    test(name, async () => {
      const sent = { ...ask, description: 'map it' }
      const guarded = guardSpawn(sent, main)

      expect(guarded.model === '' ? undefined : guarded.model).toBe(model)
      expect([guarded.subagentType, guarded.description]).toEqual([ask.subagentType, 'map it'])
      expect(sent).toEqual({ ...ask, description: 'map it' })
    })
  }

  test('a dropped model leaves no key, so the spawn reads as one that named none', async () => {
    expect('model' in guardSpawn({ model: 'fable', subagentType: 'vistack:reviewer' }, OPUS_ID)).toBe(false)
  })

  test('isFable reads the family from an alias or a full id', async () => {
    expect([isFable('fable'), isFable(FABLE_ID), isFable('mythos'), isFable('opus'), isFable(''), isFable(undefined)]).toEqual([true, true, true, false, false, false])
  })
})
