import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from 'react'
import Header, { Freshness } from './Header'
import FilterBar, { type PassCounts } from './FilterBar'
import StockCard from './StockCard'
import Scorecard from './Scorecard'
import MethodologyDialog from './MethodologyDialog'
import Toasts from './Toasts'
import { filterRows, sortRows, type SortKey } from './filters'
import { passCount, passesAll } from './score'
import { useDataset } from './useDataset'
import { loadPrefs, savePrefs } from './prefs'
import { useI18n } from './i18n'
import type { IndexName } from './types'

// Rows render in pages as the list is scrolled — ~2,000 at once is a
// noticeable stall on a phone, and nobody reads past the first screenful.
const PAGE = 48

const BUTTON = 'press h-11 cursor-pointer rounded-[10px] bg-raise px-5 font-medium'
const GRID = 'grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4'

// The open scorecard lives in the URL hash (#AAPL), so it is linkable and the
// phone's back gesture closes it.
function useHashTicker(): [string | null, (t: string | null) => void] {
  const read = () => decodeURIComponent(window.location.hash.slice(1)).toUpperCase() || null
  const [ticker, setTicker] = useState<string | null>(read)
  const pushed = useRef(false)
  useEffect(() => {
    const onHash = () => {
      const t = read()
      // Closed by the browser's own back gesture: nothing left to pop.
      if (!t) pushed.current = false
      setTicker(t)
    }
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])
  const set = useCallback((t: string | null) => {
    if (t) {
      pushed.current = true
      window.location.hash = encodeURIComponent(t)
    } else if (pushed.current) {
      pushed.current = false
      window.history.back()
    } else {
      // Arrived on a deep link: there is no in-app entry to go back to.
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
      setTicker(null)
    }
  }, [])
  return [ticker, set]
}

export default function App() {
  const { load, reload, pending, applyPending, dismissPending, check, checking, lastChecked, checkFailed } = useDataset()
  const { m } = useI18n()
  // First visit opens on the pass-all-4 list; after that, the last view.
  const [initial] = useState(loadPrefs)
  const [minPass, setMinPass] = useState(initial.minPass)
  const [pool, setPool] = useState<IndexName | null>(initial.pool)
  const [sort, setSort] = useState<SortKey>(initial.sort)
  useEffect(() => savePrefs({ minPass, pool, sort }), [minPass, pool, sort])
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const [infoOpen, setInfoOpen] = useState(false)
  const [openTicker, setOpenTicker] = useHashTicker()
  const deferredQuery = useDeferredValue(query)

  const rows = load.status === 'ready' ? load.data.rows : []

  // Everything the pass filter chooses between: pool + search applied, pass
  // floor not — so each segment's count is what tapping it would show.
  const candidates = useMemo(() => filterRows(rows, { minPass: 0, pool, query: deferredQuery }), [rows, pool, deferredQuery])
  // Whatever is being searched for, the page is titled by the whole list.
  const title = useMemo(() => {
    const inPool = filterRows(rows, { minPass: 0, pool, query: '' })
    return m.summary(inPool.filter(passesAll).length.toLocaleString('en-US'), inPool.length.toLocaleString('en-US'), pool ? m.poolLabel[pool] : null)
  }, [rows, pool, m])

  const counts = useMemo<PassCounts>(() => {
    const pc = candidates.map((r) => passCount(r))
    const atLeast = (k: number) => pc.filter((n) => n >= k).length
    return { 4: atLeast(4), 3: atLeast(3), 2: atLeast(2), 1: atLeast(1), 0: pc.length }
  }, [candidates])

  const shown = useMemo(
    () => sortRows(filterRows(rows, { minPass, pool, query: deferredQuery }), sort),
    [rows, minPass, pool, deferredQuery, sort],
  )

  useEffect(() => setLimit(PAGE), [minPass, pool, sort, deferredQuery, rows])

  const sentinel = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = sentinel.current
    if (!el) return
    const io = new IntersectionObserver(
      (es) => {
        if (es.some((e) => e.isIntersecting)) setLimit((l) => l + PAGE)
      },
      { rootMargin: '800px' },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [shown.length, limit])

  const openRow = openTicker ? rows.find((r) => r.Ticker.toUpperCase() === openTicker) : undefined

  // Enter in the search box opens an exact ticker match straight away.
  const onSubmit = () => {
    const q = query.trim().toUpperCase()
    const hit = rows.find((r) => r.Ticker.toUpperCase() === q) ?? (shown.length === 1 ? shown[0] : undefined)
    if (hit) setOpenTicker(hit.Ticker)
  }

  const looser = ([3, 2, 1, 0] as const).find((l) => l < minPass && counts[l] > 0)

  const fresh = (
    <Freshness
      generatedAt={load.status === 'ready' ? load.data.generated_at : undefined}
      checking={checking}
      lastChecked={lastChecked}
      checkFailed={checkFailed}
      onCheck={() => void check(true)}
    />
  )

  return (
    <div className="mx-auto max-w-[1400px] px-4 sm:px-6">
      {/* Out of reach while a page is open over it */}
      <div inert={!!openRow || infoOpen}>
        <Header query={query} onQuery={setQuery} onSubmit={onSubmit} onMethodology={() => setInfoOpen(true)} />

        <main className="pb-[calc(4rem+env(safe-area-inset-bottom))]">
        {load.status === 'error' ? (
          <div className="py-8">
            {fresh}
            <p className="mt-4">{m.loadFailed(load.message)}</p>
            <button type="button" onClick={reload} className={`mt-4 ${BUTTON}`}>
              {m.tryAgain}
            </button>
          </div>
        ) : (
          <>
            {load.status === 'ready' ? <h1 className="sr-only">{title}</h1> : null}
            <FilterBar
              minPass={minPass}
              onMinPass={setMinPass}
              counts={load.status === 'ready' ? counts : null}
              pool={pool}
              onPool={setPool}
              sort={sort}
              onSort={setSort}
              fresh={load.status === 'ready' ? fresh : <span className="h-11" />}
            />

            {load.status === 'loading' ? (
              <div className={GRID} aria-hidden>
                {Array.from({ length: 8 }).map((_, i) => (
                  <div key={i} className="h-[190px] rounded-2xl bg-card" />
                ))}
              </div>
            ) : shown.length === 0 ? (
              <div className="py-12">
                <p>{m.noMatch(query.trim())}</p>
                <div className="mt-4 flex flex-wrap gap-3">
                  {query.trim() ? (
                    <button type="button" onClick={() => setQuery('')} className={BUTTON}>
                      {m.clearSearch}
                    </button>
                  ) : null}
                  {looser !== undefined ? (
                    <button type="button" onClick={() => setMinPass(looser)} className={BUTTON}>
                      {m.showLooser(looser, counts[looser])}
                    </button>
                  ) : null}
                </div>
              </div>
            ) : (
              <>
                <ul className={GRID}>
                  {shown.slice(0, limit).map((r) => (
                    <StockCard key={r.Ticker} row={r} sort={sort} onOpen={setOpenTicker} />
                  ))}
                </ul>
                {limit < shown.length ? <div ref={sentinel} className="h-px" aria-hidden /> : null}
                <p className="tnum mt-6 text-[13px] text-muted">{m.footer(shown.length, counts[0])}</p>
              </>
            )}
          </>
        )}
        </main>
      </div>

      {openRow ? <Scorecard row={openRow} alphaPicks={load.status === 'ready' ? load.data.alphaPicks : undefined} onClose={() => setOpenTicker(null)} /> : null}
      {infoOpen ? <MethodologyDialog onClose={() => setInfoOpen(false)} /> : null}
      <Toasts pendingAt={pending?.generated_at} onLoadPending={applyPending} onDismissPending={dismissPending} />
    </div>
  )
}
