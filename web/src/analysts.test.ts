import { describe, expect, it } from 'vitest'
import { analystLine, firmTargets, ratingName } from './analysts'
import type { Analysts } from './types'

const mu: Analysts = {
  score: 71,
  parts: { rating: 77, upside: 100, agreement: 0 },
  rating: 1.46,
  count: 45,
  target: 1200,
  low: 361,
  high: 3000,
  upsidePct: 50,
}

describe('ratingName', () => {
  it('names the 1–5 average at Yahoo’s cut points', () => {
    expect([1, 1.5, 1.51, 2.5, 2.51, 3.5, 4.5, 4.6].map(ratingName)).toEqual([
      'Strong Buy', 'Strong Buy', 'Buy', 'Buy', 'Hold', 'Hold', 'Sell', 'Strong Sell',
    ])
    expect(ratingName(null)).toBeNull()
  })
})

describe('analystLine', () => {
  it('carries the score, target and gap', () => {
    expect(analystLine({ Ticker: 'MU', analysts: mu })).toEqual({ score: 71, target: 1200, upsidePct: 50 })
  })
  it('keeps a real zero score, and shows nothing without one', () => {
    expect(analystLine({ Ticker: 'X', analysts: { ...mu, score: 0 } })?.score).toBe(0)
    expect(analystLine({ Ticker: 'X', analysts: { ...mu, score: null } })).toBeNull()
    expect(analystLine({ Ticker: 'OLD' })).toBeNull() // a dataset from before the score
  })
})

describe('firmTargets', () => {
  it('gives the median and the average target, each against today’s price', () => {
    const [median, average] = firmTargets({ Ticker: 'MU', Price: 800, analysts: { ...mu, mean: 1300 } })
    expect(median).toEqual({ kind: 'median', value: 1200, vsPrice: 50 })
    expect(average).toEqual({ kind: 'average', value: 1300, vsPrice: 62.5 })
  })
  it('leaves the average blank in a dataset from before it was collected', () => {
    expect(firmTargets({ Ticker: 'MU', Price: 800, analysts: mu })[1]).toEqual({ kind: 'average', value: null, vsPrice: null })
  })
})
