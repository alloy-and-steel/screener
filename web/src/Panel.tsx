import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useI18n } from './i18n'

// A page over the list: the whole screen on a phone, a right-hand column on
// wider ones. Escape, Back/Close and a click beside it all close it.
export default function Panel({ label, action, onClose, children }: { label: string; action?: ReactNode; onClose: () => void; children: ReactNode }) {
  const { m } = useI18n()
  const box = useRef<HTMLDivElement>(null)

  // Read while rendering: by the time an effect runs, the list behind is inert
  // and has already dropped focus.
  const [before] = useState(() => document.activeElement as HTMLElement | null)
  useEffect(() => {
    box.current?.focus({ preventScroll: true })
    return () => before?.focus({ preventScroll: true })
  }, [before])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = prev
    }
  }, [onClose])

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-bg pt-[env(safe-area-inset-top)] sm:bg-transparent" role="dialog" aria-modal="true" aria-label={label}>
      <div className="absolute inset-0 bg-black/60" onClick={onClose} aria-hidden />
      <div ref={box} tabIndex={-1} className="panel-in relative w-full overflow-y-auto overscroll-contain bg-bg focus-visible:outline-none sm:max-w-[560px]">
        <div className="sticky top-0 z-10 flex items-center justify-between bg-bg px-4 sm:px-8">
          <button type="button" onClick={onClose} className="-ml-2 flex h-12 cursor-pointer items-center gap-1.5 px-2 font-medium text-muted hover:text-ink">
            <svg viewBox="0 0 10 16" className="h-3.5 w-2.5 sm:hidden" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
              <path d="M8.5 1.5 2 8l6.5 6.5" />
            </svg>
            <span className="sm:hidden">{m.back}</span>
            <span className="hidden sm:inline">{m.close}</span>
          </button>
          {action}
        </div>
        <div className="px-4 pb-[calc(3rem+env(safe-area-inset-bottom))] pt-2 sm:px-8">{children}</div>
      </div>
    </div>
  )
}
