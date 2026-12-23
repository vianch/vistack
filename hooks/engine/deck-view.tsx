import { atom, read } from 'claude-code'

import { basename, duration, usd } from '../lib/format'
import { modelLabel } from '../lib/pricing'
import { iconsOf, paletteOf } from '../lib/theme'
import { Header } from '../tabs/parts'
import { DEFAULTS } from './defaults'
import { TABS, switchTab } from './pane'
import { refreshAll } from './queue'
import { session } from './session'
import { renderTab } from './tab-view'

import type { EngineInterface as Dollar, RenderElement } from 'claude-code'
import type { Kit, KitElements } from '../tabs/parts'

const deckSettings = atom({ plugin: 'vistack', key: 'settings' } as const, DEFAULTS.deckSettings)
const frame = atom({ plugin: 'vistack', key: 'frame' } as const, DEFAULTS.frame)
const model = atom({ plugin: 'vistack', key: 'model' } as const, DEFAULTS.model)
const tab = atom({ plugin: 'vistack', key: 'tab' } as const, DEFAULTS.tab)
const usage = atom({ plugin: 'vistack', key: 'usage' } as const, DEFAULTS.usage)
const workflow = atom({ plugin: 'vistack', key: 'workflow' } as const, DEFAULTS.workflow)

// Header, tab bar and the active tab: the same deck in the pane and in the band.
export async function renderDeck($: Dollar, elements: KitElements, columns: number, isBand: boolean): Promise<RenderElement> {
  const { Box, Button, Text } = elements
  const prefs = await read($, deckSettings)
  const active = await read($, tab)
  const kit: Kit = {
    ...elements,
    frame: await read($, frame),
    icon: iconsOf(prefs.icons),
    iconSet: prefs.icons,
    isAnimated: prefs.isAnimated,
    theme: paletteOf(prefs.theme),
  }
  const at = await $.clock.now()
  const flow = await read($, workflow)
  const figures = await read($, usage)
  const modelName = await read($, model)
  const body = await renderTab($, kit, active, columns, at)

  return (
    <Box flexDirection="column" width={columns}>
      {Header(
        kit,
        {
          branch: flow?.branch ?? '-',
          cost: usd(figures?.usd),
          model: modelName === '' ? '-' : modelLabel(modelName),
          project: basename(flow?.repoRoot ?? session.cwd) || '-',
          uptime: figures === null ? '-' : duration(at - figures.startedAt),
        },
        columns,
      )}
      <Box flexDirection="row" flexWrap="wrap" columnGap={1}>
        {TABS.map(one => (
          <Button
            key={`tab-${one.id}`}
            // A bare digit in an empty prompt presses a band's digit hotkey, so the band takes none.
            {...(isBand ? {} : { hotkey: one.hotkey })}
            label={`${kit.icon[one.icon]} ${one.label}`}
            {...(one.id === active ? { variant: 'primary' as const } : { plain: true as const })}
            onPress={() => switchTab($, one.id)}
          />
        ))}
        <Button key="refresh" plain hotkey="u" label={`${kit.icon.refresh} refresh`} onPress={() => refreshAll()} />
      </Box>
      <Text color={kit.theme.muted}>{'─'.repeat(columns)}</Text>
      {body}
    </Box>
  )
}
