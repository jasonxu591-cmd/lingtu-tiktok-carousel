import { useEffect, useRef, useState } from "react"
import { Check, ChevronDown, ImageIcon, Workflow } from "lucide-react"
import { imageUrl, productName, progressLabel, progressStage, type Board, type ProgressStage, type Series } from "./data"
import { TrashDialog } from "./Library"
import { Select } from "./Select"
import "./select.css"
import "./progress.css"

interface Props {
  series: Series[]
  onSelect: (id: string) => void
  onBoardChange: (board: Board) => void
}

const steps = [
  ["planning", "策划"],
  ["generating", "生成"],
  ["review", "确认"],
  ["delivered", "交付"],
] as const
const filters = [...steps.map(([stage]) => stage), "all"] as const
const stageOrder: ProgressStage[] = ["review", "generating", "planning", "delivered"]

export function Progress({ series, onSelect, onBoardChange }: Props) {
  const [filter, setFilter] = useState<(typeof filters)[number]>(() => {
    const stages = new Set(series.map(progressStage))
    return steps.find(([stage]) => stages.has(stage))?.[0] ?? "delivered"
  })
  const [selectedProducts, setSelectedProducts] = useState<string[]>([])
  const [date, setDate] = useState("")
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null)
  const [trashTarget, setTrashTarget] = useState<Series[]>([])
  const [trashResult, setTrashResult] = useState("")
  const products = [...new Set(series.map((item) => item.product))]
    .sort((a, b) => productName(a).localeCompare(productName(b), "zh-CN") || a.localeCompare(b))
  const activeProducts = selectedProducts.filter((product) => products.includes(product))
  const productMatches = series.filter((item) => !activeProducts.length || activeProducts.includes(item.product))
  const dates = [...new Set(productMatches.map((item) => item.date))].filter(Boolean).sort().reverse()
  const filterDate = dates.includes(date) ? date : ""
  const matching = productMatches
    .filter((item) => !filterDate || item.date === filterDate)
    .sort((a, b) => stageOrder.indexOf(progressStage(a)) - stageOrder.indexOf(progressStage(b))
      || b.updatedAt.localeCompare(a.updatedAt))
  const byStage = {
    all: matching,
    planning: matching.filter((item) => progressStage(item) === "planning"),
    generating: matching.filter((item) => progressStage(item) === "generating"),
    review: matching.filter((item) => progressStage(item) === "review"),
    delivered: matching.filter((item) => progressStage(item) === "delivered"),
  }
  const visible = byStage[filter]
  const selectable = visible.filter(canRemove)
  const selected = selectable.filter((item) => selectedIds?.has(item.id))
  const allSelected = selectable.length > 0 && selected.length === selectable.length
  const hasFilters = Boolean(activeProducts.length || filterDate)
  const filtered = filter !== "all" || hasFilters

  function reset() {
    setFilter("all")
    setSelectedProducts([])
    setDate("")
    clearSelected()
  }

  function clearSelected() {
    setSelectedIds((current) => current && new Set())
  }

  function toggleSelected(id: string) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  function confirmRemove(items: Series[]) {
    setTrashResult("")
    setTrashTarget(items)
  }

  function completeRemove(board: Board, failures: Record<string, string>) {
    onBoardChange(board)
    const failedIds = Object.keys(failures)
    const removed = trashTarget.length - failedIds.length
    const reasons = [...new Set(Object.values(failures))].join("、")
    setTrashResult(failedIds.length
      ? `已移除 ${removed} 套，${failedIds.length} 套未移除（${reasons}）`
      : `已从生成进度移除 ${removed} 套图文`)
    setSelectedIds(failedIds.length ? new Set(failedIds) : null)
    setTrashTarget([])
  }

  return (
    <section aria-label="生成进度">
      <div className="sticky-controls">
        <div className="progress-toolbar">
          <div className="tabs progress-filters" role="group" aria-label="图文状态筛选">
            {filters.map((id) => {
              const count = byStage[id].length
              return (
                <button type="button" key={id} className={filter === id ? "active" : ""}
                  aria-pressed={filter === id} onClick={() => {
                    if (filter !== id) clearSelected()
                    setFilter(id)
                  }}>
                  {id === "all" ? "全部" : progressLabel[id]}
                  {count > 0 && <span className="progress-filter-count">{count}</span>}
                </button>
              )
            })}
          </div>
          <div className="progress-tools">
            {products.length > 0 && (
              <ProductFilter products={products} selected={activeProducts} onChange={(next) => {
                setSelectedProducts(next)
                clearSelected()
              }} />
            )}
            <div className="progress-date-filter">
              <Select label="批次日期" value={filterDate}
                options={[{ value: "", label: "全部日期" }, ...dates.map((value) => ({ value, label: value }))]}
                onChange={(value) => {
                  setDate(value)
                  clearSelected()
                }} />
            </div>
            <button type="button" className="outline-btn filter-reset-button" onClick={reset}>重置</button>
            {!selectedIds && selectable.length > 0 && (
              <button type="button" className="outline-btn batch-select-button"
                onClick={() => { setTrashResult(""); setSelectedIds(new Set()) }}>批量选择</button>
            )}
          </div>
        </div>
        {selectedIds && (
          <div className="library-actions">
            <div className="library-selection">
              <button type="button" className="outline-btn" disabled={!selectable.length}
                onClick={() => setSelectedIds(new Set(allSelected ? [] : selectable.map((item) => item.id)))}>
                {allSelected ? "取消全选" : `全选${filtered ? "筛选结果" : ""}（${selectable.length}）`}
              </button>
              <span role="status">已选 {selected.length} 套</span>
              <button type="button" className="outline-btn selection-trash" disabled={!selected.length}
                onClick={() => confirmRemove(selected)}>移除选中</button>
              <button type="button" className="outline-btn" onClick={() => setSelectedIds(null)}>取消</button>
            </div>
          </div>
        )}
      </div>
      {trashResult && <p className="library-trash-result" role="status">{trashResult}</p>}
      {visible.length ? (
        <div className="progress-list">
          {visible.map((item) => (
            <SeriesCard key={item.id} series={item}
              selected={selectedIds && canRemove(item) ? selectedIds.has(item.id) : undefined}
              onSelect={() => selectedIds && canRemove(item) ? toggleSelected(item.id) : onSelect(item.id)}
              onRemove={!selectedIds && canRemove(item) ? () => confirmRemove([item]) : undefined} />
          ))}
        </div>
      ) : (
        <div className="empty">
          <Workflow size={32} />
          <h2>{series.length && hasFilters ? "暂无符合筛选条件的图文"
            : filter === "all" ? "暂无图文" : `暂无${progressLabel[filter]}的图文`}</h2>
          {!series.length && <p>在 Codex 中开始新的图文复刻后，可以在这里跟进。</p>}
        </div>
      )}
      {trashTarget.length > 0 && <TrashDialog items={trashTarget} progress
        onClose={() => setTrashTarget([])} onSuccess={completeRemove} />}
    </section>
  )
}

function canRemove(series: Series) {
  return series.status === "delivered" || Boolean(series.batchId)
}

function ProductFilter({ products, selected, onChange }: {
  products: string[]
  selected: string[]
  onChange: (products: string[]) => void
}) {
  const details = useRef<HTMLDetailsElement>(null)
  const trigger = useRef<HTMLElement>(null)
  const labels = products.map(productName)
  const allProducts = selected.length === 0
  const summary = allProducts ? "全部产品"
    : selected.length === 1 ? productName(selected[0])
    : `已选 ${selected.length} 个产品`

  useEffect(() => {
    function dismiss(event: PointerEvent) {
      const dropdown = details.current
      if (dropdown?.open && event.target instanceof Node && !dropdown.contains(event.target)) {
        dropdown.open = false
      }
    }
    document.addEventListener("pointerdown", dismiss)
    return () => document.removeEventListener("pointerdown", dismiss)
  }, [])

  return (
    <details className="select progress-products" ref={details}
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) {
          event.currentTarget.open = false
        }
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && event.currentTarget.open) {
          event.preventDefault()
          event.currentTarget.open = false
          trigger.current?.focus()
        }
      }}>
      <summary className="select-trigger" ref={trigger} aria-label={`产品筛选，${summary}`}>
        <span>{summary}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </summary>
      <div className="select-list" role="group" aria-label="产品筛选">
        <button type="button" className="select-option progress-product-reset" aria-pressed={allProducts}
          onClick={() => onChange([])}>
          全部产品
          {allProducts && <Check size={15} aria-hidden="true" />}
        </button>
        {products.map((product, index) => {
          const checked = selected.includes(product)
          const label = labels.indexOf(labels[index]) === labels.lastIndexOf(labels[index])
            ? labels[index]
            : product
          return (
            <label className="select-option progress-product-option" key={product}>
              <input type="checkbox" checked={checked} onChange={() => onChange(checked
                ? selected.filter((value) => value !== product)
                : [...selected, product])} />
              <span>{label}</span>
            </label>
          )
        })}
      </div>
    </details>
  )
}

function SeriesCard({ series, selected, onSelect, onRemove }: {
  series: Series
  selected?: boolean
  onSelect: () => void
  onRemove?: () => void
}) {
  const { pages } = series
  const cover = pages.find((page) => page.image)
  const generated = pages.filter((page) => page.image).length
  const issues = pages.filter((page) => page.status === "failed" || page.status === "rework").length
  const feedback = pages.filter((page) => page.feedback).length
  const stage = progressStage(series)
  const currentStep = steps.findIndex(([id]) => id === stage)

  return (
    <article className="progress-card" data-selected={selected}>
      <button type="button" className="progress-card-button" onClick={onSelect} aria-pressed={selected}>
        <span className="progress-thumb">
          {cover ? <img loading="lazy" decoding="async" src={imageUrl(series, cover, true)} alt="" /> : <ImageIcon size={19} aria-hidden="true" />}
        </span>
        <span className="progress-card-info">
          {stage !== "delivered" && (
            <>
              <span className="progress-card-steps" data-stage={stage} aria-hidden="true">
                {steps.map(([id, label], index) => (
                  <span key={id} data-state={index < currentStep ? "complete" : index === currentStep ? "current" : "upcoming"}>
                    {label}
                  </span>
                ))}
              </span>
              <span className="sr-only">{progressLabel[stage]}</span>
            </>
          )}
          <strong>{series.name}</strong>
          <span className="progress-card-meta">
            <small>{productName(series.product)}</small>
            {stage === "delivered" && <small className="progress-card-delivered">{progressLabel[stage]}</small>}
          </span>
          {series.summary && <span className="progress-card-summary">{series.summary}</span>}
          {stage === "generating" && <small>出图 {generated}/{pages.length}{issues > 0 && ` · ${issues} 页需处理`}</small>}
          {feedback > 0 && <small className="attention-note">{feedback} 页有修改意见</small>}
        </span>
        {selected !== undefined &&
          <span className="card-check" aria-hidden="true">{selected && <Check size={14} />}</span>}
      </button>
      {onRemove && <button type="button" className="outline-btn progress-card-remove"
        aria-label={`移除「${series.name}」`} onClick={onRemove}>移除</button>}
    </article>
  )
}
