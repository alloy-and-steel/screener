// Four INDEPENDENT scoring systems — Azqato, Lynch, Graham, Wealthmatica — each
// with its own suggestion + drivers. No blended/combined number (decoupled on
// purpose). `passCount` only counts how many of the four a name clears.

import type { Azqato, AzqatoTier, Row, WealthmaticaCheckKey } from './types'
import { WEALTHMATICA_CHECKS } from './types'
import { DASH, discount, num, pct, ratio, signedPct, usd } from './format'
import { statusLabel, type Messages } from './messages'

const LYNCH_BUY = new Set(['Strong Buy', 'Buy'])
const GRAHAM_BUY = new Set(['Deep Buy', 'Buy'])

// Azqato tiers are ranks (see types.ts). "Pass" for the four-system gate =
// tier A or better — the top ~20% of the scored universe.
export const TIER_LABEL: Record<AzqatoTier, string> = { sp: 'S+', s: 'S', a: 'A', b: 'B', c: 'C', f: 'F' }
const AZQATO_PASS_TIERS = new Set<AzqatoTier>(['sp', 's', 'a'])

// For unprofitable companies (negative forward P/E) Yahoo's positive PEG is
// misleading, so display our own forward PEG = P/E / EPS growth (negative).
export function azPegDisplay(az: Azqato): number | null {
  if (az.peFwd !== null && az.peFwd <= 0 && az.epsFwd !== null && az.epsFwd > 0) return az.peFwd / az.epsFwd
  return az.pegFwd
}

// Cash/debt ratio; Infinity when there is no debt (rendered as "∞").
export function azCashDebt(az: Azqato): number | null {
  if (az.cash === null || az.debt === null) return null
  if (az.debt > 0) return az.cash / az.debt
  return az.cash > 0 ? Infinity : null
}

// Net cash (cash minus debt) as a percent of market cap. Positive = net cash,
// negative = net debt. Context only, never scored.
export function azNetCashMc(az: Azqato): number | null {
  if (az.cash === null || az.debt === null || az.marketCap === null || az.marketCap <= 0) return null
  return ((az.cash - az.debt) / az.marketCap) * 100
}

// Canonical "not valued / no data" marker. A not-valued name (declining or
// growth-unknown) is shown with this label — a distinct signal from a
// numeric dash, never a real grade. Matches the 'N/A' sentinel the backend
// writes into Lynch_Lynch_Status / Graham_Graham_Status.
export const NA_LABEL = 'N/A'

export interface Driver {
  label: string
  value: string
  note?: string // how the value did: a percentile, or pass/fail
  failed?: boolean
}

export type SystemName = 'Azqato' | 'Lynch' | 'Graham' | 'Wealthmatica'

export interface Verdict {
  system: SystemName
  question: string // what this system answers, plain language
  label: string // the suggestion, e.g. "Buy" / "S+" / "Avoid"
  detail: string | null // the number behind it: score, discount, checks passed
  tagline: string // one-line plain-english read
  pass: boolean // counts toward "passes all 4"
  drivers: Driver[]
}

// The four pass gates, apart from the labels: counting passes for ~2,000
// rows needs no language.
function azqatoPass(row: Row): boolean {
  const tier = row.azqato?.score != null ? row.azqato.tier : null
  return tier != null && AZQATO_PASS_TIERS.has(tier)
}
function lynchPass(row: Row): boolean {
  return LYNCH_BUY.has(row.Lynch_Lynch_Status as string)
}
function grahamPass(row: Row): boolean {
  return GRAHAM_BUY.has(row.Graham_Graham_Status as string)
}
function wealthmaticaPass(row: Row): boolean {
  const wm = row.wealthmatica
  return !!wm && wm.pass === true
}
const PASSES = [azqatoPass, lynchPass, grahamPass, wealthmaticaPass]

// Where a metric ranks among every screened stock, 1-99; a dash when it was not
// ranked (a missing metric, which the model scores as zero).
function percentile(p: number | undefined): string {
  return p === undefined ? DASH : String(Math.min(99, Math.max(1, Math.round(p * 100))))
}

export function azqatoVerdict(row: Row, m: Messages): Verdict {
  const az = row.azqato
  const base = { system: 'Azqato', question: m.question.Azqato } as const
  // `== null` also catches a stale published dataset (pre-tier shape, no
  // score/tier keys) — it renders N/A until the next Screen run, never crashes.
  if (!az || az.score == null || az.tier == null) {
    return { ...base, label: statusLabel(m, NA_LABEL), detail: null, tagline: m.noData, pass: false, drivers: [] }
  }
  return {
    ...base,
    label: TIER_LABEL[az.tier],
    detail: String(az.score),
    tagline: m.tierTagline[az.tier],
    pass: azqatoPass(row),
    drivers: [
      { label: m.az.revTTM, value: pct(az.revTTM), note: percentile(az.pctiles.revTTM) },
      { label: m.az.revFwd, value: pct(az.revFwd), note: percentile(az.pctiles.revFwd) },
      { label: m.az.epsTTM, value: pct(az.epsTTM), note: percentile(az.pctiles.epsTTM) },
      { label: m.az.epsFwd, value: pct(az.epsFwd), note: percentile(az.pctiles.epsFwd) },
      { label: m.az.pegFwd, value: num(azPegDisplay(az)), note: percentile(az.pctiles.pegFwd) },
      { label: m.az.cashDebt, value: ratio(azCashDebt(az)), note: percentile(az.pctiles.cashDebt) },
    ],
  }
}

function discountDetail(v: number | null | undefined): string | null {
  return typeof v === 'number' ? discount(v) : null
}

export function lynchVerdict(row: Row, m: Messages): Verdict {
  const status = (row.Lynch_Lynch_Status as string | null | undefined) ?? null
  return {
    system: 'Lynch',
    question: m.question.Lynch,
    label: statusLabel(m, status ?? NA_LABEL),
    detail: discountDetail(row.Lynch_Lynch_Discount_Pct),
    tagline: m.lynchTagline[status ?? NA_LABEL] ?? m.notValued,
    pass: lynchPass(row),
    drivers: [
      { label: m.lynch.pe, value: num(row.Lynch_PE) },
      { label: m.lynch.peg, value: num(row.Lynch_PEG) },
      { label: m.lynch.buyPrice, value: usd(row.Lynch_Lynch_BuyPrice) },
      { label: m.lynch.discount, value: discount(row.Lynch_Lynch_Discount_Pct) },
    ],
  }
}

export function grahamVerdict(row: Row, m: Messages): Verdict {
  const status = (row.Graham_Graham_Status as string | null | undefined) ?? null
  return {
    system: 'Graham',
    question: m.question.Graham,
    label: statusLabel(m, status ?? NA_LABEL),
    detail: discountDetail(row.Graham_Graham_Discount_Pct),
    tagline: m.grahamTagline[status ?? NA_LABEL] ?? m.notValued,
    pass: grahamPass(row),
    drivers: [
      { label: m.graham.fairValue, value: usd(row.Graham_Graham_FV) },
      { label: m.graham.discount, value: discount(row.Graham_Graham_Discount_Pct) },
    ],
  }
}

function wealthmaticaFormat(k: WealthmaticaCheckKey, v: number | null, m: Messages): string {
  if (v === null) return DASH
  switch (k) {
    case 'revGrowth':
      return signedPct(v, 1)
    case 'revAccel':
    case 'grossMargin':
    case 'opMargin':
      return m.pts(`${v > 0 ? '+' : ''}${v.toFixed(1)}`)
    case 'fcf':
    case 'fcfSbc':
      return pct(v)
    case 'eps':
      return num(v)
  }
}

// Wealthmatica's checklist: the pass/fail (and its thresholds) is computed in
// wealthmatica.py; this only presents it. An N/A check (inputs absent) shows a
// dash — it is not a fail.
export function wealthmaticaVerdict(row: Row, m: Messages): Verdict {
  const wm = row.wealthmatica
  const base = { system: 'Wealthmatica', question: m.question.Wealthmatica } as const
  if (!wm || wm.pass === null || wm.pass === undefined) {
    return { ...base, label: statusLabel(m, NA_LABEL), detail: null, tagline: m.wmTooFew, pass: false, drivers: [] }
  }
  const pass = wealthmaticaPass(row)
  return {
    ...base,
    label: statusLabel(m, pass ? 'Pass' : 'Fail'),
    detail: `${wm.passed}/${wm.applicable}`,
    tagline: pass ? m.wmPass : m.wmFail,
    pass,
    drivers: WEALTHMATICA_CHECKS.map((k) => {
      const c = wm.checks[k]
      const ok = c?.pass ?? null
      return {
        label: m.wm[k],
        value: wealthmaticaFormat(k, c?.value ?? null, m),
        note: ok === null ? DASH : statusLabel(m, ok ? 'Pass' : 'Fail'),
        failed: ok === false,
      }
    }),
  }
}

// Lynch and Graham each give a second verdict beside the one that gates: Lynch a
// PEG price band, Graham the 0-8 defensive balance-sheet checks.
export function secondVerdict(system: SystemName, row: Row, m: Messages): { name: string; label: string } | null {
  if (system === 'Lynch') return { name: m.line.pegBand, label: statusLabel(m, (row.Lynch_Lynch_PEG_Band as string | null) ?? NA_LABEL) }
  if (system === 'Graham') {
    const count = typeof row.DefensiveScore === 'number' ? ` ${row.DefensiveScore}/8` : ''
    return { name: m.line.defensive, label: row.DefensiveLabel ? `${statusLabel(m, row.DefensiveLabel)}${count}` : statusLabel(m, NA_LABEL) }
  }
  return null
}

// Where one line must speak for itself: a bare "41%" beside a grade doesn't say
// what it is a percentage of, while "S+ 100" and "Pass 7/7" do.
export function plainDetail(v: Verdict): string | null {
  return v.system === 'Azqato' || v.system === 'Wealthmatica' ? v.detail : null
}

export function verdicts(row: Row, m: Messages): Verdict[] {
  return [azqatoVerdict(row, m), lynchVerdict(row, m), grahamVerdict(row, m), wealthmaticaVerdict(row, m)]
}

// How many of the four independent systems a name clears.
export function passCount(row: Row): number {
  return PASSES.filter((p) => p(row)).length
}

// "Passes all": a name clears ALL FOUR independent systems.
export function passesAll(row: Row): boolean {
  if (row.Error) return false
  return PASSES.every((p) => p(row))
}
