const CRON_HORIZON_MS = 366 * 24 * 3_600_000

// minute, hour, day of month, month, day of week (7 is Sunday too).
const CRON_FIELDS: readonly (readonly [number, number])[] = [
  [0, 59],
  [0, 23],
  [1, 31],
  [1, 12],
  [0, 7],
]

const cronField = (field: string, low: number, high: number): Set<number> | null => {
  const values = new Set<number>()

  for (const part of field.split(',')) {
    const [range = '', stepText] = part.split('/')
    const step = stepText === undefined ? 1 : Number(stepText)
    const [first = '', last] = range.split('-')
    const from = range === '*' ? low : Number(first)
    const isOpenEnded = range === '*' || (last === undefined && stepText !== undefined)
    const to = isOpenEnded ? high : last === undefined ? from : Number(last)

    if (first === '' || !Number.isInteger(step) || step < 1 || !Number.isInteger(from) || !Number.isInteger(to) || from < low || to > high || from > to) {
      return null
    }
    for (let value = from; value <= to; value += step) {
      values.add(value)
    }
  }

  return values
}

// The first minute at or after `from` that a 5-field cron expression matches, in local time.
export const nextCronAt = (expression: string, from: number): number | undefined => {
  const fields = expression.trim().split(/\s+/)

  if (fields.length !== CRON_FIELDS.length) {
    return undefined
  }

  const sets = fields.map((field, index) => cronField(field, CRON_FIELDS[index]?.[0] ?? 0, CRON_FIELDS[index]?.[1] ?? 0))
  const [minutes = null, hours = null, days = null, months = null, weekdays = null] = sets

  if (minutes === null || hours === null || days === null || months === null || weekdays === null) {
    return undefined
  }
  if (weekdays.has(7)) {
    weekdays.add(0)
  }

  const isDayOpen = fields[2] === '*'
  const isWeekdayOpen = fields[4] === '*'
  const at = new Date(from)

  at.setSeconds(0, 0)
  if (at.getTime() < from) {
    at.setMinutes(at.getMinutes() + 1)
  }
  while (at.getTime() - from <= CRON_HORIZON_MS) {
    const dayHit = days.has(at.getDate())
    const weekdayHit = weekdays.has(at.getDay())
    // Cron's rule: with both day fields restricted, either one matching is enough.
    const isDay = isDayOpen || isWeekdayOpen ? dayHit && weekdayHit : dayHit || weekdayHit

    if (!months.has(at.getMonth() + 1)) {
      at.setMonth(at.getMonth() + 1, 1)
      at.setHours(0, 0)
    } else if (!isDay) {
      at.setDate(at.getDate() + 1)
      at.setHours(0, 0)
    } else if (!hours.has(at.getHours())) {
      at.setHours(at.getHours() + 1, 0)
    } else if (!minutes.has(at.getMinutes())) {
      at.setMinutes(at.getMinutes() + 1)
    } else {
      return at.getTime()
    }
  }

  return undefined
}
