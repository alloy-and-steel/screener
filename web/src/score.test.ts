import { describe, expect, it } from 'vitest'
import { azqatoVerdict, passCount, passesAll, lynchVerdict, secondVerdict, wealthmaticaVerdict } from './score'
import { MESSAGES } from './messages'
import type { Row, Wealthmatica } from './types'

const EN = MESSAGES.en
const ZH = MESSAGES['zh-TW']

const az = (tier: 'a' | 'c') => ({ score: 50, tier, passes: 0, total: 6, parts: {}, pctiles: {} }) as unknown as Row['azqato']

const check = (value: number | null, pass: boolean | null) => ({ value, pass })

// A bank-like row: both margins N/A, 4 of the 5 that apply pass (4 needed).
const WM: Wealthmatica = {
  checks: {
    revGrowth: check(18.2, true),
    revAccel: check(-3.1, false),
    fcf: check(12.0, true),
    fcfSbc: check(8.0, true),
    grossMargin: check(null, null),
    opMargin: check(null, null),
    eps: check(4.2, true),
  },
  passed: 4,
  applicable: 5,
  pass: true,
}

const ALL3 = { azqato: az('a'), Lynch_Lynch_Status: 'Buy', Graham_Graham_Status: 'Buy' }

describe('wealthmaticaVerdict', () => {
  it('passes on the backend verdict and shows the count over the checks that apply', () => {
    const v = wealthmaticaVerdict({ Ticker: 'X', wealthmatica: WM } as Row, EN)
    expect(v.pass).toBe(true)
    expect(v.label).toBe('Pass')
    expect(v.detail).toBe('4/5')
    expect(v.drivers.map((d) => d.label)).toEqual([
      'Revenue growth',
      'Growth vs prior year',
      'FCF margin',
      'FCF margin after stock pay',
      'Gross margin',
      'Operating margin',
      'EPS',
    ])
  })

  it('marks an N/A check with a dash, never as a fail', () => {
    const v = wealthmaticaVerdict({ Ticker: 'X', wealthmatica: WM } as Row, EN)
    const gm = v.drivers.find((d) => d.label === 'Gross margin')
    expect(gm).toEqual({ label: 'Gross margin', value: '—', note: '—', failed: false })
    expect(v.drivers.find((d) => d.label === 'Growth vs prior year')).toEqual({
      label: 'Growth vs prior year',
      value: '-3.1 pts',
      note: 'Fail',
      failed: true,
    })
  })

  it('fails on a failing verdict, and is N/A with no verdict or no block', () => {
    expect(wealthmaticaVerdict({ Ticker: 'X', wealthmatica: { ...WM, pass: false } } as Row, EN).label).toBe('Fail')
    for (const r of [{ Ticker: 'X', wealthmatica: { ...WM, pass: null } }, { Ticker: 'X' }] as Row[]) {
      const v = wealthmaticaVerdict(r, EN)
      expect([v.label, v.pass]).toEqual(['N/A', false])
    }
  })
})

describe('azqatoVerdict', () => {
  it('gives each metric its percentile, never 0 or 100, and a dash when it was not ranked', () => {
    const row = { Ticker: 'X', azqato: { ...az('a'), revTTM: 366.3, revFwd: 5, epsTTM: null, epsFwd: -80, pctiles: { revTTM: 0.9991, revFwd: 0.5, epsFwd: 0.0003 } } } as unknown as Row
    const note = Object.fromEntries(azqatoVerdict(row, EN).drivers.map((d) => [d.label, d.note]))
    expect(note['Revenue growth, trailing']).toBe('99')
    expect(note['Revenue growth, forward']).toBe('50')
    expect(note['EPS growth, trailing']).toBe('—')
    expect(note['EPS growth, forward']).toBe('1')
  })
})

describe('in Chinese', () => {
  it('translates the grade and the drivers, not the verdict', () => {
    const r = { Ticker: 'X', wealthmatica: WM, Lynch_Lynch_Status: 'Strong Buy' } as Row
    expect([wealthmaticaVerdict(r, ZH).label, wealthmaticaVerdict(r, ZH).detail]).toEqual(['通過', '4/5'])
    expect(lynchVerdict(r, ZH).label).toBe('強力買進')
    expect(lynchVerdict(r, ZH).tagline).toBe('相對成長性便宜')
    expect(wealthmaticaVerdict(r, ZH).drivers[0]).toEqual({ label: '營收成長', value: '+18.2%', note: '通過', failed: false })
    expect(passCount(r)).toBe(2)
  })

  it('says N/A in Chinese, still without a count when the checklist could not judge', () => {
    const r = { Ticker: 'X', wealthmatica: { ...WM, pass: null } } as Row
    expect([wealthmaticaVerdict(r, ZH).label, wealthmaticaVerdict(r, ZH).detail]).toEqual(['不適用', null])
    expect(secondVerdict('Graham', r, ZH)).toEqual({ name: '防禦性檢查', label: '不適用' })
    expect(secondVerdict('Graham', { ...r, DefensiveLabel: 'Fail', DefensiveScore: 3 }, EN)).toEqual({ name: 'Defensive checks', label: 'Fail 3/8' })
  })
})

describe('the four-system gate', () => {
  it('needs all four for "passes all"', () => {
    const four = { Ticker: 'X', ...ALL3, wealthmatica: WM } as Row
    const three = { Ticker: 'Y', ...ALL3, wealthmatica: { ...WM, pass: false } } as Row
    expect([passesAll(four), passCount(four)]).toEqual([true, 4])
    expect([passesAll(three), passCount(three)]).toEqual([false, 3])
  })
})
