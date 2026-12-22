import { memo } from 'react'
import type { Row } from './types'
import { DASH, TONE, capB, num, pct, signTone, signedPct, usd, type Tone } from './format'
import { azPegDisplay, combinedVerdict, verdicts } from './score'
import { pickViews, type PickView } from './selection'
import { sectorLabel } from './dataText'
import { useI18n } from './i18n'
import { analystLine } from './analysts'

function Stat({ label, value, className = 'text-slate-100' }: { label: string; value: string; className?: string }) {
  return (
    <div className="min-w-0">
      <div className="truncate text-[11px] text-slate-500">{label}</div>
      <div className={`tnum mt-0.5 truncate text-[15px] font-semibold ${className}`}>{value}</div>
    </div>
  )
}

// Where today's price sits in the 52-week range; the lower quarter is azqato's
// favourable-entry band (timing context, not scored).
function RangeStrip({ p }: { p: number | null | undefined }) {
  const { m } = useI18n()
  if (typeof p !== 'number' || !Number.isFinite(p))
    return (
      <div className="text-[11px] text-slate-500">
        {m.wk52} {DASH}
      </div>
    )
  const tone: Tone = p <= 25 ? 'green' : p >= 75 ? 'red' : 'slate'
  const x = Math.max(0, Math.min(100, p))
  return (
    <div className="flex items-center gap-2.5 text-[11px] text-slate-500" title={m.wk52Title}>
      <span className="shrink-0">{m.wk52}</span>
      <span className="relative h-1 flex-1 rounded-full bg-white/[0.07]">
        <span className="absolute inset-y-0 left-0 rounded-full bg-white/[0.12]" style={{ width: `${x}%` }} />
        <span
          className={`absolute top-1/2 size-2.5 -translate-y-1/2 rounded-full ring-2 ring-surface-1 ${TONE[tone].fill}`}
          style={{ left: `calc(${x}% - 5px)` }}
        />
      </span>
      <span className="tnum w-8 shrink-0 text-right text-slate-400">{x.toFixed(0)}%</span>
    </div>
  )
}

function PickLine({ e }: { e: PickView }) {
  const { m } = useI18n()
  return (
    <div className="tnum truncate">
      {m.pickedLine(e.level, e.date, <span className="text-slate-300">{usd(e.price)}</span>)}
      {e.change !== null ? <span className={`ml-1.5 font-medium ${signTone(e.change)}`}>{signedPct(e.change, 1)}</span> : null}
    </div>
  )
}

// Overall is informational (not part of the pass gate), so it is drawn as a
// quiet ring rather than a verdict chip.
function OverallRing({ score }: { score: number | null | undefined }) {
  const { m } = useI18n()
  const has = typeof score === 'number' && Number.isFinite(score)
  const r = 15
  const c = 2 * Math.PI * r
  const frac = has ? Math.max(0, Math.min(100, score)) / 100 : 0
  return (
    <div className="relative grid size-11 shrink-0 place-items-center" title={m.overallTitle}>
      <svg viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
        <circle cx="18" cy="18" r={r} fill="none" strokeWidth="3" className="stroke-white/[0.07]" />
        {has ? (
          <circle
            cx="18"
            cy="18"
            r={r}
            fill="none"
            strokeWidth="3"
            strokeLinecap="round"
            strokeDasharray={`${frac * c} ${c}`}
            className="stroke-sky-400"
          />
        ) : null}
      </svg>
      <span className="tnum text-[12px] font-semibold text-slate-100">{has ? score.toFixed(0) : DASH}</span>
    </div>
  )
}

// `minPass` is the visitor's pass floor: the card shows the picks at the levels
// they filtered on, not the ones they filtered away.
function StockCard({ row, minPass, onOpen }: { row: Row; minPass: number; onOpen: (ticker: string) => void }) {
  const { m, lang } = useI18n()
  const vs = verdicts(row, m)
  const c = combinedVerdict(row)
  const az = row.azqato
  const picks = pickViews(row, minPass, new Date(), lang)
  const an = analystLine(row)

  return (
    <button
      type="button"
      onClick={() => onOpen(row.Ticker)}
      className={`card relative flex w-full flex-col gap-4 overflow-hidden rounded-2xl bg-surface-1 p-4 text-left ring-1 ring-inset transition duration-200 hover:bg-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-400 ${'ring-white/[0.07] hover:ring-white/15'}`}
    >
      {/* Identity + price */}
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <span className="font-mono text-lg font-bold tracking-tight text-slate-50">{row.Ticker}</span>
            <span className="truncate text-xs text-slate-500">{row.Sector ? sectorLabel(row.Sector, lang) : ''}</span>
          </div>
          <div className="tnum mt-0.5 text-[13px] text-slate-400">
            <span className="text-slate-200">{usd(row.Price)}</span>
            <span className="mx-1.5 text-slate-600">·</span>
            {capB(row.MarketCap_B, lang)}
          </div>
        </div>
        <OverallRing score={row.OverallScore} />
      </div>

      {/* The four independent verdicts — 2x2: four abreast leaves no room for "Strong Buy" on a phone */}
      <div className="grid grid-cols-2 gap-1.5">
        {vs.map((v) => {
          const chip = v.pillColors ?? TONE[v.tone]
          return (
            <div
              key={v.system}
              aria-label={m.verdictAria(v.system, v.label, v.pass)}
              className={`flex flex-col items-start gap-1 rounded-xl px-2.5 py-2 ${
                v.pass ? 'bg-emerald-400/[0.07]' : 'bg-white/[0.025]'
              }`}
            >
              <span className="text-[11px] text-slate-500">{v.system}</span>
              <span
                className={`inline-flex h-6 items-center whitespace-nowrap rounded-md px-2 text-[12px] font-semibold ring-1 ring-inset ${chip.bg} ${chip.text} ${chip.ring}`}
              >
                {v.label}
              </span>
            </div>
          )
        })}
      </div>

      {/* Headline statistics */}
      <div className="grid grid-cols-3 gap-x-3 gap-y-2.5">
        <Stat label={m.stat.peg} value={num(row.Lynch_PEG)} />
        <Stat label={m.stat.pegFwd} value={az ? num(azPegDisplay(az)) : DASH} />
        <Stat label={m.stat.epsFwd} value={signedPct(az?.epsFwd)} className={signTone(az?.epsFwd)} />
        <Stat label={m.stat.grahamDisc} value={signedPct(row.Graham_Graham_Discount_Pct)} className={signTone(row.Graham_Graham_Discount_Pct)} />
        <Stat label={m.stat.lynchDisc} value={signedPct(row.Lynch_Lynch_Discount_Pct)} className={signTone(row.Lynch_Lynch_Discount_Pct)} />
        <Stat label={m.stat.divYield} value={pct(row.DivYield_Pct)} />
      </div>

      {picks.length || an ? (
        <div className="-mt-1 space-y-0.5 text-[12px] text-slate-500">
          {an ? (
            <div className="tnum truncate">
              {m.analystCard(an.score, usd(an.target))}
              <span className={`ml-1.5 font-medium ${signTone(an.upsidePct)}`}>{signedPct(an.upsidePct)}</span>
            </div>
          ) : null}
          {picks.map((e) => (
            <PickLine key={e.level} e={e} />
          ))}
        </div>
      ) : null}

      <div className="mt-auto flex items-center gap-4 border-t border-white/[0.05] pt-3">
        <div className="min-w-0 flex-1">
          <RangeStrip p={az?.pos_52w_pct} />
        </div>
        <span className={`tnum shrink-0 text-[11px] font-semibold ${TONE[c.tone].text}`}>{m.screensCount(c.passCount, vs.length)}</span>
      </div>
    </button>
  )
}

export default memo(StockCard)
