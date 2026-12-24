import { describe, expect, it } from 'vitest'
import { ratingName } from './analysts'

describe('ratingName', () => {
  it('names the 1–5 average at Yahoo’s cut points', () => {
    expect([1, 1.5, 1.51, 2.5, 2.51, 3.5, 4.5, 4.6].map(ratingName)).toEqual([
      'Strong Buy', 'Strong Buy', 'Buy', 'Buy', 'Hold', 'Hold', 'Sell', 'Strong Sell',
    ])
    expect(ratingName(null)).toBeNull()
  })
})
