import { useEffect, useRef, useState } from 'react'
import { ageOf, freshness, nextScreenRun } from './freshness'
import { DASH } from './format'
import { useI18n } from './i18n'
import { useNow, useOnline } from './useDataset'

const DATE_TIME: Intl.DateTimeFormatOptions = { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }

const ICON_BUTTON = 'grid h-11 min-w-11 shrink-0 cursor-pointer place-items-center rounded-lg text-[14px] font-medium text-muted hover:text-ink'

interface HeaderProps {
  query: string
  onQuery: (q: string) => void
  onSubmit: () => void
  onMethodology: () => void
}

// Stays at the top: search is the one control wanted from anywhere in the list.
export default function Header({ query, onQuery, onSubmit, onMethodology }: HeaderProps) {
  const { m, setLang } = useI18n()
  return (
    <header className="sticky top-0 z-30 -mx-4 bg-bg px-4 pt-[env(safe-area-inset-top)] sm:-mx-6 sm:px-6">
      <div className="flex h-15 items-center gap-1">
        <svg viewBox="0 0 24 18" className="mr-2 h-[18px] w-6 shrink-0 text-strong" fill="currentColor" aria-hidden>
          <rect width="24" height="4" rx="2" />
          <rect x="4.5" y="7" width="15" height="4" rx="2" />
          <rect x="9" y="14" width="6" height="4" rx="2" />
        </svg>
        <span className="ticker mr-6 hidden text-[17px] sm:block">Screener3000</span>
        <label className="relative min-w-0 flex-1 sm:max-w-md">
          <svg viewBox="0 0 16 16" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden>
            <circle cx="7" cy="7" r="4.75" />
            <path d="m10.75 10.75 3 3" />
          </svg>
          <input
            type="search"
            enterKeyHint="search"
            value={query}
            onChange={(e) => onQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') onSubmit()
            }}
            placeholder={m.searchPlaceholder}
            aria-label={m.searchLabel}
            autoComplete="off"
            autoCorrect="off"
            spellCheck={false}
            className="h-11 w-full rounded-[10px] bg-card pl-9 pr-3 text-[16px] placeholder:text-muted focus:bg-raise"
          />
        </label>
        <span className="hidden flex-1 sm:block" />
        <button type="button" onClick={onMethodology} aria-label={m.howItWorks} title={m.howItWorks} className={`${ICON_BUTTON} ml-1`}>
          <svg viewBox="0 0 20 20" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
            <circle cx="10" cy="10" r="8" />
            <path d="M7.8 7.7a2.3 2.3 0 1 1 3.4 2c-.8.5-1.2.9-1.2 1.8M10 14.2v.01" />
          </svg>
        </button>
        <button type="button" onClick={() => setLang(m.switchTo.lang)} lang={m.switchTo.lang} aria-label={m.switchTo.aria} title={m.switchTo.aria} className={`${ICON_BUTTON} -mr-2`}>
          {m.switchTo.label}
        </button>
      </div>
    </header>
  )
}

interface FreshnessProps {
  generatedAt?: string
  checking: boolean
  lastChecked: Date | null
  checkFailed: boolean
  onCheck: () => void
}

// The answer to "how old is this?", beside the pass counts. It turns amber once the pipeline
// has missed a week of runs, and says so when the numbers are the service
// worker's offline copy.
export function Freshness({ generatedAt, checking, lastChecked, checkFailed, onCheck }: FreshnessProps) {
  const { m } = useI18n()
  const age = (ms: number) => {
    const a = ageOf(ms)
    return m.age(a.unit, a.n)
  }
  const now = useNow()
  const online = useOnline()
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])
  const f = freshness(generatedAt, now)
  const facts: [string, string, boolean?][] = [
    [m.screened, f ? f.generatedAt.toLocaleString(m.locale, DATE_TIME) : DASH],
    [m.nextScreen, nextScreenRun(now).toLocaleString(m.locale, DATE_TIME)],
    [m.lastChecked, `${checkFailed ? m.checkFailed : ''}${lastChecked ? age(now.getTime() - lastChecked.getTime()) : DASH}`, checkFailed],
  ]

  return (
    <div className="relative w-fit" ref={box}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className={`flex h-11 cursor-pointer items-center gap-1.5 text-[13px] ${f?.stale ? 'text-warn' : 'text-muted'}`}>
        <span>
          {online ? '' : m.offline}
          {f ? m.updated(age(f.ageMs)) : m.dateUnknown}
          {f?.stale ? m.stale : ''}
        </span>
        <svg viewBox="0 0 10 6" className="h-1.5 w-2.5" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
          <path d="m1 1 4 4 4-4" />
        </svg>
      </button>

      {open ? (
        <div className="absolute right-0 z-20 w-80 max-w-[calc(100vw-2rem)] rounded-2xl bg-raise p-4 text-[14px] shadow-2xl shadow-black/60">
          <dl className="space-y-1.5">
            {facts.map(([label, value, bad]) => (
              <div key={label} className="flex justify-between gap-3">
                <dt className="text-muted">{label}</dt>
                <dd className={`tnum text-right ${bad ? 'text-warn' : ''}`}>{value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-[13px] text-muted">
            {f?.stale ? m.staleNote : m.freshNote}
            {online ? '' : m.offlineNote}
          </p>
          <button type="button" onClick={onCheck} disabled={checking || !online} className="-mb-2 mt-1 h-11 text-link disabled:text-muted">
            {checking ? m.checking : m.checkNow}
          </button>
        </div>
      ) : null}
    </div>
  )
}
