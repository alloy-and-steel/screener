// The analyst score (analysts.py) shaped for the card line and the scorecard.
// Informational, like Overall: score.ts's pass gate never reads it. The numbers
// are all computed in Python; this only names the average rating.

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
