// Small pure series the lower tabs chart: cost per step, calls per tool.
import type { DeckStep, DeckTool } from '../../types'

// Cost of each model request of one execution (a main turn, or one agent), oldest first.
export const stepCosts = (steps: readonly DeckStep[], execution: { id: string; kind: 'turn' | 'agent' }): number[] =>
  steps
    .filter(step => (execution.kind === 'agent' ? step.agentId === execution.id : step.agentId === undefined && step.turnId === execution.id))
    .sort((left, right) => left.startedAt - right.startedAt)
    .map(step => step.usd ?? 0)

// Calls per tool name, the busiest first.
export const toolCounts = (tools: readonly DeckTool[]): { tool: string; count: number; errors: number }[] => {
  const names = [...new Set(tools.map(tool => tool.tool))]

  return names
    .map(name => {
      const own = tools.filter(tool => tool.tool === name)

      return { count: own.length, errors: own.filter(tool => tool.status === 'error').length, tool: name }
    })
    .sort((left, right) => right.count - left.count || left.tool.localeCompare(right.tool))
}
