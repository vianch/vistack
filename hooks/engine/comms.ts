import { atom, update } from 'claude-code'

import { recordComm } from '../lib/org'
import { normalizeRemote } from '../lib/realm'
import { DEFAULTS } from './defaults'
import { enqueue } from './queue'
import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'
import type { ReviewPost } from '../lib/org'
import type { DeckActivity, DeckComm } from '../../types'

const activity = atom({ plugin: 'vistack', key: 'activity' } as const, DEFAULTS.activity)
const comms = atom({ plugin: 'vistack', key: 'comms' } as const, DEFAULTS.comms)

const COMM_TEXT_CAP = 200
let commCount = 0

export const tail = (text: string): string => text.trim().replace(/\s+/g, ' ').slice(-COMM_TEXT_CAP)

export async function addComm($: Dollar, comm: Omit<DeckComm, 'id' | 'at'> & { at?: number }): Promise<void> {
  const at = comm.at ?? (await $.clock.now())

  commCount += 1
  await update($, comms, list => recordComm(list, { ...comm, at, id: `${at}-${commCount}` }))
}

export async function setActivity($: Dollar, key: string, value: DeckActivity | null): Promise<void> {
  await update($, activity, map =>
    value === null ? Object.fromEntries(Object.entries(map).filter(([name]) => name !== key)) : { ...map, [key]: value },
  )
}

export async function noteReview($: Dollar, post: ReviewPost, from: string): Promise<void> {
  const origin = session.remote === null ? null : normalizeRemote(session.remote)
  const repo = post.repo === '' ? (origin?.split('/').slice(1).join('/') ?? 'this repo') : post.repo
  const target = post.number === null ? `${repo} (current branch PR)` : `${repo}#${post.number}`

  await addComm($, { from, kind: 'action', text: '💬 review posted', to: target })
  $.ui.toast(`💬 review comment posted on ${target}`)
  enqueue({ kind: 'prs' })
}
