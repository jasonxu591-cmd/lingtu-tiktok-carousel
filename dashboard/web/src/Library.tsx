import { useEffect, useMemo, useRef, useState } from "react"
import { BookImage, Check, ImageOff, Layers2, Search, Trash2, X } from "lucide-react"
import { imageUrl, productName, seriesUrl, type Board, type Series } from "./data"
import { Select } from "./Select"
import "./library.css"

const pageSize = 24

interface Props {
  series: Series[]
  products: string[]
  product: string
  onProduct: (value: string) => void
  onSelect: (id: string) => void
  onBoardChange: (board: Board) => void
}
export function Library({ series, products, product, onProduct, onSelect, onBoardChange }: Props) {
  const [query, setQuery] = useState("")
  const [date, setDate] = useState("")
  const [limit, setLimit] = useState(pageSize)
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null)
  const [trashTarget, setTrashTarget] = useState<Series[]>([])
  const [trashResult, setTrashResult] = useState("")
  const loadMoreRef = useRef<HTMLDivElement>(null)
  const dates = useMemo(
    () =>
      [...new Set(series.filter((s) => !product || s.product === product).map((s) => s.date))]
        .filter(Boolean)
        .sort()
        .reverse(),
    [series, product]
  )
  const filterDate = dates.includes(date) ? date : ""
  const filtered = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase()
    return series
      .filter(
        (s) =>
          (!product || s.product === product) &&
          (!filterDate || s.date === filterDate) &&
          (!needle || (s.product + " " + s.name).toLocaleLowerCase().includes(needle))
      )
      .sort(
        (a, b) =>
          b.date.localeCompare(a.date) ||
          b.updatedAt.localeCompare(a.updatedAt) ||
          a.name.localeCompare(b.name, "zh-CN")
      )
  }, [series, product, filterDate, query])
  const changed = Boolean(product || filterDate || query)
  const visible = filtered.slice(0, limit)
  const hasMore = limit < filtered.length
  const selectable = filtered.filter((item) => item.trashable)
  const selected = selectable.filter((item) => selectedIds?.has(item.id))
  const allSelected = selectable.length > 0 && selected.length === selectable.length

  useEffect(() => {
    const end = loadMoreRef.current
    if (!hasMore || !end) return
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setLimit((current) => current === limit ? current + pageSize : current)
      }
    }, { rootMargin: "0px 0px 480px" })
    observer.observe(end)
    return () => observer.disconnect()
  }, [hasMore, limit])

  function reset() {
    onProduct("")
    setQuery("")
    setDate("")
    setLimit(pageSize)
    clearSelected()
  }
  function clearSelected() {
    setSelectedIds((ids) => ids && new Set())
  }
  function toggleSelected(id: string) {
    setSelectedIds((ids) => {
      const next = new Set(ids)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  function completeTrash(board: Board, failures: Record<string, string>) {
    onBoardChange(board)
    const failedIds = Object.keys(failures)
    const moved = trashTarget.length - failedIds.length
    const reasons = [...new Set(Object.values(failures))].join("、")
    setTrashResult(failedIds.length
      ? `已移到废纸篓 ${moved} 套，${failedIds.length} 套未移除（${reasons}）`
      : `已将 ${moved} 套成品移到废纸篓`)
    setSelectedIds(failedIds.length ? new Set(failedIds) : null)
    setTrashTarget([])
  }
  return (
    <section className="library" aria-label="成品库">
      <header className="sticky-controls">
        <div className="library-head">
          <div className="library-intro">
            <p>
              已交付 <strong>{series.length}</strong> 套图文
              <span className="library-divider" aria-hidden="true">
                ·
              </span>
              <strong>{series.reduce((sum, s) => sum + s.pages.length, 0)}</strong> 张图片
            </p>
          </div>
          <div className="library-tools">
            <label className="search-box">
              <Search size={16} aria-hidden="true" />
              <input
                type="search"
                aria-label="搜索系列或产品"
                placeholder="搜索系列或产品"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  setLimit(pageSize)
                  clearSelected()
                }}
              />
            </label>
            <div className="filter-row">
              <Select label="产品筛选" value={product}
                options={[{ value: "", label: "全部产品" }, ...products.map((value) => ({ value, label: value }))]}
                onChange={(value) => {
                  onProduct(value)
                  setLimit(pageSize)
                  clearSelected()
                }} />
              <Select label="交付日期筛选" value={filterDate}
                options={[{ value: "", label: "全部日期" }, ...dates.map((value) => ({ value, label: value }))]}
                onChange={(value) => {
                  setDate(value)
                  setLimit(pageSize)
                  clearSelected()
                }} />
              {!selectedIds && selectable.length > 0 && (
                <button type="button" className="outline-btn batch-select-button"
                  onClick={() => { setTrashResult(""); setSelectedIds(new Set()) }}>
                  批量选择
                </button>
              )}
            </div>
          </div>
        </div>
        {(changed || selectedIds) && (
          <div className="library-actions">
            {changed && (
              <div className="filter-summary">
                <span role="status">筛选结果 · {filtered.length} 套</span>
                <button onClick={reset} className="inline-flex items-center gap-1">
                  <X size={14} />
                  清除筛选
                </button>
              </div>
            )}
            {selectedIds && (
              <div className="library-selection">
                <button type="button" className="outline-btn" disabled={!selectable.length}
                  onClick={() => setSelectedIds(new Set(allSelected ? [] : selectable.map((item) => item.id)))}>
                  {allSelected ? "取消全选" : `全选${changed ? "筛选结果" : ""}（${selectable.length}）`}
                </button>
                <span role="status">已选 {selected.length} 套</span>
                <button type="button" className="outline-btn selection-trash" disabled={!selected.length}
                  onClick={() => { setTrashResult(""); setTrashTarget(selected) }}>移到废纸篓</button>
                <button type="button" className="outline-btn" onClick={() => setSelectedIds(null)}>取消</button>
              </div>
            )}
          </div>
        )}
      </header>
      {trashResult && <p className="library-trash-result" role="status">{trashResult}</p>}
      {!visible.length ? (
        <div className="empty">
          <BookImage size={32} />
          <h2>{changed ? "没有匹配的图文" : "暂无已交付图文"}</h2>
          <p>{changed ? "试试其他关键词、产品或日期。" : "完成交付后，成品封面会显示在这里。"}</p>
          {changed && (
            <button className="outline-btn" onClick={reset}>
              重置筛选
            </button>
          )}
        </div>
      ) : (
        <div className="gallery">
          {visible.map((s) => (
            <div className="library-card" key={s.id}>
              <CoverCard series={s} selected={selectedIds && s.trashable ? selectedIds.has(s.id) : undefined}
                onClick={() => selectedIds && s.trashable ? toggleSelected(s.id) : onSelect(s.id)} />
              {s.trashable && !selectedIds && (
                <button type="button" className="card-trash" title="移到废纸篓"
                  aria-label={`将「${s.name}」移到废纸篓`} onClick={() => { setTrashResult(""); setTrashTarget([s]) }}>
                  <Trash2 size={16} aria-hidden="true" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {hasMore && <div className="h-px" ref={loadMoreRef} aria-hidden="true" />}
      {trashTarget.length > 0 && <TrashDialog items={trashTarget} onClose={() => setTrashTarget([])}
        onSuccess={completeTrash} />}
    </section>
  )
}

export function TrashDialog({ items, progress = false, onClose, onSuccess }: {
  items: Series[]
  progress?: boolean
  onClose: () => void
  onSuccess: (board: Board, failures: Record<string, string>) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const batch = items.length > 1
  const [series] = items
  const delivered = items.filter((item) => item.status === "delivered")
  const pending = items.length - delivered.length
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  async function confirm() {
    setBusy(true)
    setError("")
    try {
      const query = new URLSearchParams({ updated_at: series.updatedAt })
      const response = progress
        ? await fetch("/api/progress/remove", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(items.map(({ id, status, updatedAt }) => [id, { status, updatedAt }]))),
          })
        : batch
        ? await fetch("/api/series/trash", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(items.map((item) => [item.id, item.updatedAt]))),
          })
        : await fetch(seriesUrl(series.id) + "/trash?" + query, { method: "POST" })
      const body = await response.json()
      if (response.ok) {
        if (progress || batch) onSuccess(body.board, body.failures)
        else onSuccess(body, {})
      }
      else setError(typeof body.detail === "string" ? body.detail : "移除失败，请重试。")
    } catch {
      setError("移除失败，请刷新后重试。")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog ref={ref} className="trash-dialog" aria-labelledby="trash-title" aria-describedby="trash-description"
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose() }}>
      <h2 id="trash-title">{progress
        ? batch ? `从生成进度移除选中的 ${items.length} 套图文？` : `从生成进度移除「${series.name}」？`
        : batch ? `将选中的 ${items.length} 套图文移到废纸篓？` : "将这套图文移到废纸篓？"}</h2>
      <div id="trash-description">
        {progress && delivered.length > 0 && <p>已交付图文的图片和发布计划仍可在成品库查看。</p>}
        {progress && pending > 0 && <p>未交付图文的任务文件会保留。已提交的生成任务仍会继续。</p>}
        {!progress && <p>
          {batch ? `${delivered.length} 套已交付图文的` : `「${series.name}」的`}
          {delivered.reduce((total, item) => total + item.pages.length, 0)} 张图片和发布计划会一起移走，可在 Finder 的废纸篓中恢复。
        </p>}
      </div>
      {error && <p className="trash-error" role="alert">{error}</p>}
      <div className="trash-actions">
        <button type="button" className="outline-btn" autoFocus disabled={busy} onClick={onClose}>取消</button>
        <button type="button" className="outline-btn trash-confirm" disabled={busy} onClick={() => void confirm()}>
          {busy ? "正在移除…" : progress ? "移除" : "移到废纸篓"}
        </button>
      </div>
    </dialog>
  )
}

function CoverCard({ series, selected, onClick }: { series: Series; selected?: boolean; onClick: () => void }) {
  const page = series.pages.find((p) => p.image)
  return (
    <button type="button" className="cover-card" onClick={onClick} aria-pressed={selected}
      aria-label={selected === undefined ? series.name + "，查看图文" : series.name}>
      <div className="cover-image">
        {page ? (
          <img loading="lazy" decoding="async" src={imageUrl(series, page, true)} alt="" />
        ) : (
          <ImageOff size={28} />
        )}
        {selected !== undefined && (
          <span className="card-check" aria-hidden="true">{selected && <Check size={14} />}</span>
        )}
        <span className="page-count">
          <Layers2 size={13} />
          {series.pages.length} 页
        </span>
      </div>
      <div className="card-info">
        <h2 title={series.name}>{series.name}</h2>
        <div className="card-meta">
          <span title={series.product}>{productName(series.product)}</span>
          <span className="card-meta-dot" aria-hidden="true">
            ·
          </span>
          <time dateTime={series.date}>{series.date.replaceAll("-", ".")}</time>
        </div>
      </div>
    </button>
  )
}
