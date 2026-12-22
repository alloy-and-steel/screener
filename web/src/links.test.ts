import { describe, expect, it } from 'vitest'
import { analystRatingsUrl } from './links'

describe('analystRatingsUrl', () => {
  it('links a plain ticker to its StockAnalysis forecast page', () => {
    expect(analystRatingsUrl('MU')).toBe('https://stockanalysis.com/stocks/mu/forecast/')
  })
  // The dataset writes share classes Yahoo's way (BRK-B); StockAnalysis uses a dot.
  it('writes a share class with a dot', () => {
    expect(analystRatingsUrl('BRK-B')).toBe('https://stockanalysis.com/stocks/brk.b/forecast/')
  })
})
