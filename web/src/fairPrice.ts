import type { Row } from './types'
import { changeSince } from './selection'

// What each method says the stock is worth, side by side, plus their
// median (fairMedian). The four always stay visible next to it: they routinely
// disagree by 2x or more, and that spread is information. Analysts is the median 12-month target of the firms
// covering it, with their lowest-to-highest range. Lynch is the PEGY = 1 value (EPS x (growth + yield))
// that his grade is measured against; Graham the rate-adjusted 1974 formula;
// DCF the screen-grade FCFF/WACC value with its stressed-to-optimistic range.
export type FairMethod = 'Lynch' | 'Graham' | 'DCF' | 'Analysts'

export interface FairPrice {
  method: FairMethod
  value: number | null
  vsPrice: number | null // percent from today's price to the fair price
  range: { low: number; high: number } | null
}

const val = (v: number | null | undefined): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null)

function estimate(method: FairMethod, v: number | null | undefined, price: number | null | undefined, range: FairPrice['range'] = null): FairPrice {
  const value = val(v)
  return { method, value, vsPrice: value === null ? null : changeSince(price, value), range: value === null ? null : range }
}

export function fairPrices(row: Row): FairPrice[] {
  const lo = val(row.DCF_Value_Low)
  const hi = val(row.DCF_Value_High)
  const aLo = val(row.analysts?.low)
  const aHi = val(row.analysts?.high)
  return [
    estimate('Lynch', row.Lynch_FV_GplusD, row.Price),
    estimate('Graham', row.Graham_Graham_FV, row.Price),
    estimate('DCF', row.DCF_Intrinsic_Value, row.Price, lo !== null && hi !== null ? { low: lo, high: hi } : null),
    estimate('Analysts', row.analysts?.target, row.Price, aLo !== null && aHi !== null ? { low: aLo, high: aHi } : null),
  ]
}

// The four as one number. The median, not the average: the highest is typically
// ~2.8x the lowest, so a single far-out method would set an average. Under three
// values there is no middle one (two is an average, one a repeat), so no median.
export const MIN_FOR_MEDIAN = 3

export function fairMedian(row: Row): { value: number | null; count: number; vsPrice: number | null } {
  const vs = fairPrices(row)
    .flatMap((f) => (f.value === null ? [] : [f.value]))
    .sort((a, b) => a - b)
  const count = vs.length
  if (count < MIN_FOR_MEDIAN) return { value: null, count, vsPrice: null }
  const mid = count >> 1
  const value = count % 2 ? vs[mid] : (vs[mid - 1] + vs[mid]) / 2
  return { value, count, vsPrice: changeSince(row.Price, value) }
}

// Places a price on one shared line, as a percent of its length: $0 to the
// largest number drawn, so the gaps between methods are drawn to scale.
export function priceScale(estimates: FairPrice[], price: number | null | undefined): (v: number) => number {
  const drawn = estimates.flatMap((f) => [f.value, f.range?.high ?? null])
  const max = Math.max(...[...drawn, val(price)].filter((v) => v !== null))
  return (v) => (max > 0 ? Math.min(100, Math.max(0, (v / max) * 100)) : 0)
}
