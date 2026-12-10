import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react"
import { Check, ChevronDown, Square, SquareCheck } from "lucide-react"
import "./select.css"

type SelectProps = {
  label: string
  disabled?: boolean
  options: readonly { value: string; label: string }[]
} & (
  | { multiple?: false; value: string; selectedLabel?: string; onChange: (value: string) => void }
  | { multiple: true; value: readonly string[]; onChange: (value: string[]) => void }
)

export function Select(props: SelectProps) {
  const { label, disabled = false, options } = props
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const [activeValue, setActiveValue] = useState<string | null>(null)
  const selectedValues = new Set(props.multiple ? props.value : [props.value])
  const selectedIndex = options.findIndex((option) => selectedValues.has(option.value))
  const selectedCount = props.multiple ? options.filter((option) => selectedValues.has(option.value)).length : 0
  const triggerLabel = props.multiple
    ? selectedCount > 0 ? `${label}（${selectedCount}）` : label
    : props.selectedLabel ?? options[selectedIndex]?.label ?? label
  const activeIndex = options.findIndex((option) => option.value === activeValue)
  const highlightedIndex = activeIndex >= 0 ? activeIndex : Math.max(0, selectedIndex)
  const unavailable = disabled || options.length === 0
  const open = activeValue !== null && !unavailable

  useEffect(() => {
    if (!open) return
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) {
        setActiveValue(null)
      }
    }
    document.addEventListener("pointerdown", dismiss)
    return () => document.removeEventListener("pointerdown", dismiss)
  }, [open])

  useEffect(() => {
    const menu = list.current
    const option = menu?.children[highlightedIndex]
    if (!open || !menu || !option) return

    const menuTop = menu.getBoundingClientRect().top + menu.clientTop
    const menuBottom = menuTop + menu.clientHeight
    const bounds = option.getBoundingClientRect()
    if (bounds.top < menuTop) {
      menu.scrollTop += bounds.top - menuTop
    } else if (bounds.bottom > menuBottom) {
      menu.scrollTop += bounds.bottom - menuBottom
    }
  }, [open, highlightedIndex])

  function choose(nextValue: string) {
    if (props.multiple) {
      setActiveValue(nextValue)
      props.onChange(selectedValues.has(nextValue)
        ? props.value.filter((value) => value !== nextValue)
        : [...props.value, nextValue])
      return
    }
    setActiveValue(null)
    if (nextValue !== props.value) props.onChange(nextValue)
  }

  function handleKey(event: KeyboardEvent<HTMLButtonElement>) {
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp": {
        const step = event.key === "ArrowDown" ? 1 : -1
        const next = open ? Math.max(0, Math.min(highlightedIndex + step, options.length - 1)) : highlightedIndex
        event.preventDefault()
        setActiveValue(options[next].value)
        break
      }
      case "Home":
      case "End":
        if (!open) return
        event.preventDefault()
        setActiveValue(options[event.key === "Home" ? 0 : options.length - 1].value)
        break
      case "Enter":
      case " ":
        if (!open) return
        event.preventDefault()
        choose(options[highlightedIndex].value)
        break
      case "Escape":
        if (!open) return
        event.preventDefault()
        event.stopPropagation()
        setActiveValue(null)
        break
    }
  }

  return (
    <div className="select" ref={root}>
      <button
        type="button"
        className="select-trigger"
        role="combobox"
        aria-label={props.multiple ? triggerLabel : label}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-activedescendant={open ? `${id}-${highlightedIndex}` : undefined}
        disabled={unavailable}
        onBlur={() => setActiveValue(null)}
        onClick={() => setActiveValue(open ? null : options[highlightedIndex].value)}
        onKeyDown={handleKey}
      >
        <span>{triggerLabel}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <ul className="select-list" role="listbox" aria-label={label} aria-multiselectable={props.multiple || undefined} ref={list} id={id}
          onMouseDown={(event) => event.preventDefault()}>
          {options.map((option, index) => {
            const selected = selectedValues.has(option.value)
            const OptionIcon = props.multiple ? (selected ? SquareCheck : Square) : Check
            return (
              <li className="select-option" key={option.value} id={`${id}-${index}`}
                role="option" aria-selected={selected}
                data-active={index === highlightedIndex} onClick={() => choose(option.value)}>
                <span>{option.label}</span>
                {(props.multiple || selected) && <OptionIcon size={15} aria-hidden="true" />}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
