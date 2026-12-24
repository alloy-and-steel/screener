import type { ReactNode } from 'react'
import type { AlphaPicksSummary, AnalystPart, Row } from './types'
import { INDEX_NAMES } from './types'
import Panel from './Panel'
import { DASH, capB, compactUsd, num, pct, signTone, signedPct, usd } from './format'
import { poolNames } from './filters'
import { LEVELS, entryDate, pickAt, pickViews } from './selection'
import { dataNote, sectorLabel } from './dataText'
import { useI18n } from './i18n'
import { MIN_FOR_MEDIAN, fairMedian, fairPrices, priceScale, type FairPrice } from './fairPrice'
import { analystRatingsUrl } from './links'
import { ANALYST_PARTS, firmTargets, ratingName } from './analysts'
import { emulatorStatus, factorGrades, heldView } from './quant'
import { statusLabel } from './messages'
import { TIER_LABEL, azNetCashMc, passCount, plainDetail, secondVerdict, verdicts, type Verdict } from './score'

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section className="mt-9">
      <h2 className="text-[17px] font-semibold">{title}</h2>
      {note ? <p className="mt-0.5 text-[13px] text-muted">{note}</p> : null}
      <div className="mt-2">{children}</div>
    </section>
  )
}

// A label, its value and, where there is one, how that value did.
function Fact({ label, value, note, failed }: { label: ReactNode; value: ReactNode; note?: ReactNode; failed?: boolean }) {
  return (
    <div className="flex items-baseline gap-3 py-1">
      <dt className="min-w-0 flex-1 text-muted">{label}</dt>
      <dd className="tnum text-right">{value}</dd>
      {note !== undefined ? <dd className={`tnum w-14 shrink-0 text-right ${failed ? 'text-down' : 'text-muted'}`}>{note}</dd> : null}
    </div>
  )
}

// One score: name, plain reading and result on a line that opens to its working.
function Score({ name, line, warn, result, detail, strong, children }: { name: string; line: ReactNode; warn?: ReactNode; result: string; detail?: string | null; strong?: boolean; children?: ReactNode }) {
  return (
    <details className="border-t border-line last:border-b">
      <summary className="flex cursor-pointer items-center gap-3 py-3">
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-3">
            <span className="font-medium">{name}</span>
            <span className={`tnum shrink-0 ${strong ? 'font-semibold' : 'text-muted'}`}>
              {result}
              {detail ? <span className="font-normal text-muted"> {detail}</span> : null}
            </span>
          </span>
          <span className="block text-[14px] text-muted">{line}</span>
          {warn ? <span className="block text-[14px] text-warn">{warn}</span> : null}
        </span>
        <svg viewBox="0 0 6 10" className="chevron h-2.5 w-1.5 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
          <path d="m1 1 4 4-4 4" />
        </svg>
      </summary>
      <div className="pb-5 pr-[18px] text-[14px]">{children}</div>
    </details>
  )
}

function ScreenScore({ v, row }: { v: Verdict; row: Row }) {
  const { m } = useI18n()
  const second = secondVerdict(v.system, row, m)
  const az = v.system === 'Azqato' ? row.azqato : undefined
  // The model is relative, so the same stock ranks differently in each index.
  // The tier above, against every screened stock, is the one that counts.
  const pools = INDEX_NAMES.filter((name) => az?.byIndex?.[name]?.score != null)
  return (
    <Score name={v.system} line={v.tagline} result={v.label} detail={plainDetail(v)} strong={v.pass}>
      <p className="mb-2 text-muted">{v.question}</p>
      {az ? <p className="mb-1 text-right text-[12px] text-muted">{m.percentileOf}</p> : null}
      <dl>
        {v.drivers.map((d) => (
          <Fact key={d.label} {...d} />
        ))}
        {second ? <Fact label={second.name} value={second.label} /> : null}
      </dl>
      {pools.length ? (
        <>
          <h3 className="mb-1 mt-4 font-medium">{m.tierInPools}</h3>
          <dl>
            {pools.map((name) => {
              const p = az!.byIndex![name]!
              return <Fact key={name} label={m.poolLabel[name]} value={p.tier ? TIER_LABEL[p.tier] : DASH} note={p.score} />
            })}
          </dl>
        </>
      ) : null}
    </Score>
  )
}

// What each method says the stock is worth, drawn on one scale with today's
// price through all of them, then their median. The four stay visible beside it:
// their spread is a signal.
function FairPriceSection({ row }: { row: Row }) {
  const { m } = useI18n()
  const all = fairPrices(row)
  const med = fairMedian(row)
  const at = priceScale(all, row.Price)
  const today = typeof row.Price === 'number' ? at(row.Price) : null
  const ranged = all.filter((f): f is FairPrice & { range: { low: number; high: number } } => f.range !== null)
  const rows = [
    ...all.map((f) => ({ ...f, name: m.fairMethod[f.method], total: false })),
    { ...med, range: null, name: m.fairMedian, total: true },
  ]
  const cols = 'grid grid-cols-[4.75rem_1fr_7.75rem] items-center gap-x-3 sm:grid-cols-[6rem_1fr_11rem]'
  return (
    <Section title={m.fairPrice}>
      <div className={`${cols} text-[13px] text-muted`} aria-hidden>
        <span className="col-start-2 h-5">
          {today !== null ? (
            <span className="tnum block w-fit whitespace-nowrap" style={{ marginLeft: `${today}%`, transform: `translateX(-${today}%)` }}>
              {m.todayPrice} {usd(row.Price)}
            </span>
          ) : null}
        </span>
      </div>
      <dl>
        {rows.map((f) => (
          <div key={f.name} className={`${cols} h-10 ${f.total ? 'font-semibold' : ''}`}>
            <dt>{f.name}</dt>
            <dd className="relative h-full" aria-hidden>
              <span className="absolute inset-x-0 top-1/2 h-px bg-line" />
              {today !== null ? <span className="absolute inset-y-0 w-px bg-muted" style={{ left: `${today}%` }} /> : null}
              {f.range ? <span className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-muted" style={{ left: `${at(f.range.low)}%`, right: `${100 - at(f.range.high)}%` }} /> : null}
              {f.value !== null ? <span className={`absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 ring-2 ring-bg ${f.total ? 'rotate-45 bg-ink' : 'rounded-full bg-ink'}`} style={{ left: `${at(f.value)}%` }} /> : null}
            </dd>
            <dd className="tnum text-right leading-tight sm:flex sm:justify-end sm:gap-3">
              <span className="block">{usd(f.value)}</span>
              {f.vsPrice !== null ? <span className={`block text-[13px] sm:w-16 sm:text-[15px] ${signTone(f.vsPrice)}`}>{signedPct(f.vsPrice, 0)}</span> : null}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-[13px] text-muted">
        {[m.fairVsToday, med.value === null ? m.fairMedianNeeds(MIN_FOR_MEDIAN) : null, ...ranged.map((f) => m.rangeOf[f.method]?.(usd(f.range.low), usd(f.range.high)))].filter(Boolean).join(m.space)}
      </p>
    </Section>
  )
}

// Every level is listed, so one it has never reached reads as such.
function PicksSection({ row }: { row: Row }) {
  const { m, lang } = useI18n()
  const picks = pickViews(row, new Date(), lang)
  if (!picks.length) return null
  const now = passCount(row)
  return (
    <Section title={m.firstPicked} note={m.firstPickedNote}>
      <dl>
        {LEVELS.map((level) => {
          const e = picks.find((p) => p.level === level)
          return (
            <div key={level} className="grid grid-cols-[1fr_auto_4.5rem] items-baseline gap-3 py-1">
              <dt className={level === now ? 'font-medium' : 'text-muted'}>
                {m.levelLabel(level)}
                {level === now ? m.now : ''}
              </dt>
              <dd className="tnum text-right">{e ? <>{e.date}{m.comma}{usd(e.price)}</> : <span className="text-muted">{m.never}</span>}</dd>
              <dd className={`tnum text-right ${signTone(e?.change)}`}>{e ? signedPct(e.change, 1) : null}</dd>
            </div>
          )
        })}
      </dl>
    </Section>
  )
}

function OverallScore({ row }: { row: Row }) {
  const { m, lang } = useI18n()
  const s = row.scores
  if (row.OverallScore == null && !s) return null
  return (
    <Score name={m.overall} line={m.overallSub} warn={row.Trap_Reasons ? m.researchFlags(dataNote(row.Trap_Reasons, lang)) : undefined} result={num(row.OverallScore, 0)}>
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
        <p className="mt-2 text-muted">
          {m.dcfNote}
          {dataNote(row.DCF_Data_Warning, lang)}
        </p>
      ) : null}
    </Score>
  )
}

function AnalystScore({ row }: { row: Row }) {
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
    <Score
      name={m.analystScore}
      line={scored ? m.analystSub(a.count, usd(a.target), signedPct(a.upsidePct)) : m.analystNoScore}
      result={scored ? String(a.score) : DASH}
    >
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
      <a href={analystRatingsUrl(row.Ticker)} target="_blank" rel="noopener noreferrer" className="mt-1 flex min-h-11 w-fit items-center text-link">
        {m.analystLink}
      </a>
    </Score>
  )
}

// SA-style rating (saquant.py) and the Alpha Picks emulator (alphapicks.py).
function QuantScore({ row, summary }: { row: Row; summary?: AlphaPicksSummary }) {
  const { m, lang } = useI18n()
  const q = row.saQuant
  if (!q) return null
  const now = new Date()
  const day = (iso: string) => entryDate(`${iso.slice(0, 10)}T00:00:00Z`, now, lang)
  const streak = row.alphaPicks?.streak
  const held = heldView(row)
  const st = emulatorStatus(summary)
  return (
    <Score name={m.quant} line={q.rating ? m.quantSub : m.quantNotRated} result={q.rating ? statusLabel(m, q.rating) : DASH}>
      <dl>
        {factorGrades(row).map(({ factor, grade }) => (
          <Fact key={factor} label={m.quantFactor[factor]} value={grade ?? DASH} />
        ))}
        {q.rating ? <Fact label={m.quantScore} value={num(q.score, 0)} /> : null}
      </dl>
      <div className="mt-2 space-y-2 text-muted">
        {q.capped && q.rating ? <p>{m.quantCapped}</p> : null}
        {streak ? <p>{m.quantStreak(statusLabel(m, streak.rating), streak.businessDays, day(streak.since))}</p> : null}
        {held ? (
          <p className="tnum text-ink">
            {m.quantHeld(day(held.at))}{m.comma}{usd(held.price)} <span className={signTone(held.change)}>{signedPct(held.change, 1)}</span>
          </p>
        ) : null}
      </div>
      {st.kind !== 'absent' ? (
        <>
          <h3 className="mb-1 mt-4 font-medium">{m.quantEmulator}</h3>
          <p className="text-muted">
            {st.kind === 'waiting'
              ? m.quantWaiting(st.firstEligibleOn ? day(st.firstEligibleOn) : null, st.streaks, st.streakDays)
              : m.quantRunning(st.picks, st.open, signedPct(st.returnPct, 1), signedPct(st.spyReturnPct, 1))}
            {st.kind === 'running' && st.holdings.length ? `${m.space}${m.quantHolding(st.holdings.join(', '))}` : ''}
            {st.startedAt ? `${m.space}${m.quantSince(day(st.startedAt))}` : ''}
          </p>
        </>
      ) : null}
    </Score>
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
    [m.fund.cash, compactUsd(az?.cash, lang)],
    [m.fund.debt, compactUsd(az?.debt, lang)],
    [m.fund.netCashCap, az ? pct(azNetCashMc(az)) : DASH],
    [m.fund.lynchScore, num(row.Lynch_Lynch_Score)],
    [m.fund.pos52w, num(az?.pos_52w_pct, 0)],
    [m.fund.rsi, num(az?.rsi, 0)],
  ]
  return (
    <Section title={m.fundamentals}>
      <dl>
        {facts.map(([label, value]) => (
          <Fact key={label} label={label} value={value} />
        ))}
      </dl>
    </Section>
  )
}

export default function Scorecard({ row, alphaPicks, onClose }: { row: Row; alphaPicks?: AlphaPicksSummary; onClose: () => void }) {
  const { m, lang } = useI18n()
  const passed = passCount(row)
  const pick = pickAt(row, passed, new Date(), lang)
  const finviz = (
    <a href={`https://finviz.com/quote.ashx?t=${row.Ticker}`} target="_blank" rel="noopener noreferrer" className="-mr-2 flex h-12 items-center px-2 text-link">
      {m.openFinviz}
    </a>
  )
  return (
    <Panel key={row.Ticker} label={m.scorecardAria(row.Ticker)} action={finviz} onClose={onClose}>
      <header>
        <div className="flex items-baseline justify-between gap-4 text-[26px] font-semibold leading-tight">
          <h1>{row.Ticker}</h1>
          {row.Error ? null : <span className="tnum font-normal">{usd(row.Price)}</span>}
        </div>
        <div className="flex items-baseline justify-between gap-4">
          <span className="min-w-0">{row.Name}</span>
          {pick?.change != null ? (
            <span className="tnum shrink-0 text-[14px] text-muted">
              {m.picked(pick.date)} <span className={signTone(pick.change)}>{signedPct(pick.change, 1)}</span>
            </span>
          ) : null}
        </div>
        <p className="mt-1 text-[14px] text-muted">
          {[row.Sector ? sectorLabel(row.Sector, lang) : null, row.Error ? null : m.capLine(capB(row.MarketCap_B, lang)), ...poolNames(row).map((n) => m.poolLabel[n])]
            .filter(Boolean)
            .join(m.comma)}
        </p>
      </header>

      {row.Error ? (
        <p className="mt-9">{m.noScores(row.Ticker, dataNote(String(row.Error), lang))}</p>
      ) : (
        <>
          <Section title={m.passSummary(passed)} note={row.Valuation_Input_Warning ? m.valuationNA(dataNote(row.Valuation_Input_Warning, lang)) : undefined}>
            {verdicts(row, m).map((v) => (
              <ScreenScore key={v.system} v={v} row={row} />
            ))}
          </Section>
          <FairPriceSection row={row} />
          <PicksSection row={row} />
          <Section title={m.otherScores} note={m.otherScoresNote}>
            <OverallScore row={row} />
            <AnalystScore row={row} />
            <QuantScore row={row} summary={alphaPicks} />
          </Section>
          <FundamentalsSection row={row} />
        </>
      )}
    </Panel>
  )
}
