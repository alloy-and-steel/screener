import { memo } from 'react'
import type { Row } from './types'
import { DASH, capB, discount, num, pct, signTone, signedPct, usd } from './format'
import { azPegDisplay, passCount, verdicts } from './score'
import { pickAt } from './selection'
import type { SortKey } from './filters'
import { sectorLabel } from './dataText'
import { useI18n } from './i18n'
import type { Lang } from './i18n'
import type { Messages } from './messages'
import { Tiles } from './Tiles'
import { screenTiles } from './screenTiles'
import { FairStrip } from './FairPrice'

// The number the list is sorted by, when the card doesn't already show it.
function sortedBy(row: Row, sort: SortKey, m: Messages, lang: Lang): { label: string; value: string } | null {
  const az = row.azqato
  switch (sort) {
    case 'azqato':
      return { label: m.stat.azqato, value: num(az?.score, 0) }
    case 'overall':
      return { label: m.stat.overall, value: num(row.OverallScore, 0) }
    case 'analysts':
      return { label: m.stat.analysts, value: num(row.analysts?.score, 0) }
    case 'lynch':
      return { label: m.stat.lynch, value: discount(row.Lynch_Lynch_Discount_Pct) }
    case 'peg':
      return { label: m.stat.peg, value: num(row.Lynch_PEG) }
    case 'pegFwd':
      return { label: m.stat.pegFwd, value: az ? num(azPegDisplay(az)) : DASH }
    case 'epsFwd':
      return { label: m.stat.epsFwd, value: signedPct(az?.epsFwd) }
    case 'yield':
      return { label: m.stat.yield, value: pct(row.DivYield_Pct) }
    case 'cap':
      return { label: m.stat.cap, value: capB(row.MarketCap_B, lang) }
    case 'graham': // its tile is the same order on another base
    case 'best':
    case 'ticker':
      return null
  }
}

// One stock: what it is, how the four screens came out, and where fair value
// sits around today's price. Everything else is a tap away.
export default memo(function StockCard({ row, sort, onOpen }: { row: Row; sort: SortKey; onOpen: (ticker: string) => void }) {
  const { m, lang } = useI18n()
  const by = sortedBy(row, sort, m, lang)
  const pick = pickAt(row, passCount(row), new Date(), lang)
  return (
    <li className="stock-card">
      <button type="button" onClick={() => onOpen(row.Ticker)} className="press flex h-full w-full cursor-pointer flex-col gap-3 rounded-2xl bg-card p-4 text-left hover:bg-card-hover">
        <span className="block w-full">
          <span className="flex items-baseline justify-between gap-3">
            <span className="ticker text-[21px] leading-tight">{row.Ticker}</span>
            <span className="tnum text-[19px] font-medium leading-tight">{usd(row.Price)}</span>
          </span>
          <span className="tnum mt-0.5 flex items-baseline justify-between gap-4 text-[13px] text-muted">
            <span className="min-w-0 truncate">{row.Name ?? (row.Sector ? sectorLabel(row.Sector, lang) : '')}</span>
            <span className="shrink-0">
              {by ? (
                <>
                  {by.label} <span className="font-semibold text-ink">{by.value}</span>
                </>
              ) : pick?.change != null ? (
                <>
                  {m.since(pick.date)} <span className={`ml-0.5 font-semibold ${signTone(pick.change, 1)}`}>{signedPct(pick.change, 1)}</span>
                </>
              ) : null}
            </span>
          </span>
        </span>
        <span className="block w-full">
          <Tiles tiles={screenTiles(verdicts(row, m), m)} />
        </span>
        <span className="mt-auto block w-full">
          <FairStrip row={row} />
        </span>
      </button>
    </li>
  )
})
