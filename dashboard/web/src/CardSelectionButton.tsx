import { Check, Square } from "lucide-react"
import "./card-selection.css"

interface Props {
  label: string
  checked: boolean
  disabled?: boolean
  onToggle: () => void
}

export function CardSelectionButton({ label, checked, disabled, onToggle }: Props) {
  return (
    <button type="button" className="card-selection-button" aria-label={label}
      title={checked ? "取消勾选" : "勾选"} aria-pressed={checked} disabled={disabled} onClick={onToggle}>
      {checked ? <Check size={14} aria-hidden="true" /> : <Square size={14} aria-hidden="true" />}
    </button>
  )
}
