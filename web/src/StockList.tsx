import { memo, type ReactNode } from 'react'
import type { Row } from './types'
import { DASH, capB, discount, num, pct, signTone, signedPct, usd } from './format'
import { azPegDisplay, passCount, plainDetail, verdicts, type Verdict } from './score'
import { pickAt, type PickView } from './selection'
import { sectorLabel } from './dataText'
import { SORTS, type SortKey } from './filters'
import { useI18n } from './i18n'
import type { Messages } from './messages'

const SYSTEMS = ['Azqato', 'Lynch', 'Graham', 'Wealthmatica'] as const

// A pass is ink, anything else grey: down a column, the eye picks out the
// passes without a colour for every grade.
const verdictInk = (v: Verdict) => (v.pass ? 'font-medium text-ink' : 'text-muted')

function PassNote({ v }: { v: Verdict }) {
  const { m } = useI18n()
  return v.pass ? <span className="sr-only">{m.alsoPasses}</span> : null
}

function useRowView(row: Row) {
  const { m, lang } = useI18n()
  const vs = verdicts(row, m)
  const passed = passCount(row)
  return { m, lang, vs, passed, pick: pickAt(row, passed, new Date(), lang) }
}

// ── Phones and tablets: two lines of identity, one of verdicts ──────────────

// The number the list is sorted by, when the row doesn't already show it.
function sortedBy(row: Row, sort: SortKey, m: Messages): { label: string; value: string } | null {
  const az = row.azqato
  switch (sort) {
    case 'overall':
      return { label: m.stat.overall, value: num(row.OverallScore, 0) }
    case 'analysts':
      return { label: m.stat.analysts, value: num(row.analysts?.score, 0) }
    case 'graham':
      return { label: m.stat.graham, value: discount(row.Graham_Graham_Discount_Pct) }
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
    case 'best':
    case 'azqato':
    case 'cap':
    case 'ticker':
      return null
  }
}

const StockRow = memo(function StockRow({ row, sort, onOpen }: { row: Row; sort: SortKey; onOpen: (ticker: string) => void }) {
  const { m, lang, vs, pick } = useRowView(row)
  const by = sortedBy(row, sort, m)
  return (
    <li className="stock-row border-b border-line">
      <button type="button" onClick={() => onOpen(row.Ticker)} className="block w-full px-4 py-3 text-left active:bg-fill sm:px-6">
        <span className="flex items-baseline gap-2">
          <span className="text-[17px] font-semibold">{row.Ticker}</span>
          <span className="min-w-0 flex-1 truncate text-muted">{row.Name}</span>
          <span className="tnum text-[17px]">{usd(row.Price)}</span>
        </span>
        <span className="tnum flex items-baseline justify-between gap-3 text-[13px] text-muted">
          <span className="min-w-0 truncate">{[row.Sector ? sectorLabel(row.Sector, lang) : null, capB(row.MarketCap_B, lang)].filter(Boolean).join(m.comma)}</span>
          <span className="shrink-0">
            {by ? (
              <>
                {by.label} <span className="font-medium text-ink">{by.value}</span>
              </>
            ) : pick?.change != null ? (
              <>
                {m.picked(pick.date)} <span className={signTone(pick.change)}>{signedPct(pick.change, 1)}</span>
              </>
            ) : null}
          </span>
        </span>
        <span className="mt-1.5 grid grid-cols-4 gap-2 text-[14px]">
          {vs.map((v) => (
            <span key={v.system} className={`tnum truncate ${verdictInk(v)}`}>
              <span className="sr-only">{v.system}: </span>
              {v.label}
              {plainDetail(v) ? ` ${plainDetail(v)}` : ''}
              <PassNote v={v} />
            </span>
          ))}
        </span>
      </button>
    </li>
  )
})

// ── Wide screens: the same stocks as a table, one figure per column ─────────

interface Column {
  key: string
  head: (m: Messages) => string
  sub?: (m: Messages) => string
  title?: (m: Messages) => string
  sort?: SortKey
  left?: boolean // text; figures align right
  wide?: boolean // only where there is room (xl)
  cell: (row: Row, v: ReturnType<typeof useRowView>) => ReactNode
}

const COLUMNS: Column[] = [
  { key: 'price', head: (m) => m.price, cell: (r) => usd(r.Price) },
  { key: 'cap', head: (m) => m.capShort, sort: 'cap', cell: (r, { lang }) => capB(r.MarketCap_B, lang) },
  { key: 'passed', head: (m) => m.passed, sort: 'best', cell: (_, { passed }) => `${passed}/4` },
  ...SYSTEMS.map((system): Column => ({
    key: system,
    head: () => system,
    sub: (m) => m.sub[system],
    sort: ({ Azqato: 'azqato', Lynch: 'lynch', Graham: 'graham', Wealthmatica: undefined } as const)[system],
    left: true,
    cell: (_, { vs }) => {
      const v = vs.find((x) => x.system === system)!
      return (
        <>
          <span className={verdictInk(v)}>{v.label}</span>
          {v.detail ? <span className="text-muted"> {v.detail}</span> : null}
          <PassNote v={v} />
        </>
      )
    },
  })),
  { key: 'peg', head: (m) => m.stat.peg, sort: 'peg', cell: (r) => num(r.Lynch_PEG) },
  { key: 'pegFwd', head: (m) => m.stat.pegFwd, sort: 'pegFwd', wide: true, cell: (r) => (r.azqato ? num(azPegDisplay(r.azqato)) : DASH) },
  { key: 'epsFwd', head: (m) => m.stat.epsFwd, sort: 'epsFwd', wide: true, cell: (r) => signedPct(r.azqato?.epsFwd) },
  { key: 'yield', head: (m) => m.stat.yield, sort: 'yield', wide: true, cell: (r) => pct(r.DivYield_Pct) },
  { key: 'analysts', head: (m) => m.stat.analysts, sort: 'analysts', cell: (r) => num(r.analysts?.score, 0) },
  { key: 'overall', head: (m) => m.stat.overall, sort: 'overall', cell: (r) => num(r.OverallScore, 0) },
  { key: 'wk52', head: (m) => m.wk52, title: (m) => m.wk52Title, wide: true, cell: (r) => num(r.azqato?.pos_52w_pct, 0) },
  { key: 'pick', head: (m) => m.sincePick, cell: (_, { pick }) => <SincePick pick={pick} /> },
]

function SincePick({ pick }: { pick: PickView | null }) {
  if (!pick || pick.change === null) return DASH
  return (
    <>
      <span className={signTone(pick.change)}>{signedPct(pick.change, 1)}</span>
      <span className="block text-[12px] text-muted">{pick.date}</span>
    </>
  )
}

// The column sorted by shows at every width.
const cellClass = (c: Column, sort: SortKey) => `px-2 first:pl-0 last:pr-0 ${c.left ? 'text-left' : 'text-right'} ${c.wide && c.sort !== sort ? 'hidden xl:table-cell' : ''}`

const TableRow = memo(function TableRow({ row, sort, onOpen }: { row: Row; sort: SortKey; onOpen: (ticker: string) => void }) {
  const view = useRowView(row)
  return (
    <tr onClick={() => onOpen(row.Ticker)} className="cursor-pointer border-b border-line hover:bg-fill">
      <th scope="row" className="py-2 pr-2 text-left font-normal">
        <span className="block w-36 truncate xl:w-52">
          <button type="button" className="text-[15px] font-semibold">
            {row.Ticker}
          </button>
          <span className="text-muted" title={row.Name ?? undefined}> {row.Name}</span>
        </span>
        <span className="block text-[12px] text-muted">{row.Sector ? sectorLabel(row.Sector, view.lang) : ''}</span>
      </th>
      {COLUMNS.map((c) => (
        <td key={c.key} className={`tnum whitespace-nowrap py-2 ${cellClass(c, sort)}`}>
          {c.cell(row, view)}
        </td>
      ))}
    </tr>
  )
})

function HeadCell({ c, sort, onSort }: { c: Column; sort: SortKey; onSort: (s: SortKey) => void }) {
  const { m } = useI18n()
  const on = c.sort === sort
  const dir = c.sort && SORTS[c.sort].dir
  const text = (
    <>
      <span className={on ? 'font-semibold text-ink' : ''}>
        {c.head(m)}
        {on ? <span aria-hidden> {dir === 'asc' ? '↑' : '↓'}</span> : null}
      </span>
      {c.sub ? <span className="block text-[11px]">{c.sub(m)}</span> : null}
    </>
  )
  return (
    <th scope="col" title={c.title?.(m)} aria-sort={on ? (dir === 'asc' ? 'ascending' : 'descending') : undefined} className={`h-12 whitespace-nowrap align-middle font-normal ${cellClass(c, sort)}`}>
      {c.sort ? (
        <button type="button" onClick={() => onSort(c.sort!)} className={`hover:text-ink ${c.left ? 'text-left' : 'text-right'}`}>
          {text}
        </button>
      ) : (
        text
      )}
    </th>
  )
}

interface StockListProps {
  rows: Row[]
  wide: boolean
  sort: SortKey
  onSort: (s: SortKey) => void
  onOpen: (ticker: string) => void
}

export default function StockList({ rows, wide, sort, onSort, onOpen }: StockListProps) {
  const { m } = useI18n()
  if (!wide) {
    return (
      <>
        <div aria-hidden className="sticky top-[env(safe-area-inset-top)] z-20 -mx-4 grid grid-cols-4 gap-2 border-y border-line bg-bg px-4 py-2 text-[12px] text-muted sm:-mx-6 sm:px-6">
          {SYSTEMS.map((s) => (
            <span key={s}>{s}</span>
          ))}
        </div>
        <ul className="-mx-4 sm:-mx-6">
          {rows.map((r) => (
            <StockRow key={r.Ticker} row={r} sort={sort} onOpen={onOpen} />
          ))}
        </ul>
      </>
    )
  }
  return (
    <table className="w-full border-collapse text-[13px]">
      <thead className="sticky top-[60px] z-10 bg-bg text-[12px] text-muted shadow-[0_1px_0_var(--line)]">
        <tr>
          <HeadCell c={{ key: 'ticker', head: () => m.stock, sort: 'ticker', left: true, cell: () => null }} sort={sort} onSort={onSort} />
          {COLUMNS.map((c) => (
            <HeadCell key={c.key} c={c} sort={sort} onSort={onSort} />
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <TableRow key={r.Ticker} row={r} sort={sort} onOpen={onOpen} />
        ))}
      </tbody>
    </table>
  )
}
