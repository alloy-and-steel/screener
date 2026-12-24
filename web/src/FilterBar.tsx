import type { ReactNode } from 'react'
import { SORTS, type SortKey } from './filters'
import { useI18n } from './i18n'
import { INDEX_NAMES, type IndexName } from './types'

export type PassCounts = Record<0 | 1 | 2 | 3 | 4, number>

const LEVELS = [4, 3, 2, 1, 0] as const

interface FilterBarProps {
  minPass: number
  onMinPass: (n: number) => void
  counts: PassCounts | null // null until the list has loaded
  pool: IndexName | null
  onPool: (p: IndexName | null) => void
  sort: SortKey
  onSort: (s: SortKey) => void
  fresh: ReactNode // how old the numbers are
}

// The current choice as plain text, with the phone's own picker behind it: a
// transparent native select laid over the words.
function Picker<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  const current = options.find((o) => o.value === value)?.label ?? ''
  return (
    <label className="relative flex h-11 min-w-0 items-center gap-1.5 rounded-lg focus-within:outline-2 focus-within:outline-link">
      <span className="shrink-0 text-muted">{label}</span>
      <span className="truncate font-medium">{current}</span>
      <svg viewBox="0 0 10 6" className="h-1.5 w-2.5 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
        <path d="m1 1 4 4 4-4" />
      </svg>
      <select value={value} onChange={(e) => onChange(e.target.value as T)} aria-label={label} className="absolute inset-0 cursor-pointer appearance-none text-[16px] opacity-0">
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}

const ALL_POOLS = 'all'

// The pass counts are the headline and the filter at once: tap a number to see
// those stocks.
export default function FilterBar(p: FilterBarProps) {
  const { m } = useI18n()
  const poolOptions = [{ value: ALL_POOLS, label: m.allPools }, ...INDEX_NAMES.map((n) => ({ value: n as string, label: m.poolLabel[n] }))]
  const sortOptions = (Object.keys(SORTS) as SortKey[]).map((k) => ({ value: k, label: m.sortLabel[k] }))
  return (
    <div>
      <div className="flex items-center justify-between gap-4 text-[13px] text-muted">
        <span>{m.screensPassed}</span>
        {p.fresh}
      </div>
      <div className="lg:mb-4 lg:flex lg:items-center lg:gap-10">
        <div role="group" aria-label={m.screensPassed} className="grid grid-cols-5 gap-1 rounded-2xl bg-card p-1 lg:w-[34rem]">
          {LEVELS.map((level) => {
            const on = p.minPass === level
            return (
              <button
                key={level}
                type="button"
                aria-pressed={on}
                aria-label={p.counts ? m.passLevelCount(m.passLevelsSpoken[level], p.counts[level]) : m.passLevelsSpoken[level]}
                onClick={() => p.onMinPass(level)}
                className={`press cursor-pointer rounded-xl py-2.5 text-center ${on ? 'bg-ink text-bg' : 'hover:bg-raise'}`}
              >
                <span className="tnum block text-[clamp(16px,5.3vw,21px)] font-bold leading-none">{p.counts ? p.counts[level].toLocaleString('en-US') : '\u00a0'}</span>
                <span className={`mt-1.5 block text-[12px] font-medium leading-none ${on ? '' : 'text-muted'}`}>{m.passLevels[level]}</span>
              </button>
            )
          })}
        </div>

        <div className="flex flex-1 justify-between gap-6 py-1 text-[14px] lg:justify-end lg:gap-10">
          <Picker label={m.pool} value={p.pool ?? ALL_POOLS} options={poolOptions} onChange={(v) => p.onPool(v === ALL_POOLS ? null : (v as IndexName))} />
          <Picker label={m.sort} value={p.sort} options={sortOptions} onChange={p.onSort} />
        </div>
      </div>
    </div>
  )
}
