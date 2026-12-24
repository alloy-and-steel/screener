import { useEffect, useRef, useState } from 'react'
import { ageOf, freshness, nextScreenRun } from './freshness'
import { DASH } from './format'
import { useI18n } from './i18n'
import { useNow, useOnline } from './useDataset'

const DATE_TIME: Intl.DateTimeFormatOptions = { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }

export default function Header({ onMethodology }: { onMethodology: () => void }) {
  const { m, setLang } = useI18n()
  return (
    <header className="flex h-12 items-center gap-1 text-[14px]">
      <span className="mr-auto text-[15px] font-semibold">Screener3000</span>
      <button type="button" onClick={onMethodology} className="h-11 px-2 text-link">
        {m.howItWorks}
      </button>
      <button type="button" onClick={() => setLang(m.switchTo.lang)} lang={m.switchTo.lang} aria-label={m.switchTo.aria} title={m.switchTo.aria} className="-mr-2 h-11 px-2 text-link">
        {m.switchTo.label}
      </button>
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

// Always-visible answer to "how old is this?". It turns amber once the pipeline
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
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className={`flex h-11 items-center gap-1.5 text-[14px] ${f?.stale ? 'text-warn' : 'text-muted'}`}>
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
        <div className="absolute left-0 z-30 w-80 max-w-[calc(100vw-2rem)] rounded-md border border-line bg-bg p-4 text-[14px] shadow-lg">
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
          <button type="button" onClick={onCheck} disabled={checking || !online} className="mt-3 h-11 w-full rounded-md border border-line hover:bg-fill disabled:text-muted">
            {checking ? m.checking : m.checkNow}
          </button>
        </div>
      ) : null}
    </div>
  )
}
