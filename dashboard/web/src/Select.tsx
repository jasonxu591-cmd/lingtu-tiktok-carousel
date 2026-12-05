import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react"
import { Check, ChevronDown } from "lucide-react"
import "./select.css"

interface SelectProps {
  label: string
  value: string
  options: readonly { value: string; label: string }[]
  onChange: (value: string) => void
}

export function Select({ label, value, options, onChange }: SelectProps) {
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const [activeValue, setActiveValue] = useState<string | null>(null)
  const selectedIndex = options.findIndex((option) => option.value === value)
  const activeIndex = options.findIndex((option) => option.value === activeValue)
  const highlightedIndex = activeIndex >= 0 ? activeIndex : Math.max(0, selectedIndex)
  const open = activeValue !== null && options.length > 0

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
    if (open) list.current?.children[highlightedIndex]?.scrollIntoView({ block: "nearest" })
  }, [open, highlightedIndex])

  function choose(nextValue: string) {
    setActiveValue(null)
    if (nextValue !== value) onChange(nextValue)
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
        aria-label={label}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        aria-activedescendant={open ? `${id}-${highlightedIndex}` : undefined}
        disabled={options.length === 0}
        onBlur={() => setActiveValue(null)}
        onClick={() => setActiveValue(open ? null : options[highlightedIndex].value)}
        onKeyDown={handleKey}
      >
        <span>{options[selectedIndex]?.label ?? label}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <ul className="select-list" role="listbox" aria-label={label} ref={list} id={id}
          onMouseDown={(event) => event.preventDefault()}>
          {options.map((option, index) => (
            <li className="select-option" key={option.value} id={`${id}-${index}`}
              role="option" aria-selected={option.value === value}
              data-active={index === highlightedIndex} onClick={() => choose(option.value)}>
              <span>{option.label}</span>
              {option.value === value && <Check size={15} aria-hidden="true" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
