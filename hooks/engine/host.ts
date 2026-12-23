import { session } from './session'

import type { EngineInterface as Dollar } from 'claude-code'

export const PROCESS_TIMEOUT_MS = 8000

export async function exists($: Dollar, path: string): Promise<boolean> {
  try {
    await $.fs.stat(path)

    return true
  } catch {
    return false
  }
}

export async function readText($: Dollar, path: string): Promise<string | null> {
  try {
    return await $.fs.read(path)
  } catch {
    return null
  }
}

export async function fileSize($: Dollar, path: string): Promise<number> {
  return (await $.fs.stat(path).catch(() => null))?.size ?? 0
}

export async function listDir($: Dollar, path: string) {
  try {
    return await $.fs.list(path)
  } catch {
    return []
  }
}

export function pluginRoots($: Dollar): string[] {
  return [session.config.vistackRoot, $.plugin.root, session.home === undefined ? '' : `${session.home}/.claude/plugins/marketplaces/vistack`].filter(one => one !== '')
}

export const firstLine = (stderr: string, fallback: string): string => stderr.trim().split('\n')[0] || fallback

// For work the queue must not wait on: a permission dialog, or a command held until the session is idle.
export function detach($: Dollar, kind: string, work: Promise<void>): void {
  void work.catch((error: unknown) => $.ui.log(`vistack-deck ${kind}: ${String(error)}`, { to: 'debug' }))
}
