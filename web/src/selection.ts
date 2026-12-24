// When the screener first picked a stock at each pass level (exactly 1, 2, 3
// or all 4 screens) and what it cost then. The history itself is kept by
// selections.py on the data branch and arrives on each row as `picks4`; this
// only shapes it for display.

import type { Lang } from './i18n'
import type { PickLevel, Row } from './types'

export interface PickView {
  level: PickLevel
  date: string
  price: number | null
  change: number | null // percent move from `price` to today's price
}

export function changeSince(entry: number | null | undefined, now: number | null | undefined): number | null {
  if (typeof entry !== 'number' || typeof now !== 'number' || !(entry > 0) || !Number.isFinite(now)) return null
  return ((now - entry) / entry) * 100
}

// Runs are stamped in UTC; the UTC day is the screen's own calendar.
export function entryDate(at: string, now: Date, lang: Lang): string {
  const d = new Date(at)
  const sameYear = d.getUTCFullYear() === now.getUTCFullYear()
  return d.toLocaleDateString(lang === 'en' ? 'en-US' : lang, { month: 'short', day: 'numeric', ...(sameYear ? {} : { year: 'numeric' }), timeZone: 'UTC' })
}

export const LEVELS: PickLevel[] = [4, 3, 2, 1]

// Every level this stock has been picked at, highest first.
export function pickViews(row: Row, now: Date, lang: Lang): PickView[] {
  return LEVELS.flatMap((level) => pickAt(row, level, now, lang) ?? [])
}

// The pick at exactly `level` screens: the list shows the one for the number of
// screens a stock clears today, so its date matches the verdicts beside it.
export function pickAt(row: Row, level: number, now: Date, lang: Lang): PickView | null {
  const l = LEVELS.find((x) => x === level)
  const mark = l && row.picks4?.[`${l}`]
  return mark ? { level: l, date: entryDate(mark.at, now, lang), price: mark.price, change: changeSince(mark.price, row.Price) } : null
}
