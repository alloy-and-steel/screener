// The analyst score (analysts.py) shaped for the card line and the scorecard.
// Informational, like Overall: score.ts's pass gate never reads it. The numbers
// are computed in Python; this names the average rating and sets the average
// target beside today's price.

import { changeSince } from './selection'
import type { AnalystPart, Analysts, Row } from './types'

export type AnalystRating = 'Strong Buy' | 'Buy' | 'Hold' | 'Sell' | 'Strong Sell'

// Yahoo's own cut points for the 1 (Strong Buy) .. 5 (Strong Sell) average.
export function ratingName(avg: number | null | undefined): AnalystRating | null {
  if (typeof avg !== 'number' || !Number.isFinite(avg)) return null
  if (avg <= 1.5) return 'Strong Buy'
  if (avg <= 2.5) return 'Buy'
  if (avg <= 3.5) return 'Hold'
  if (avg <= 4.5) return 'Sell'
  return 'Strong Sell'
}

export const ANALYST_PARTS: AnalystPart[] = ['rating', 'upside', 'agreement']

// The one-line summary on a card; null when there is no score to show.
export function analystLine(row: Row): { score: number; target: number | null; upsidePct: number | null } | null {
  const a: Analysts | null | undefined = row.analysts
  if (!a || a.score === null) return null
  return { score: a.score, target: a.target, upsidePct: a.upsidePct }
}

// The firms' 12-month targets as one price, both ways. The median leads (and is
// the one scored): a single far-out target moves the average, not the median.
export interface FirmTarget {
  kind: 'median' | 'average'
  value: number | null
  vsPrice: number | null // percent from today's price to the target
}

export function firmTargets(row: Row): FirmTarget[] {
  const target = (kind: FirmTarget['kind'], v: number | null | undefined): FirmTarget => {
    const value = v ?? null
    return { kind, value, vsPrice: value === null ? null : changeSince(row.Price, value) }
  }
  return [target('median', row.analysts?.target), target('average', row.analysts?.mean)]
}
