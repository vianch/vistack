import { atom, read } from 'claude-code'

import { resetAwake } from './engine/awake'
import { renderDeck } from './engine/deck-view'
import { DEFAULTS } from './engine/defaults'
import { takeNotes } from './engine/monitors'
import { onAgentSpawn, onSessionSend } from './engine/on-agent'
import { onCommandRun, onDeckCommand, onLoopTyped, onSessionEnd, onSessionStart } from './engine/on-session'
import { onToolCall } from './engine/on-tool'
import { onTurnComplete, onTurnStart, onTurnStep } from './engine/on-turn'
import { clearQueue } from './engine/queue'
import { resetReviewWatch } from './engine/review-watch'
import { configOf, session } from './engine/session'
import { noteFromTask, taskNotesFrom } from './lib/monitor-ends'

import type { Register } from 'claude-code'

const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const isBandOpen = atom({ plugin: 'vistack', key: 'isBandOpen' } as const, DEFAULTS.isBandOpen)

// Written out here, not imported: `claude plugin validate .` reads a matcher's value in this file only.
const COMMAND = 'deck'
const PANE = 'vistack-deck'

export const register: Register = (on, options) => {
  session.config = configOf(options)
  session.isFeedLive = false
  session.pendingLoop = null
  session.isInteractive = false
  clearQueue()
  resetAwake()
  resetReviewWatch()

  on('session.start', ($, e, next) => onSessionStart($, e, next))

  on('session.end', ($, e, next) => onSessionEnd($, e, next))

  on('command.run', { command: 'loop' }, ($, e, next) => onLoopTyped($, e, next)).catch(($, e, next) => next(e))

  on('command.run', ($, e, next) => onCommandRun($, e, next)).catch(($, e, next) => next(e))

  on('command.run', { command: COMMAND }, ($, e) => onDeckCommand($, e))

  on('turn.start', ($, e, next) => onTurnStart($, e, next))

  on('turn.step', async function* ($, e, next) {
    return yield* onTurnStep($, e, next)
  })

  on('turn.complete', ($, e, next) => onTurnComplete($, e, next))

  on('agent.spawn', ($, e, next) => onAgentSpawn($, e, next))

  on('session.send', ($, e, next) => onSessionSend($, e, next))

  // A background task's end report, delivered while idle or into a running turn.
  on('prompt.submit', async ($, e, next) => {
    if (e.origin.kind === 'task-notification') {
      takeNotes(taskNotesFrom([{ role: 'user', text: e.text }]))
    }

    return next(e)
  }).catch(($, e, next) => next(e))

  // The same report as a notification row draws; the engine's row is drawn unchanged.
  on('ui.render', { component: 'UserMessage', props: { origin: { kind: 'task-notification' } } }, ($, e, next) => {
    const note = e.props.task === undefined ? null : noteFromTask(e.props.task)

    if (note !== null) {
      takeNotes([note])
    }

    return next(e)
  })

  on('tool.call', ($, e, next) => onToolCall($, e, next))

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    if (e.surface !== 'terminal' && e.surface !== 'desktop') {
      const { Text } = $.ui.resolve(e)

      return <Text>Open the deck in the terminal or the desktop app.</Text>
    }

    const { Box, Button, Input, Select, Text } = $.ui.resolve(e)

    return renderDeck($, { Box, Button, Input, Select, Text }, Math.max(24, e.props.bodyColumns - 1), false)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.surface !== 'terminal' && e.surface !== 'desktop') {
      return next(e)
    }

    const prefs = await read($, deckSettings)

    if (prefs.placement !== 'bottom' || e.props.hasSurvey || !(await read($, isBandOpen))) {
      return next(e)
    }

    const { Box, Button, Input, Select, Text } = $.ui.resolve(e)

    return renderDeck($, { Box, Button, Input, Select, Text }, Math.max(24, e.props.bodyColumns), true)
  })
}
