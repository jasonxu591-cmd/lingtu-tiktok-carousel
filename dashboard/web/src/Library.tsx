import { useEffect, useMemo, useRef, useState } from "react"
import { BookImage, ImageOff, Layers2, Search, Send, Tag, Trash2 } from "lucide-react"
import { CardSelectionButton } from "./CardSelectionButton"
import { imageUrl, productName, seriesUrl, type Board, type Series } from "./data"
import type { GuideView } from "./OnboardingGuide"
import { Select } from "./Select"
import "./library.css"

const pageSize = 24

interface Props {
  series: Series[]
  products: string[]
  product: string
  onProduct: (value: string) => void
  onSelect: (id: string) => void
  onPublish: (seriesIds: string[]) => void
  onNotify: (message: string, tone?: "success" | "warning") => void
  onNavigate: (view: GuideView) => void
  onBoardChange: (board: Board) => void
}
export function Library({ series, products, product, onProduct, onSelect, onPublish, onNotify, onNavigate, onBoardChange }: Props) {
  const [query, setQuery] = useState("")
  const [date, setDate] = useState("")
  const [limit, setLimit] = useState(pageSize)
  const [selectedIds, setSelectedIds] = useState(() => new Set<string>())
  const [trashTarget, setTrashTarget] = useState<Series[]>([])
  const [labelTarget, setLabelTarget] = useState<Series | null>(null)
  const [copying, setCopying] = useState(false)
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
          (b.archivedAt ?? b.updatedAt).localeCompare(a.archivedAt ?? a.updatedAt) ||
          a.name.localeCompare(b.name, "zh-CN") ||
          a.id.localeCompare(b.id)
      )
  }, [series, product, filterDate, query])
  const changed = Boolean(product || filterDate || query)
  const visible = filtered.slice(0, limit)
  const hasMore = limit < filtered.length
  const selectable = filtered.filter((item) => item.trashable)
  const selected = selectable.filter((item) => selectedIds.has(item.id))
  const selecting = selected.length > 0
  const allSelected = selected.length === selectable.length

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
    setSelectedIds(new Set())
  }
  function toggleSelected(id: string) {
    setSelectedIds((ids) => {
      const next = new Set(ids)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }
  async function copySelected() {
    setCopying(true)
    try {
      const response = await fetch("/api/series/copy", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(selected.map((item) => item.id)),
      })
      if (!response.ok) {
        const problem = await response.json().catch(() => null)
        onNotify(typeof problem?.detail === "string" ? problem.detail : "暂时无法复制成品，请重试", "warning")
        return
      }
      const { count } = await response.json()
      onNotify(`已复制 ${count} 套成品的路径，可粘贴到对话`)
    } catch {
      onNotify("暂时无法复制成品，请重试", "warning")
    } finally {
      setCopying(false)
    }
  }
  function completeTrash(board: Board, failures: Record<string, string>) {
    onBoardChange(board)
    const failedIds = new Set(Object.keys(failures))
    const removedIds = new Set(trashTarget.filter((item) => !failedIds.has(item.id)).map((item) => item.id))
    const reasons = [...new Set(Object.values(failures))].join("、")
    if (failedIds.size) {
      onNotify(`已移到废纸篓 ${removedIds.size} 套，${failedIds.size} 套未移除（${reasons}）`, "warning")
    } else {
      onNotify(`已将 ${removedIds.size} 套成品移到废纸篓`)
    }
    setSelectedIds((ids) => new Set([...ids].filter((id) => !removedIds.has(id))))
    setTrashTarget([])
  }
  return (
    <section className="library" aria-label="交付内容">
      <header className="sticky-controls">
        <div className="library-head">
          <div className="library-intro flex flex-wrap items-center gap-3">
            <button className="outline-btn" onClick={() => onNavigate("auto-publishing")}>自动发布管理</button>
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
              <button type="button" className="outline-btn filter-reset-button" onClick={reset}>重置</button>
            </div>
          </div>
        </div>
        {(changed || selecting) && (
          <div className="library-actions">
            {selecting && <span className="library-selection-count" role="status">已选 {selected.length} 套</span>}
            {changed && (
              <div className="filter-summary">
                <span role="status">筛选结果 · {filtered.length} 套</span>
              </div>
            )}
            {selecting && (
              <div className="library-selection">
                <button type="button" className="ap-primary-btn" disabled={copying}
                  onClick={() => onPublish(selected.map((item) => item.id))}>
                  <Send size={14} aria-hidden="true" />
                  自动发布
                </button>
                <button type="button" className="outline-btn" disabled={copying}
                  title="复制所选成品的完整路径，每套一行" onClick={() => void copySelected()}>
                  {copying ? "正在复制…" : "复制"}
                </button>
                <button type="button" className="outline-btn"
                  onClick={() => setSelectedIds(new Set(allSelected ? [] : selectable.map((item) => item.id)))}>
                  {allSelected ? "取消全选" : changed ? "全选筛选结果" : "全选"}
                </button>
                <button type="button" className="outline-btn selection-trash" disabled={copying}
                  onClick={() => setTrashTarget(selected)}>移到废纸篓</button>
                <button type="button" className="outline-btn" onClick={clearSelected}>取消</button>
              </div>
            )}
          </div>
        )}
      </header>
      {!visible.length ? (
        <div className="empty">
          <BookImage size={32} />
          <h2>{changed ? "没有匹配的图文" : "暂无已交付图文"}</h2>
          <p className="empty-hint">
            {changed
              ? "试试其他关键词、产品或日期。"
              : "生成并验收通过的图文会自动归档到这里，支持批量复制路径或一键自动发布到 TikTok。"}
          </p>
          {!changed && (
            <div className="empty-actions">
              <button type="button" className="onboarding-primary-btn" onClick={() => onNavigate("progress")}>
                查看任务中心
              </button>
              <button type="button" className="outline-btn" onClick={() => onNavigate("creation-center")}>
                去创作中心
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="gallery">
          {visible.map((s) => (
            <div className="library-card" key={s.id}>
              <CoverCard series={s} selected={selecting && s.trashable ? selectedIds.has(s.id) : undefined}
                onClick={() => selecting && s.trashable ? toggleSelected(s.id) : onSelect(s.id)} />
              {s.trashable && (
                <CardSelectionButton label={`勾选「${s.name}」`} checked={selectedIds.has(s.id)}
                  onToggle={() => toggleSelected(s.id)} />
              )}
              <button type="button" className={s.trashable ? "card-label has-trash" : "card-label"}
                title={s.label ? "编辑标签" : "打标签"}
                aria-label={`${s.label ? "编辑" : "添加"}「${s.name}」的标签`}
                onClick={() => setLabelTarget(s)}>
                <Tag size={15} aria-hidden="true" />
              </button>
              {s.trashable && (
                <button type="button" className="card-trash" title="移到废纸篓"
                  aria-label={`将「${s.name}」移到废纸篓`} onClick={() => setTrashTarget([s])}>
                  <Trash2 size={16} aria-hidden="true" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      {hasMore && <div className="h-px" ref={loadMoreRef} aria-hidden="true" />}
      {labelTarget && <LabelDialog series={labelTarget} onClose={() => setLabelTarget(null)}
        onSave={(board) => {
          onBoardChange(board)
          setLabelTarget(null)
        }} />}
      {trashTarget.length > 0 && <TrashDialog items={trashTarget} onClose={() => setTrashTarget([])}
        onSuccess={completeTrash} />}
    </section>
  )
}

function LabelDialog({ series, onClose, onSave }: {
  series: Series
  onClose: () => void
  onSave: (board: Board) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [label, setLabel] = useState(series.label ?? "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])

  async function save(value: string) {
    setBusy(true)
    setError("")
    try {
      const response = await fetch(seriesUrl(series.id) + "/label", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: value.trim() }),
      })
      if (!response.ok) {
        const problem = await response.json().catch(() => null)
        setError(typeof problem?.detail === "string" ? problem.detail : "暂时无法保存标签，请重试")
        return
      }
      onSave(await response.json())
    } catch {
      setError("暂时无法保存标签，请重试")
    } finally {
      setBusy(false)
    }
  }

  return (
    <dialog className="label-dialog" ref={ref} aria-labelledby="delivery-label-title"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) onClose()
      }}>
      <h2 id="delivery-label-title">{series.label ? "编辑标签" : "打标签"}</h2>
      <p>{series.name}</p>
      <form onSubmit={(event) => {
        event.preventDefault()
        if (!busy && label.trim()) void save(label)
      }}>
        <input value={label} onChange={(event) => setLabel(event.target.value)} maxLength={24}
          aria-label="标签名称" placeholder="输入标签名称" autoFocus disabled={busy} />
        {error && <p className="label-error" role="alert">{error}</p>}
        <div className="label-actions">
          {series.label && <button type="button" className="outline-btn label-remove" disabled={busy}
            onClick={() => void save("")}>移除标签</button>}
          <button type="button" className="outline-btn" disabled={busy} onClick={onClose}>取消</button>
          <button type="submit" className="outline-btn label-save" disabled={busy || !label.trim()}>
            {busy ? "保存中…" : "保存"}
          </button>
        </div>
      </form>
    </dialog>
  )
}

function TrashDialog({ items, onClose, onSuccess }: {
  items: Series[]
  onClose: () => void
  onSuccess: (board: Board, failures: Record<string, string>) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const batch = items.length > 1
  const [series] = items
  const delivered = items.filter((item) => item.status === "delivered")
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
      const response = batch
        ? await fetch("/api/series/trash", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(Object.fromEntries(items.map((item) => [item.id, item.updatedAt]))),
          })
        : await fetch(seriesUrl(series.id) + "/trash?" + query, { method: "POST" })
      const body = await response.json()
      if (response.ok) {
        if (batch) onSuccess(body.board, body.failures)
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
      <h2 id="trash-title">{batch ? `将选中的 ${items.length} 套图文移到废纸篓？` : "将这套图文移到废纸篓？"}</h2>
      <div id="trash-description">
        <p>
          {batch ? `${delivered.length} 套已交付图文的` : `「${series.name}」的`}
          {delivered.reduce((total, item) => total + item.pages.length, 0)} 张图片和发布计划会一起移走，可在 Finder 的废纸篓中恢复。
        </p>
      </div>
      {error && <p className="trash-error" role="alert">{error}</p>}
      <div className="trash-actions">
        <button type="button" className="outline-btn" autoFocus disabled={busy} onClick={onClose}>取消</button>
        <button type="button" className="outline-btn trash-confirm" disabled={busy} onClick={() => void confirm()}>
          {busy ? "正在移除…" : "移到废纸篓"}
        </button>
      </div>
    </dialog>
  )
}

function CoverCard({ series, selected, onClick }: { series: Series; selected?: boolean; onClick: () => void }) {
  const page = series.pages.find((p) => p.image)
  const cardLabel = selected === undefined ? series.name + "，查看图文" : series.name
  return (
    <button type="button" className="cover-card" onClick={onClick} aria-pressed={selected}
      aria-label={series.label ? `${cardLabel}，标签：${series.label}` : cardLabel}>
      <div className="cover-image">
        {page ? (
          <img loading="lazy" decoding="async" src={imageUrl(series, page, true)} alt="" />
        ) : (
          <ImageOff size={28} />
        )}
        {series.label && <span className="delivery-label" title={series.label}>{series.label}</span>}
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
