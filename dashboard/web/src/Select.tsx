import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react"
import { Check, ChevronDown, ChevronRight, Square, SquareCheck } from "lucide-react"
import "./select.css"

type SelectProps = {
  label: string
  disabled?: boolean
  navigation?: { current: boolean }
  title?: string
  groupLabel?: string
  groups?: readonly string[]
  activeGroup?: string
  onGroupChange?: (group: string | null) => void
  emptyLabel?: string
  options: readonly { value: string; label: string; detail?: string; badge?: string; hint?: string }[]
} & (
  | { multiple?: false; value: string; selectedLabel?: string; onChange: (value: string) => void }
  | { multiple: true; value: readonly string[]; onChange: (value: string[]) => void }
)

export function Select(props: SelectProps) {
  const { label, disabled = false, options: all } = props
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const [activeValue, setActiveValue] = useState<string | null>(null)
  const selectedValues = new Set(props.multiple ? props.value : [props.value])
  const [inGroups, setInGroups] = useState(false)
  const selected = all.find(option => selectedValues.has(option.value))
  const selectedCount = props.multiple ? all.filter(option => selectedValues.has(option.value)).length : 0
  const triggerLabel = props.multiple
    ? selectedCount > 0 ? `${label}（${selectedCount}）` : label
    : props.selectedLabel ?? selected?.label ?? label
  const groups = props.groups ?? []
  const grouped = groups.length > 1
  const group = props.activeGroup ?? groups[0]
  const options = all
  const selectedIndex = options.findIndex(option => selectedValues.has(option.value))
  const activeIndex = options.findIndex((option) => option.value === activeValue)
  const highlightedIndex = activeIndex >= 0 ? activeIndex : grouped ? 0 : Math.max(0, selectedIndex)
  const unavailable = disabled || (!grouped && options.length === 0)
  const open = activeValue !== null && !unavailable

  useEffect(() => {
    if (!open) props.onGroupChange?.(null)
  }, [open, props.onGroupChange])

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
    const menu = grouped ? list.current : list.current?.parentElement
    const option = list.current?.children[highlightedIndex]
    if (!open || !menu || !option) return

    if (grouped && highlightedIndex === 0) {
      menu.scrollTop = 0
      return
    }
    const menuTop = menu.getBoundingClientRect().top + menu.clientTop
    const menuBottom = menuTop + menu.clientHeight
    const bounds = option.getBoundingClientRect()
    if (bounds.top < menuTop) {
      menu.scrollTop += bounds.top - menuTop
    } else if (bounds.bottom > menuBottom) {
      menu.scrollTop += bounds.bottom - menuBottom
    }
  }, [open, highlightedIndex, grouped, group])

  function choose(nextValue: string) {
    if (props.multiple) {
      setActiveValue(nextValue)
      props.onChange(selectedValues.has(nextValue)
        ? props.value.filter((value) => value !== nextValue)
        : [...props.value, nextValue])
      return
    }
    setActiveValue(null)
    if (props.navigation || nextValue !== props.value) props.onChange(nextValue)
  }

  function preview(next: string, stay = true) {
    setInGroups(stay)
    if (next !== group) {
      setActiveValue("")
      props.onGroupChange?.(next)
    }
  }

  function handleKey(event: KeyboardEvent<HTMLButtonElement>) {
    if (grouped && open) {
      if (event.key === "ArrowLeft" || event.key === "ArrowRight" ||
          (inGroups && ["Enter", " "].includes(event.key))) {
        event.preventDefault()
        setInGroups(event.key === "ArrowLeft")
        return
      }
      if (inGroups && ["Home", "End", "ArrowDown", "ArrowUp"].includes(event.key)) {
        event.preventDefault()
        const index = event.key === "Home" ? 0 : event.key === "End" ? groups.length - 1
          : groups.indexOf(group) + (event.key === "ArrowDown" ? 1 : -1)
        if (groups[index] !== undefined) preview(groups[index])
        return
      }
    }
    if (open && !options.length && event.key !== "Escape") return
    switch (event.key) {
      case "ArrowDown":
      case "ArrowUp": {
        const step = event.key === "ArrowDown" ? 1 : -1
        const next = open ? Math.max(0, Math.min(highlightedIndex + step, options.length - 1)) : highlightedIndex
        event.preventDefault()
        if (!open) setInGroups(grouped)
        setActiveValue(!open && grouped ? "" : options[next]?.value ?? "")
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
        choose(options[highlightedIndex]?.value ?? "")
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
        className={props.navigation ? "select-trigger nav-item" : "select-trigger"}
        aria-current={props.navigation?.current ? "page" : undefined}
        title={props.title}
        role="combobox"
        aria-label={props.multiple ? triggerLabel : label}
        aria-expanded={open}
        aria-controls={open ? grouped ? `${id}-groups ${id}` : id : undefined}
        aria-activedescendant={open ? grouped && (inGroups || !options.length) ? `${id}-group-${groups.indexOf(group)}` : `${id}-${highlightedIndex}` : undefined}
        disabled={unavailable}
        onBlur={() => setActiveValue(null)}
        onClick={() => {
          setInGroups(grouped)
          setActiveValue(open ? null : grouped ? "" : options[highlightedIndex]?.value ?? "")
        }}
        onKeyDown={handleKey}
      >
        <span>{triggerLabel}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </button>
      {open && (
        <div className={grouped ? "select-list select-cascade" : "select-list"}
          onMouseDown={(event) => event.preventDefault()}>
          {grouped && (
            <ul className="select-groups" role="listbox" aria-label={props.groupLabel} id={`${id}-groups`}>
              {groups.map((name, index) => (
                <li key={name} id={`${id}-group-${index}`} className="select-option" role="option"
                  aria-selected={name === group} data-active={name === group}
                  onPointerEnter={event => { if (event.pointerType === "mouse") preview(name) }}
                  onClick={() => preview(name, false)}>
                  {name}<ChevronRight size={14} aria-hidden="true" />
                </li>
              ))}
            </ul>
          )}
          <ul role="listbox" aria-label={label} aria-multiselectable={props.multiple || undefined} ref={list} id={id}>
            {!options.length && <li role="presentation" className="select-option">{props.emptyLabel}</li>}
            {options.map((option, index) => {
              const selected = selectedValues.has(option.value)
              const OptionIcon = props.multiple ? (selected ? SquareCheck : Square) : Check
              return (
                <li className="select-option" key={option.value} id={`${id}-${index}`}
                  role="option" title={option.hint} aria-selected={selected}
                  onPointerMove={grouped ? () => { setInGroups(false); setActiveValue(option.value) } : undefined}
                  data-active={(!grouped || !inGroups) && index === highlightedIndex} onClick={() => choose(option.value)}>
                  <span>{option.label}{option.badge && <span className="select-billing" data-fixed={option.badge === "固定计费"}>{option.badge}</span>}</span>
                  {option.detail && <small>{option.detail}</small>}
                  {(props.multiple || selected) && <OptionIcon size={15} aria-hidden="true" />}
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}
