import { DEFAULT_ROSTER } from '../lib/jev'
import { effectiveRealm, isInRealm } from '../lib/realm'

import type { PluginOptions } from 'claude-code'
import type { Roster } from '../lib/jev'
import type { Launcher } from '../lib/launch'
import type { RealmSource } from '../lib/realm'

// The plugin's options from pluginConfigs.
type Config = {
  realm: string
  jevMode: string
  isAutoOpen: boolean
  launcher: Launcher
  vistackRoot: string
}

// Module state the engine files share, one object because an importer cannot assign an imported
// `let`. Rebuilt by register and session.start on every load.
export const session: {
  config: Config
  currentTurnId: string | undefined
  cwd: string
  deckRealm: string
  deckVersion: string
  home: string | undefined
  // Set once an end report reaches the deck through prompt.submit or a notification row. The
  // transcript scan never sets it: reports delivered into a running turn are missing there.
  isFeedLive: boolean
  // `e.isInteractive` at session.start: a headless session never arms the review watch.
  isInteractive: boolean
  // A /loop the deck ran or the person typed, claimed by the next turn; when that turn ends, its
  // args become the recipe of the row the loop made.
  pendingLoop: { args: string; at: number; turnId?: string } | null
  remote: string | null
  roster: Roster
  script: string | null
  sessionId: string
} = {
  config: { isAutoOpen: true, jevMode: 'suggest', launcher: 'auto', realm: '', vistackRoot: '' },
  currentTurnId: undefined,
  cwd: '',
  deckRealm: '',
  deckVersion: '',
  home: undefined,
  isFeedLive: false,
  isInteractive: false,
  pendingLoop: null,
  remote: null,
  roster: DEFAULT_ROSTER,
  script: null,
  sessionId: '',
}

export const LAUNCHERS: readonly Launcher[] = ['auto', 'tmux', 'ghostty', 'iterm', 'terminal']

const optionText = (value: unknown, fallback: string): string => (typeof value === 'string' ? value : fallback)

export const configOf = (options: PluginOptions): Config => {
  const launcherOption = optionText(options.lazygitLauncher, 'auto')

  return {
    isAutoOpen: options.autoOpen !== false,
    jevMode: optionText(options.jevMode, 'suggest'),
    launcher: LAUNCHERS.find(one => one === launcherOption) ?? 'auto',
    realm: optionText(options.realm, '').trim(),
    vistackRoot: optionText(options.vistackRoot, '').trim(),
  }
}

export const realmNow = (): { realm: string; source: RealmSource } => effectiveRealm(session.deckRealm, session.config.realm)

export const isGitAllowed = (): boolean => {
  const { realm } = realmNow()

  return realm !== '' && isInRealm(session.remote, realm)
}
