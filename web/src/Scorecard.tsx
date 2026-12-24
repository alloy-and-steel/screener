import type { ReactNode } from 'react'
import type { AlphaPicksSummary, AnalystPart, Row } from './types'
import { INDEX_NAMES } from './types'
import Panel from './Panel'
import { DASH, capB, compactUsd, num, pct, signTone, signedPct, usd } from './format'
import { entryDate, pickAt, pickViews } from './selection'
import { dataNote, sectorLabel } from './dataText'
import { useI18n } from './i18n'
import { FairChart } from './FairPrice'
import { OpenTiles } from './Tiles'
import { screenTiles } from './screenTiles'
import { analystRatingsUrl } from './links'
import { ANALYST_PARTS, firmTargets, ratingName } from './analysts'
import { emulatorStatus, factorGrades, heldView } from './quant'
import { statusLabel } from './messages'
import { TIER_LABEL, azNetCashMc, passCount, secondVerdict, verdicts, type Verdict } from './score'

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="mt-8">
      <div className="mb-2.5 flex items-baseline justify-between gap-4">
        <h2 className="text-[17px] font-semibold">{title}</h2>
        {note ? <span className="text-[13px] text-muted">{note}</span> : null}
      </div>
      {children}
    </section>
  )
}

// A label, its value and, where there is one, how that value did.
function Fact({ label, value, note }: { label: ReactNode; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="flex items-center gap-3 py-1.5 text-[14px]">
      <dt className="min-w-0 flex-1 text-muted">{label}</dt>
      <dd className="tnum text-right font-medium">{value}</dd>
      {note !== undefined ? <dd className="tnum min-w-14 shrink-0 text-right text-muted">{note}</dd> : null}
    </div>
  )
}

// The result in words, at the head of an opened tile.
function Reading({ result, line }: { result: ReactNode; line: ReactNode }) {
  return (
    <div className="mb-2">
      <h3 className="text-[17px] font-semibold leading-snug">{result}</h3>
      <p className="text-[14px] text-muted">{line}</p>
    </div>
  )
}

// Full marks from the 78th percentile, none below the 22nd (azqato.py CLAMP_Q).
const rankFill = (rank: number) => (rank >= 78 ? 'bg-up' : rank <= 22 ? 'bg-down' : 'bg-muted')

function RankBar({ rank }: { rank: number | null }) {
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden className="block h-1.5 w-10 overflow-hidden rounded-full bg-raise">
        {rank !== null ? <span className={`block h-full rounded-full ${rankFill(rank)}`} style={{ width: `${rank}%` }} /> : null}
      </span>
      <span className="w-5 text-[12px]">{rank ?? DASH}</span>
    </span>
  )
}

function CheckMark({ ok }: { ok: boolean | null }) {
  const { m } = useI18n()
  if (ok === null) return <span>{DASH}</span>
  return (
    <>
      <span className="sr-only">{statusLabel(m, ok ? 'Pass' : 'Fail')}</span>
      <svg viewBox="0 0 16 16" className={`ml-auto size-4 ${ok ? 'text-up' : 'text-down'}`} fill="none" stroke="currentColor" strokeWidth="2.25" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={ok ? 'm3 8.5 3.5 3.5L13 4.5' : 'm4 4 8 8M12 4l-8 8'} />
      </svg>
    </>
  )
}

function ScreenWorking({ v, row }: { v: Verdict; row: Row }) {
  const { m, lang } = useI18n()
  const second = secondVerdict(v.system, row, m)
  const az = v.system === 'Azqato' ? row.azqato : undefined
  const unvalued = second && row.Valuation_Input_Warning
  // The model is relative, so the same stock ranks differently in each index.
  // The tier above, against every screened stock, is the one that counts.
  const pools = INDEX_NAMES.filter((name) => az?.byIndex?.[name]?.score != null)
  return (
    <>
      <Reading result={v.detail ? `${v.label} ${v.detail}` : v.label} line={unvalued ? m.valuationNA(dataNote(row.Valuation_Input_Warning!, lang)) : v.tagline} />
      <dl>
        {v.drivers.map((d) => (
          <Fact key={d.label} label={d.label} value={d.value} note={d.rank !== undefined ? <RankBar rank={d.rank} /> : d.ok !== undefined ? <CheckMark ok={d.ok} /> : undefined} />
        ))}
        {second ? <Fact label={second.name} value={second.label} /> : null}
      </dl>
      {az && v.drivers.length ? <p className="mt-1 text-right text-[12px] text-muted">{m.percentileOf}</p> : null}
      {pools.length ? (
        <>
          <h4 className="mt-3 text-[14px] font-semibold">{m.tierInPools}</h4>
          <dl>
            {pools.map((name) => {
              const p = az!.byIndex![name]!
              return <Fact key={name} label={m.poolLabel[name]} value={p.tier ? TIER_LABEL[p.tier] : DASH} note={p.score} />
            })}
          </dl>
        </>
      ) : null}
    </>
  )
}

// The first run at each level it has reached, and the move since.
function PicksSection({ row }: { row: Row }) {
  const { m, lang } = useI18n()
  const picks = pickViews(row, new Date(), lang)
  if (!picks.length) return null
  return (
    <Section title={m.firstPicked}>
      <dl className="rounded-[10px] bg-card px-4 py-2.5">
        {picks.map((p) => (
          <div key={p.level} className="tnum grid grid-cols-[1fr_auto_auto_3.75rem] items-baseline gap-3 py-1.5 text-[14px]">
            <dt className="text-muted">{m.levelLabel(p.level)}</dt>
            <dd className="text-muted">{p.date}</dd>
            <dd className="font-medium">{usd(p.price)}</dd>
            <dd className={`text-right font-medium ${signTone(p.change, 1)}`}>{signedPct(p.change, 1)}</dd>
          </div>
        ))}
      </dl>
    </Section>
  )
}

function OverallWorking({ row }: { row: Row }) {
  const { m, lang } = useI18n()
  const s = row.scores
  return (
    <>
      <Reading result={`${m.overall} ${num(row.OverallScore, 0)}`} line={m.overallSub} />
      <dl>
        {(['value', 'quality', 'growth', 'safety'] as const).map((k) => (
          <Fact key={k} label={m.pillars[k]} value={num(s?.[k], 0)} />
        ))}
        <Fact label="Piotroski F" value={typeof row.Piotroski_F === 'number' ? `${row.Piotroski_F}/9` : DASH} />
        <Fact label="Altman Z" value={num(row.Altman_Z)} />
        <Fact label={m.dcfDiscount} value={pct(row.DCF_Discount_Pct)} />
        <Fact label={m.dcfImpliedGrowth} value={pct(row.DCF_Implied_Growth)} />
        <Fact label={m.dcfMethod} value={row.DCF_Method ? dataNote(row.DCF_Method, lang) : DASH} />
      </dl>
      {row.DCF_Data_Warning ? (
        <p className="mt-2 text-[13px] text-muted">
          {m.dcfNote}
          {dataNote(row.DCF_Data_Warning, lang)}
        </p>
      ) : null}
    </>
  )
}

function AnalystWorking({ row }: { row: Row }) {
  const { m } = useI18n()
  const a = row.analysts
  const name = ratingName(a?.rating)
  const scored = a?.score != null
  const detail: Record<AnalystPart, string> = {
    rating: [name ? `${statusLabel(m, name)}${m.comma}${num(a?.rating)}` : DASH, a?.count ? m.analystFirms(a.count) : null].filter(Boolean).join(m.comma),
    upside: a?.target != null ? `${m.analystTarget.median}${m.comma}${signedPct(a.upsidePct)}` : DASH,
    agreement: a?.low != null && a.high != null ? m.analystSpread(usd(a.low), usd(a.high)) : DASH,
  }
  return (
    <>
      <Reading result={`${m.analystScore} ${scored ? a.score : DASH}`} line={scored ? m.analystSub(a.count, usd(a.target), signedPct(a.upsidePct)) : m.analystNoScore} />
      {a ? (
        <dl>
          {firmTargets(row).map((t) => (
            <Fact key={t.kind} label={m.analystTarget[t.kind]} value={usd(t.value)} note={signedPct(t.vsPrice)} />
          ))}
          {ANALYST_PARTS.map((k) => (
            <Fact
              key={k}
              label={
                <>
                  {m.analystPart[k]}
                  <span className="tnum block text-[13px]">{detail[k]}</span>
                </>
              }
              value={num(a.parts[k], 0)}
            />
          ))}
        </dl>
      ) : null}
      <a href={analystRatingsUrl(row.Ticker)} target="_blank" rel="noopener noreferrer" className="mt-1 flex -mb-2 min-h-11 w-fit items-center text-[14px] font-medium text-link">
        {m.analystLink}
      </a>
    </>
  )
}

// SA-style rating (saquant.py) and the Alpha Picks emulator (alphapicks.py).
function QuantWorking({ row, summary }: { row: Row; summary?: AlphaPicksSummary }) {
  const { m, lang } = useI18n()
  const q = row.saQuant
  if (!q) return null
  const now = new Date()
  const day = (iso: string) => entryDate(`${iso.slice(0, 10)}T00:00:00Z`, now, lang)
  const streak = row.alphaPicks?.streak
  const held = heldView(row)
  const st = emulatorStatus(summary)
  return (
    <>
      <Reading result={q.rating ? statusLabel(m, q.rating) : DASH} line={q.rating ? m.quantSub : m.quantNotRated} />
      <dl>
        {factorGrades(row).map(({ factor, grade }) => (
          <Fact key={factor} label={m.quantFactor[factor]} value={grade ?? DASH} />
        ))}
        {q.rating ? <Fact label={m.quantScore} value={num(q.score, 0)} /> : null}
      </dl>
      <div className="mt-2 space-y-2 text-[13px] text-muted empty:hidden">
        {q.capped && q.rating ? <p>{m.quantCapped}</p> : null}
        {streak ? <p>{m.quantStreak(statusLabel(m, streak.rating), streak.businessDays, day(streak.since))}</p> : null}
        {held ? (
          <p className="tnum text-ink">
            {m.quantHeld(day(held.at))}{m.comma}{usd(held.price)} <span className={signTone(held.change, 1)}>{signedPct(held.change, 1)}</span>
          </p>
        ) : null}
      </div>
      {st.kind !== 'absent' ? (
        <>
          <h4 className="mt-3 text-[14px] font-semibold">{m.quantEmulator}</h4>
          <p className="mt-0.5 text-[13px] text-muted">
            {st.kind === 'waiting'
              ? m.quantWaiting(st.firstEligibleOn ? day(st.firstEligibleOn) : null, st.streaks, st.streakDays)
              : m.quantRunning(st.picks, st.open, signedPct(st.returnPct, 1), signedPct(st.spyReturnPct, 1))}
            {st.kind === 'running' && st.holdings.length ? `${m.space}${m.quantHolding(st.holdings.join(', '))}` : ''}
            {st.startedAt ? `${m.space}${m.quantSince(day(st.startedAt))}` : ''}
          </p>
        </>
      ) : null}
    </>
  )
}

// The three scores that gate nothing. Closed until asked for.
function OtherScores({ row, summary }: { row: Row; summary?: AlphaPicksSummary }) {
  const { m } = useI18n()
  const q = row.saQuant
  return (
    <Section title={m.otherScores} note={m.otherScoresNote}>
      <OpenTiles
        tiles={[
          { id: 'overall', name: m.stat.overall, figure: num(row.OverallScore, 0), meter: row.OverallScore ?? null, working: <OverallWorking row={row} /> },
          { id: 'analysts', name: m.stat.analysts, figure: num(row.analysts?.score, 0), meter: row.analysts?.score ?? null, working: <AnalystWorking row={row} /> },
          { id: 'quant', name: m.quant, figure: q?.rating ? statusLabel(m, q.rating) : DASH, meter: q?.rating ? q.score : null, working: <QuantWorking row={row} summary={summary} /> },
        ]}
      />
    </Section>
  )
}

// A 0-100 reading on its own scale, with the band that counts as ordinary.
function Gauge({ label, value, band }: { label: string; value: number | null | undefined; band?: [number, number] }) {
  return (
    <div className="flex items-center gap-3 py-1.5 text-[14px]">
      <dt className="w-24 shrink-0 text-muted">{label}</dt>
      <dd aria-hidden className="relative h-3 flex-1">
        <span className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-raise" />
        {band ? <span className="absolute top-1/2 h-1.5 -translate-y-1/2 bg-band" style={{ left: `${band[0]}%`, right: `${100 - band[1]}%` }} /> : null}
        {value != null ? <span className="absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-ink ring-2 ring-card" style={{ left: `${Math.min(100, Math.max(0, value))}%` }} /> : null}
      </dd>
      <dd className="tnum w-9 text-right font-medium">{num(value, 0)}</dd>
    </div>
  )
}

// The raw inputs behind the scores, so a fair value can be traced back to the
// growth and earnings it came from.
function FundamentalsSection({ row }: { row: Row }) {
  const { m, lang } = useI18n()
  const az = row.azqato
  const facts: [string, string][] = [
    [m.fund.growthUsed, pct(row.Growth_g_Pct)],
    [m.fund.epsTtm, num(row.EPS_TTM)],
    [m.fund.peFwd, num(az?.peFwd)],
    [m.fund.pb, num(row.PB_Ratio)],
    [m.fund.divYield, pct(row.DivYield_Pct)],
    [m.fund.lynchScore, num(row.Lynch_Lynch_Score)],
    [m.fund.cash, compactUsd(az?.cash, lang)],
    [m.fund.debt, compactUsd(az?.debt, lang)],
    [m.fund.netCashCap, az ? pct(azNetCashMc(az)) : DASH],
  ]
  return (
    <Section title={m.fundamentals}>
      <div className="rounded-[10px] bg-card px-4 py-3">
        <dl>
          <Gauge label={m.fund.pos52w} value={az?.pos_52w_pct} />
          <Gauge label={m.fund.rsi} value={az?.rsi} band={[30, 70]} />
        </dl>
        <dl className="mt-3 grid grid-cols-3 gap-x-3 gap-y-4">
          {facts.map(([label, value]) => (
            <div key={label} className="flex min-w-0 flex-col-reverse">
              <dt className="text-[12px] leading-tight text-muted">{label}</dt>
              <dd className="tnum text-[17px] font-semibold">{value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Section>
  )
}

export default function Scorecard({ row, alphaPicks, onClose }: { row: Row; alphaPicks?: AlphaPicksSummary; onClose: () => void }) {
  const { m, lang } = useI18n()
  const passed = passCount(row)
  const pick = pickAt(row, passed, new Date(), lang)
  const vs = verdicts(row, m)
  const finviz = (
    <a href={`https://finviz.com/quote.ashx?t=${row.Ticker}`} target="_blank" rel="noopener noreferrer" className="-mr-2 flex h-12 items-center px-2 font-medium text-muted hover:text-ink">
      {m.openFinviz}
    </a>
  )
  return (
    <Panel key={row.Ticker} label={m.scorecardAria(row.Ticker)} action={finviz} onClose={onClose}>
      <header>
        <div className="flex items-baseline justify-between gap-4 leading-tight">
          <h1 className="ticker text-[34px]">{row.Ticker}</h1>
          {row.Error ? null : <span className="tnum text-[28px] font-medium">{usd(row.Price)}</span>}
        </div>
        <div className="mt-0.5 flex items-baseline justify-between gap-4">
          <span className="min-w-0">{row.Name}</span>
          {pick?.change != null ? (
            <span className="tnum shrink-0 text-[14px] text-muted">
              {m.since(pick.date)} <span className={`ml-0.5 font-semibold ${signTone(pick.change, 1)}`}>{signedPct(pick.change, 1)}</span>
            </span>
          ) : null}
        </div>
        <p className="text-[14px] text-muted">
          {[row.Sector ? sectorLabel(row.Sector, lang) : null, row.Error ? null : capB(row.MarketCap_B, lang)].filter(Boolean).join(m.comma)}
        </p>
        {row.Trap_Reasons ? <p className="text-[14px] text-warn">{m.researchFlags(dataNote(row.Trap_Reasons, lang))}</p> : null}
      </header>

      {row.Error ? (
        <p className="mt-8">{m.noScores(row.Ticker, dataNote(String(row.Error), lang))}</p>
      ) : (
        <>
          <Section title={m.passSummary(passed)} note={m.tapHint}>
            <OpenTiles tiles={screenTiles(vs, m).map((t, i) => ({ ...t, working: <ScreenWorking v={vs[i]} row={row} /> }))} />
          </Section>
          <Section title={m.fairPrice}>
            <FairChart row={row} />
          </Section>
          <OtherScores row={row} summary={alphaPicks} />
          <FundamentalsSection row={row} />
          <PicksSection row={row} />
        </>
      )}
    </Panel>
  )
}
