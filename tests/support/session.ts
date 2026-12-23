import { mock } from 'claude-code/testing'

import type { On } from 'claude-code'
import type { Engine } from 'claude-code/testing'

export const HISTORY_PATH = '/work/.claude/vistack/decision-history.jsonl'

const FORK_STATUS = JSON.stringify({ ladder: ['deterministic', 'jev'] })

const FORK_ANSWER = JSON.stringify({
  action: 'complex',
  backend: 'deterministic',
  confidence: 0.9,
  decision_id: 'dec_held',
  decision_type: 'tier-selection',
  fork: 'sharp',
  outputs: { slice_like: true, tier: 'complex' },
})

type World = {
  files?: Readonly<Record<string, string>>
  sizes?: Readonly<Record<string, number>>
  stored?: Record<string, unknown>
  heldUntil?: Readonly<Record<string, Promise<void>>>
}

export type Host = { agentLists: number; ran: string[][]; reads: string[] }

export const gate = (): { isOpen: Promise<void>; open: () => void } => {
  let open = (): void => undefined
  const isOpen = new Promise<void>(resolve => {
    open = resolve
  })

  return { isOpen, open }
}

export const pane = (bodyColumns = 64) => ({
  component: 'Pane' as const,
  plugin: 'vistack',
  props: { bodyColumns, isFocused: true, placement: 'dock' as const, scroll: { bodyRows: 120, offset: 0 }, title: 'viStack', view: {} },
  requestId: 'vistack-deck',
  surface: 'terminal' as const,
})

const verbOf = (argv: readonly string[]): string => (argv[0] === 'python3' ? (argv[2] ?? '') : (argv[0] ?? ''))

/** Starts a session whose host answers every call the deck makes, holding each process `world.heldUntil` names by verb. */
export const startDeck = async ($: Engine, on: On, world: World = {}): Promise<Host> => {
  const host: Host = { agentLists: 0, ran: [], reads: [] }
  const isDirectory = (path: string): boolean => Object.keys(world.files ?? {}).concat(Object.keys(world.sizes ?? {})).some(file => file.startsWith(`${path}/`))

  mock.store(on, { deckKeepAwake: 'off', ...world.stored })
  mock.env(on, { HOME: '/home/me' })
  on('ui.panes', () => ({ value: [] }))
  on('ui.open', () => ({ value: { isPlaced: true as const } }))
  on('session.start', (_engine, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'deck' } }))
  on('turn.start', (_engine, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.usage', () => ({ value: { context: { window: 200_000 }, rateLimits: [], startedAt: 1_000 } }))
  on('agent.list', () => {
    host.agentLists += 1

    return { value: [{ description: 'map it', id: 'a1', status: 'running', type: 'Explore' }] as never }
  })
  on('fs.stat', (_engine, e) => {
    const size = world.sizes?.[e.path] ?? world.files?.[e.path]?.length

    if (size !== undefined || e.path.endsWith('/scripts/vistack-decision.py')) {
      return { value: { isLink: false, kind: 'file' as const, mtimeMs: 0, size: size ?? 1 } }
    }

    return isDirectory(e.path) ? { value: { isLink: false, kind: 'dir' as const, mtimeMs: 0, size: 0 } } : { deny: 'ENOENT' }
  })
  on('fs.list', (_engine, e) => {
    const names = Object.keys(world.files ?? {}).filter(file => file.startsWith(`${e.path}/`) && !file.slice(e.path.length + 1).includes('/'))

    return { value: names.map(file => ({ isLink: false, kind: 'file' as const, mtimeMs: 0, name: file.slice(e.path.length + 1), size: 1 })) }
  })
  on('fs.read', (_engine, e) => {
    const text = world.files?.[e.path]

    host.reads.push(e.path)

    return text === undefined ? { deny: 'ENOENT' } : { value: text }
  })
  on('process.run', async (_engine, e) => {
    const verb = verbOf(e.argv)

    host.ran.push([...e.argv])
    await world.heldUntil?.[verb]

    return {
      value: {
        exitCode: 0,
        isStderrTruncated: false,
        isStdoutTruncated: false,
        stderr: '',
        stdout: { decision: FORK_ANSWER, decisions: FORK_STATUS }[verb] ?? '',
      },
    }
  })
  await $.session.start({ cwd: '/work', isInteractive: false, surface: null })

  return host
}
