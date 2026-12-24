import { useRegisterSW } from 'virtual:pwa-register/react'
import { useI18n } from './i18n'

// Look for a new deploy hourly and whenever the app is brought back to the
// front — an installed PWA can stay open for days without a navigation.
const SW_CHECK_MS = 60 * 60_000

function Toast({ children, onDismiss }: { children: React.ReactNode; onDismiss?: () => void }) {
  const { m } = useI18n()
  return (
    <div
      role="status"
      className="pointer-events-auto flex w-full max-w-md items-center rounded-[10px] bg-ink pl-4 text-[14px] text-bg shadow-lg"
    >
      <div className="min-w-0 flex-1">{children}</div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label={m.dismiss}
          className="grid size-12 shrink-0 place-items-center"
        >
          <svg viewBox="0 0 14 14" className="size-3.5" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden>
            <path d="m1 1 12 12M13 1 1 13" />
          </svg>
        </button>
      ) : null}
    </div>
  )
}

function Action({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="h-12 shrink-0 px-2 font-semibold underline underline-offset-4"
    >
      {children}
    </button>
  )
}

interface ToastsProps {
  pendingAt?: string // generated_at of newer data found in the background
  onLoadPending: () => void
  onDismissPending: () => void
}

export default function Toasts({ pendingAt, onLoadPending, onDismissPending }: ToastsProps) {
  const { m } = useI18n()
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW({
    onRegisteredSW(_url, reg) {
      if (!reg) return
      const check = () => {
        if (document.visibilityState === 'visible' && navigator.onLine) void reg.update()
      }
      window.setInterval(check, SW_CHECK_MS)
      document.addEventListener('visibilitychange', check)
    },
    onRegisterError(e) {
      console.error('Service worker registration failed:', e)
    },
  })

  const pendingLabel = pendingAt
    ? new Date(pendingAt).toLocaleString(m.locale, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
    : ''

  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-0 z-50 flex flex-col items-center gap-2 px-4 pb-[calc(1rem+env(safe-area-inset-bottom))]">
      {needRefresh ? (
        <Toast onDismiss={() => setNeedRefresh(false)}>
          <div className="flex items-center justify-between gap-3">
            <span>{m.newVersion}</span>
            <Action onClick={() => void updateServiceWorker(true)}>{m.update}</Action>
          </div>
        </Toast>
      ) : null}
      {pendingAt ? (
        <Toast onDismiss={onDismissPending}>
          <div className="flex items-center justify-between gap-3">
            <span>{m.freshData(<span className="font-semibold">{pendingLabel}</span>)}</span>
            <Action onClick={onLoadPending}>{m.load}</Action>
          </div>
        </Toast>
      ) : null}
    </div>
  )
}
