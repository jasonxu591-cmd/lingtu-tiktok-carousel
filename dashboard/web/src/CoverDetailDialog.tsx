import { useLayoutEffect, useId, useRef, type KeyboardEventHandler, type ReactNode } from "react"
import { X } from "lucide-react"
import "./covers.css"

export function CoverDetailDialog({ title, subtitle, onClose, children, closeLabel = "关闭封面详情", className, pagePosition, onKeyDown, busy = false }: {
  title: string
  subtitle?: string
  onClose: () => void
  children: ReactNode
  closeLabel?: string
  className?: string
  pagePosition?: { left: number; top: number }
  onKeyDown?: KeyboardEventHandler<HTMLDialogElement>
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const pointerTrigger = useRef<HTMLElement | null>(null)
  const titleId = useId()

  useLayoutEffect(() => {
    const dialog = ref.current!
    const trigger = document.activeElement
    pointerTrigger.current = trigger instanceof HTMLElement && trigger.matches(":is(.cover-card, .remake-case button):not(:focus-visible)")
      ? trigger
      : null
    dialog.showModal()
    const before = document.body.style.overflow
    document.body.style.overflow = "hidden"
    if (pagePosition) window.scrollTo({ ...pagePosition, behavior: "instant" })
    return () => {
      dialog.close()
      document.body.style.overflow = before
      if (pagePosition) window.scrollTo({ ...pagePosition, behavior: "instant" })
    }
  }, [pagePosition])

  function dismiss() {
    if (busy) return
    ref.current?.close()
    const trigger = pointerTrigger.current
    if (trigger && document.activeElement === trigger) trigger.blur()
    onClose()
  }

  return (
    <dialog className={["detail-dialog", "inspiration-dialog", className].filter(Boolean).join(" ")}
      ref={ref} aria-labelledby={titleId} aria-busy={busy || undefined}
      onKeyDown={onKeyDown}
      onCancel={(e) => { e.preventDefault(); dismiss() }}
      onClick={(e) => { if (e.target === e.currentTarget) dismiss() }}>
      <header className="dialog-heading">
        <div className="min-w-0">
          {subtitle && <p>{subtitle}</p>}
          <h2 id={titleId}>{title}</h2>
        </div>
        <button type="button" className="icon-btn close-btn" aria-label={closeLabel} onClick={dismiss} disabled={busy} autoFocus>
          <X size={21} />
        </button>
      </header>
      {children}
    </dialog>
  )
}
