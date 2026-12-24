import { useId, useState, type ReactNode } from 'react'
import { useI18n } from './i18n'
import type { Strength } from './score'

export interface TileData {
  id: string
  name: string
  figure: string
  strength?: Strength // absent on scores that gate nothing: a plain tile
  meter?: number | null // 0-100, drawn along the foot of the tile; null = no score, no meter
  spoken?: string // read out in place of the bare figure
}

const FILL: Record<Strength, string> = {
  strong: 'bg-strong text-on-strong',
  pass: 'bg-pass text-on-pass',
  fail: 'bg-raise text-muted',
  none: 'bg-raise/50 text-muted',
}

// The tiles sit edge to edge as one strip, rounded only at its ends.
const STRIP = 'grid gap-[3px] overflow-hidden rounded-[10px]'
const COLS: Record<number, string> = { 3: 'grid-cols-3', 4: 'grid-cols-4' }

const fill = (t: TileData) => (t.strength ? FILL[t.strength] : 'bg-card text-ink')

function Face({ t, big }: { t: TileData; big?: boolean }) {
  const { m } = useI18n()
  // Grades are words, everything else is a number and can be set larger.
  const word = t.figure.length > 6
  return (
    <>
      <span aria-hidden={!!t.spoken} className={`tnum block truncate font-bold leading-none ${word ? 'tile-word' : 'tile-figure'} ${big ? 'h-6 content-center' : 'h-5 content-center'}`}>
        {t.figure}
      </span>
      {t.spoken ? <span className="sr-only">{t.spoken}{m.comma}</span> : null}
      <span className="tile-name mt-1 block truncate font-medium leading-tight">{t.name}</span>
      {t.meter !== undefined ? (
        <span aria-hidden className={`mt-2 block h-1 overflow-hidden rounded-full ${t.meter === null ? '' : 'bg-bg'}`}>
          {t.meter === null ? null : <span className="block h-full rounded-full bg-ink" style={{ width: `${t.meter}%` }} />}
        </span>
      ) : null}
    </>
  )
}

export function Tiles({ tiles }: { tiles: TileData[] }) {
  return (
    <span className="tiles block">
      <span className={`${STRIP} ${COLS[tiles.length]}`}>
        {tiles.map((t) => (
          <span key={t.id} className={`min-w-0 px-2 py-2 ${fill(t)}`}>
            <Face t={t} />
          </span>
        ))}
      </span>
    </span>
  )
}

// The same strip as buttons: one tile at a time opens to its working underneath.
export function OpenTiles({ tiles }: { tiles: (TileData & { working: ReactNode })[] }) {
  const [open, setOpen] = useState<string | null>(null)
  const panel = useId()
  const at = tiles.findIndex((t) => t.id === open)
  return (
    <div className="tiles [--figure:24px] [--name:14px]">
      <div className={`${STRIP} ${COLS[tiles.length]}`}>
        {tiles.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-expanded={t.id === open}
            aria-controls={panel}
            onClick={() => setOpen(t.id === open ? null : t.id)}
            className={`min-w-0 cursor-pointer px-2 py-3 text-left focus-visible:-outline-offset-4 focus-visible:outline-current ${fill(t)}`}
          >
            <Face t={t} big />
          </button>
        ))}
      </div>
      <div id={panel}>
        {at >= 0 ? (
          <div key={open} className="reveal relative mt-3 rounded-[10px] bg-card px-4 py-4">
            {/* Points at the tile this belongs to */}
            <span aria-hidden className="absolute -top-1.5 size-3.5 -translate-x-1/2 rotate-45 rounded-[2px] bg-card" style={{ left: `${((at + 0.5) / tiles.length) * 100}%` }} />
            {tiles[at].working}
          </div>
        ) : null}
      </div>
    </div>
  )
}
