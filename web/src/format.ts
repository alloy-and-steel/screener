import type { Lang } from './i18n'

export const DASH = '—' // em dash for missing/null values

function isMissing(v: unknown): boolean {
  return v === null || v === undefined || (typeof v === 'number' && Number.isNaN(v))
}

export function num(v: unknown, decimals = 2): string {
  if (isMissing(v)) return DASH
  return typeof v === 'number' ? v.toFixed(decimals) : String(v)
}

export function pct(v: unknown, decimals = 1): string {
  if (isMissing(v)) return DASH
  return typeof v === 'number' ? `${v.toFixed(decimals)}%` : String(v)
}

// Chinese counts in 萬 / 億 / 兆 (1e4 / 1e8 / 1e12); three significant digits
// matches the English forms' precision.
const ZH_COMPACT = new Intl.NumberFormat('zh-TW', { notation: 'compact', maximumSignificantDigits: 3 })

// Compact magnitude (TradingView K/M/B convention; 萬/億/兆 in Chinese) — input
// is a raw dollar value.
export function compactUsd(v: unknown, lang: Lang): string {
  if (isMissing(v) || typeof v !== 'number') return DASH
  if (lang === 'zh-TW') return ZH_COMPACT.format(v)
  const abs = Math.abs(v)
  if (abs >= 1e12) return `${(v / 1e12).toFixed(2)}T`
  if (abs >= 1e9) return `${(v / 1e9).toFixed(2)}B`
  if (abs >= 1e6) return `${(v / 1e6).toFixed(1)}M`
  if (abs >= 1e3) return `${(v / 1e3).toFixed(1)}K`
  return v.toFixed(0)
}

// Signed percent ("+12%"), dash when missing.
export function signedPct(v: number | null | undefined, decimals = 0): string {
  if (isMissing(v) || typeof v !== 'number') return DASH
  const shown = Number(v.toFixed(decimals)) // rounds to -0 or 0: no sign
  return `${shown > 0 ? '+' : ''}${(shown || 0).toFixed(decimals)}%`
}

// Green up, red down, neutral at zero or missing.
export function signTone(v: number | null | undefined): string {
  if (isMissing(v) || typeof v !== 'number' || v === 0) return 'text-ink'
  return v > 0 ? 'text-up' : 'text-down'
}

const USD = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' })

// Share price in dollars.
export function usd(v: unknown): string {
  if (isMissing(v) || typeof v !== 'number') return DASH
  return USD.format(v)
}

// Discount to fair value, whole percent. Past -999% the exact figure only says
// that the fair value is near zero.
export function discount(v: number | null | undefined): string {
  return typeof v === 'number' && v < -999 ? '< -999%' : pct(v, 0)
}

// Market cap given in billions -> "$268B" / "$4.92T" ("$2680億" / "$4.92兆").
export function capB(b: unknown, lang: Lang): string {
  if (isMissing(b) || typeof b !== 'number') return DASH
  if (lang === 'zh-TW') return `$${ZH_COMPACT.format(b * 1e9)}`
  return b >= 1000 ? `$${(b / 1000).toFixed(2)}T` : `$${b.toFixed(b >= 100 ? 0 : 1)}B`
}

// Ratio with an unbounded case: Infinity (cash with zero debt) renders as ∞.
export function ratio(v: number | null | undefined): string {
  if (isMissing(v) || typeof v !== 'number') return DASH
  if (!Number.isFinite(v)) return '∞'
  return `${v.toFixed(2)}x`
}
