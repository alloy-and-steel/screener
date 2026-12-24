import { gap, signTone, usd, usdRound } from './format'
import { MIN_FOR_MEDIAN, fairMedian, fairPrices, priceScale, type FairPrice } from './fairPrice'
import { useI18n } from './i18n'
import type { Row } from './types'

// The stretch between two prices: green where it lies above today's price, red
// where it lies below.
function Stretch({ from, to, today, className }: { from: number; to: number; today: number | null; className: string }) {
  const split = today === null ? to : Math.min(to, Math.max(from, today))
  return (
    <>
      {split > from ? <span className={`absolute bg-down ${className}`} style={{ left: `${from}%`, width: `${split - from}%` }} /> : null}
      {to > split ? <span className={`absolute bg-up ${className}`} style={{ left: `${split}%`, width: `${to - split}%` }} /> : null}
    </>
  )
}

// On a card: where the estimates fall around today's price, and their median.
export function FairStrip({ row }: { row: Row }) {
  const { m } = useI18n()
  const known = fairPrices(row).filter((f): f is FairPrice & { value: number } => f.value !== null)
  if (!known.length || typeof row.Price !== 'number') return null
  const med = fairMedian(row)
  // Medians, not ranges: the card's scale ends at the highest estimate drawn.
  const at = priceScale(known.map((f) => ({ ...f, range: null })), row.Price)
  const today = at(row.Price)
  const spots = known.map((f) => at(f.value))
  return (
    <span className="flex items-center gap-4">
      <span aria-hidden className="relative mx-1 h-5 flex-1">
        <span className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-raise" />
        <Stretch from={Math.min(...spots)} to={Math.max(...spots)} today={today} className="top-1/2 h-1 -translate-y-1/2 opacity-45" />
        {known.map((f, i) => (
          <span key={f.method} className={`absolute top-1/2 size-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full ${f.value >= row.Price! ? 'bg-up' : 'bg-down'}`} style={{ left: `${spots[i]}%` }} />
        ))}
        <span className="absolute inset-y-0 w-[3px] -translate-x-1/2 rounded-full bg-ink ring-2 ring-card" style={{ left: `${today}%` }} />
      </span>
      <span className="tnum flex shrink-0 gap-1.5 text-[13px]">
        <span className="text-muted">{m.fair}</span>
        <span className="font-semibold">{usdRound(med.value)}</span>
        {med.vsPrice !== null ? <span className={`font-semibold ${signTone(med.vsPrice)}`}>{gap(med.vsPrice)}</span> : null}
      </span>
    </span>
  )
}

// On the stock page: the median, then what each method says, every one drawn
// from today's price. The four stay visible beside the median: their spread is
// a signal.
export function FairChart({ row }: { row: Row }) {
  const { m } = useI18n()
  const all = fairPrices(row)
  const med = fairMedian(row)
  const at = priceScale(all, row.Price)
  const today = typeof row.Price === 'number' ? at(row.Price) : null
  const cols = 'grid grid-cols-[4.25rem_1fr_7.25rem] items-center gap-x-3'
  return (
    <div className="rounded-[10px] bg-card px-4 py-4">
      <div className="flex items-baseline gap-2.5">
        <span className="tnum text-[30px] font-bold leading-none">{usdRound(med.value)}</span>
        {med.vsPrice !== null ? <span className={`tnum text-[17px] font-semibold ${signTone(med.vsPrice)}`}>{gap(med.vsPrice)}</span> : null}
        <span className="ml-auto text-right text-[13px] text-muted">{med.value === null ? m.fairMedianNeeds(MIN_FOR_MEDIAN) : m.fairMedianOf(med.count)}</span>
      </div>
      <div className={`${cols} mt-4 text-[12px] text-muted`} aria-hidden>
        <span className="col-start-2 h-5">
          {today !== null ? (
            <span className="tnum block w-fit whitespace-nowrap" style={{ marginLeft: `${today}%`, transform: `translateX(-${today}%)` }}>
              {m.todayPrice} {usd(row.Price)}
            </span>
          ) : null}
        </span>
      </div>
      <dl>
        {all.map((f) => (
          <div key={f.method} className={`${cols} h-10`}>
            <dt className="text-[14px] text-muted">{m.fairMethod[f.method]}</dt>
            <dd className="relative h-full" aria-hidden>
              {f.range ? <span className="absolute top-1/2 h-3 -translate-y-1/2 rounded-[3px] bg-line" style={{ left: `${at(f.range.low)}%`, right: `${100 - at(f.range.high)}%` }} /> : null}
              {f.value !== null && today !== null ? <Stretch from={Math.min(at(f.value), today)} to={Math.max(at(f.value), today)} today={today} className="top-1/2 h-1 -translate-y-1/2" /> : null}
              {today !== null ? <span className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-ink" style={{ left: `${today}%` }} /> : null}
              {f.value !== null ? <span className={`absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-card ${(f.vsPrice ?? 0) < 0 ? 'bg-down' : 'bg-up'}`} style={{ left: `${at(f.value)}%` }} /> : null}
            </dd>
            <dd className="tnum flex justify-end gap-2 text-[14px]">
              <span className="font-semibold">{usdRound(f.value)}</span>
              {f.vsPrice !== null ? <span className={`w-12 text-right ${signTone(f.vsPrice)}`}>{gap(f.vsPrice)}</span> : null}
              {f.range ? <span className="sr-only">{m.rangeSpoken(usdRound(f.range.low), usdRound(f.range.high))}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
      {all.some((f) => f.range) ? <p className="mt-2 text-[12px] text-muted">{m.rangeKey}</p> : null}
    </div>
  )
}
