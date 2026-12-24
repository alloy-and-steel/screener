import { SORTS, type SortKey } from './filters'
import { useI18n } from './i18n'
import { INDEX_NAMES, type IndexName } from './types'

export type PassCounts = Record<0 | 1 | 2 | 3 | 4, number>

const LEVELS = [4, 3, 2, 1, 0] as const

interface FilterBarProps {
  minPass: number
  onMinPass: (n: number) => void
  counts: PassCounts
  pool: IndexName | null
  onPool: (p: IndexName | null) => void
  sort: SortKey
  onSort: (s: SortKey) => void
  query: string
  onQuery: (q: string) => void
  onSubmit: () => void
}

// The current choice as plain text, with the phone's own picker behind it: a
// transparent native select laid over the words.
function Picker<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  const current = options.find((o) => o.value === value)?.label ?? ''
  return (
    <label className="relative flex h-11 min-w-0 items-center gap-1.5 rounded-sm focus-within:outline-2 focus-within:outline-link">
      <span className="shrink-0 text-muted">{label}</span>
      <span className="truncate">{current}</span>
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

// Scrolls away on phones, where the column names are what must stay; stays put
// above the table on wide screens.
export default function FilterBar(p: FilterBarProps) {
  const { m } = useI18n()
  const poolOptions = [{ value: ALL_POOLS, label: m.allPools }, ...INDEX_NAMES.map((n) => ({ value: n as string, label: m.poolLabel[n] }))]
  const sortOptions = (Object.keys(SORTS) as SortKey[]).map((k) => ({ value: k, label: m.sortLabel[k] }))
  return (
    <div className="bg-bg lg:sticky lg:top-0 lg:z-20 lg:flex lg:h-[60px] lg:items-center lg:gap-8">
      <input
        type="search"
        enterKeyHint="search"
        value={p.query}
        onChange={(e) => p.onQuery(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') p.onSubmit()
        }}
        placeholder={m.searchPlaceholder}
        aria-label={m.searchLabel}
        autoComplete="off"
        autoCorrect="off"
        spellCheck={false}
        className="h-11 w-full rounded-md border border-line bg-bg px-3 text-[16px] placeholder:text-muted focus:border-ink focus:outline-none lg:h-10 lg:w-72 lg:text-[15px]"
      />

      <div role="group" aria-label={m.screensPassed} className="mt-2 grid grid-cols-5 lg:mt-0 lg:flex lg:gap-6">
        {LEVELS.map((level) => {
          const on = p.minPass === level
          return (
            <button
              key={level}
              type="button"
              aria-pressed={on}
              aria-label={m.passLevelCount(m.passLevelsSpoken[level], p.counts[level])}
              onClick={() => p.onMinPass(level)}
              className={`tnum flex h-11 items-baseline justify-center gap-1 border-b-2 pt-2.5 ${on ? 'border-ink font-semibold' : 'border-transparent text-muted hover:text-ink'}`}
            >
              {m.passLevels[level]}
              <span className="text-[12px] font-normal text-muted">{p.counts[level]}</span>
            </button>
          )
        })}
      </div>

      <div className="flex justify-between gap-6 text-[14px] lg:ml-auto lg:gap-8">
        <Picker label={m.pool} value={p.pool ?? ALL_POOLS} options={poolOptions} onChange={(v) => p.onPool(v === ALL_POOLS ? null : (v as IndexName))} />
        <Picker label={m.sort} value={p.sort} options={sortOptions} onChange={p.onSort} />
      </div>
    </div>
  )
}
