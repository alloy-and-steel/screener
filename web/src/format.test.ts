import { describe, expect, it } from 'vitest'
import { capB, compactUsd, discount, signedPct, usd } from './format'

// Chinese counts in 萬 (1e4), 億 (1e8) and 兆 (1e12), not thousands: $268B is
// 2680億, so a wrong power of ten here misstates a company's size tenfold.
describe('money magnitudes', () => {
  it('keeps the K/M/B/T convention in English', () => {
    expect(capB(4920, 'en')).toBe('$4.92T')
    expect(capB(268, 'en')).toBe('$268B')
    expect(capB(1.23, 'en')).toBe('$1.2B')
    expect(compactUsd(2.0e9, 'en')).toBe('2.00B')
  })

  it('uses 億 and 兆 in Chinese, to three significant digits', () => {
    expect(capB(4920, 'zh-TW')).toBe('$4.92兆')
    expect(capB(268, 'zh-TW')).toBe('$2680億')
    expect(capB(1.23, 'zh-TW')).toBe('$12.3億')
    expect(compactUsd(2.0e9, 'zh-TW')).toBe('20億')
    expect(compactUsd(-1.5e8, 'zh-TW')).toBe('-1.5億')
    expect(compactUsd(12345, 'zh-TW')).toBe('1.23萬')
  })

  it('is a dash, never zero, when the value is missing', () => {
    expect(capB(null, 'zh-TW')).toBe('—')
    expect(compactUsd(undefined, 'zh-TW')).toBe('—')
  })
})

describe('usd', () => {
  it('groups thousands', () => {
    expect(usd(881443.38)).toBe('$881,443.38')
    expect(usd(20.98)).toBe('$20.98')
    expect(usd(null)).toBe('—')
  })
})

// Against a near-zero fair value the discount runs to -19,788%: noise, and wide
// enough to break the column.
describe('discount', () => {
  it('stops counting below -999%', () => {
    expect(discount(41.1)).toBe('41%')
    expect(discount(-20.4)).toBe('-20%')
    expect(discount(-19788.3)).toBe('< -999%')
    expect(discount(null)).toBe('—')
  })
})

describe('signedPct', () => {
  it('drops the sign when the number rounds to zero', () => {
    expect([-0.3, 0.3, 0].map((v) => signedPct(v))).toEqual(['0%', '0%', '0%'])
    expect([-0.04, -0.06, 12].map((v) => signedPct(v, 1))).toEqual(['0.0%', '-0.1%', '+12.0%'])
  })
})
