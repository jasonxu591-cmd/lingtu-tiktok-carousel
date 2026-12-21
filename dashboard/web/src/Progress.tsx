import { useEffect, useRef, useState } from "react"
import { ChevronDown, ImageIcon, Trash2, Workflow } from "lucide-react"
import { CardSelectionButton } from "./CardSelectionButton"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { coverPreviewUrl, imageUrl, pageLabel, productName, progressLabel, progressStage, seriesProgressLabel, type Board, type PlanningDraft, type Series } from "./data"
import { Select } from "./Select"
import { QuickRemakePromptButton, type GuideView } from "./OnboardingGuide"
import { PlanningQueue } from "./PlanningQueue"
import "./select.css"
import "./progress.css"

interface Props {
  series: Series[]
  onSelect: (id: string) => void
  onBoardChange: (board: Board) => void
  onSuccess: (message: string, tone?: "success" | "warning") => void
  onNavigate: (view: GuideView) => void
  onOpenGuide: () => void
  initialBatchId?: string
}

const filters = ["pending", "planning", "planned", "generating", "review"] as const
type ActiveStage = (typeof filters)[number]

async function updatePlanning(path: string, input: object): Promise<Board> {
  const response = await fetch("/api/progress/planning/" + path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  })
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "暂时无法保存策划")
  return body
}

const productFilterKey = "lingtu.progress.selectedProducts"

export function Progress({ series, onSelect, onBoardChange, onSuccess, onNavigate, onOpenGuide, initialBatchId }: Props) {
  const activeSeries = series.filter((item) => progressStage(item) !== "delivered")
  const [filter, setFilter] = useState<ActiveStage>(() => {
    if (initialBatchId) return "pending"
    const stages = new Set(series.map(progressStage))
    return filters.find((stage) => stages.has(stage)) ?? "pending"
  })
  const [selectedProducts, setSelectedProducts] = useState<string[]>(() => {
    if (initialBatchId) return []
    try {
      const stored: unknown = JSON.parse(localStorage.getItem(productFilterKey) ?? "[]")
      return Array.isArray(stored) ? stored.filter((product): product is string => typeof product === "string") : []
    } catch {
      return []
    }
  })
  const [date, setDate] = useState("")
  const [selectedIds, setSelectedIds] = useState<Set<string> | null>(null)
  const [draftId, setDraftId] = useState<string | null>(null)
  const [trashTarget, setTrashTarget] = useState<Series[]>([])
  const [deleting, setDeleting] = useState(false)
  const [trashError, setTrashError] = useState("")
  const [manualCopy, setManualCopy] = useState<{ label: string; text: string } | null>(null)
  const products = [...new Set(activeSeries.map((item) => item.product))]
    .sort((a, b) => productName(a).localeCompare(productName(b), "zh-CN") || a.localeCompare(b))
  const activeProducts = selectedProducts.filter((product) => products.includes(product))
  const productMatches = activeSeries.filter((item) => !activeProducts.length || activeProducts.includes(item.product))
  const dates = [...new Set(productMatches.map((item) => item.date))].filter(Boolean).sort().reverse()
  const filterDate = dates.includes(date) ? date : ""
  const matching = productMatches
    .filter((item) => !filterDate || item.date === filterDate)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
  const byStage: Record<ActiveStage, Series[]> = { pending: [], planning: [], planned: [], generating: [], review: [] }
  for (const item of matching) {
    const stage = progressStage(item)
    if (stage !== "delivered") byStage[stage].push(item)
  }
  const results = byStage[filter]
  const planningQueue = filter === "pending" || filter === "planning"
  const selectable = results.filter(canRemove)
  const selected = selectable.filter((item) => selectedIds?.has(item.id))
  const draftsToGenerate = selected.filter((item) => item.batchId && item.draft)
  const allSelected = selectable.length > 0 && selected.length === selectable.length
  const openDraft = activeSeries.find((item) => item.id === draftId && item.draft)
  const hasFilters = Boolean(activeProducts.length || filterDate)

  function changeProducts(products: string[]) {
    setSelectedProducts(products)
    try {
      if (products.length) localStorage.setItem(productFilterKey, JSON.stringify(products))
      else localStorage.removeItem(productFilterKey)
    } catch {
      // Filtering still works when browser storage is unavailable.
    }
    resetResults()
  }

  function reset() {
    changeProducts([])
    setDate("")
  }

  function resetResults() {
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

  function confirmDelete(items: Series[]) {
    setTrashError("")
    setTrashTarget(items)
  }

  async function deleteSeries() {
    if (deleting || !trashTarget.length) return
    setDeleting(true)
    setTrashError("")
    try {
      const response = await fetch("/api/progress/trash", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(trashTarget.map(({ id, status, updatedAt }) => [id, { status, updatedAt }]))),
      })
      const body = await response.json()
      if (!response.ok) {
        setTrashError(typeof body.detail === "string" ? body.detail : "删除失败，请重试。")
        return
      }
      completeDelete(trashTarget, body.board, body.failures)
      setTrashTarget([])
    } catch {
      setTrashError("删除失败，请刷新后查看结果。")
    } finally {
      setDeleting(false)
    }
  }

  async function copyInstruction(label: string, lines: string[], count: number) {
    if (!count) return
    const text = lines.join("\n")
    try {
      await navigator.clipboard.writeText(text)
      onSuccess(`已复制 ${count} 套的${label}指令，粘贴到 Agent 对话即可开始`)
    } catch {
      setManualCopy({ label, text })
    }
  }

  async function copyGeneration(items: Series[]) {
    await copyInstruction("生成", [
      `请使用本项目的 .agents/skills/lingtu-content-inspiration/SKILL.md，按已保存的策划生成以下 ${items.length} 套图文。`,
      "只处理列出的系列。读取原批次最新草案和商品素材。已有已选封面的系列，用无字切片作构图参考并重生成清晰首图。首图有商品时按最新商品资料和对应实拍重绘商品；无商品时不传商品资料或图片。按每张新首图的构图和留白重新排字，质检后直接续写。按已保存的页序、画面、文案和参考素材准备生图提示词，沿用原档案提交或续跑。",
      ...items.map((item) =>
        `- 批次 ${item.batchId} / 系列 ${item.draft?.seriesId}：${item.name} · ${item.product}`),
    ], items.length)
  }

  async function copyPlanning(items: Series[]) {
    await copyInstruction("策划", [
      `请使用本项目的 .agents/skills/lingtu-remake-planning/SKILL.md，为以下 ${items.length} 套已选封面编写逐页策划。`,
      "只接手列出的批次和系列，匹配少量合适的范式，写回原档案后停在待生成。",
      ...items.map((item) => `- 批次 ${item.batchId} / 系列 ${item.planningInput?.seriesId}：${item.name} · ${item.product}`),
    ], items.length)
  }

  function completeDelete(items: Series[], board: Board, failures: Record<string, string>) {
    onBoardChange(board)
    const failedIds = Object.keys(failures)
    const removedIds = new Set(items.filter((item) => !Object.hasOwn(failures, item.id)).map((item) => item.id))
    const reasons = [...new Set(Object.values(failures))].join("、")
    if (failedIds.length) {
      onSuccess(`已移到废纸篓 ${removedIds.size} 套，${failedIds.length} 套未删除（${reasons}）`, "warning")
    } else {
      onSuccess(`已将 ${removedIds.size} 套图文任务移到废纸篓`)
    }
    setSelectedIds((current) => {
      if (current === selectedIds && !failedIds.length) return null
      return current && new Set([...current].filter((id) => !removedIds.has(id)))
    })
  }

  return (
    <section className="progress" aria-label="生成进度">
      <div className="sticky-controls">
        <div className="progress-toolbar">
          <div className="tabs progress-filters" role="group" aria-label="图文状态筛选">
            {filters.map((id) => {
              const count = byStage[id].length
              return (
                <button type="button" key={id} className={filter === id ? "active" : ""}
                  aria-pressed={filter === id} onClick={() => {
                    if (filter !== id) resetResults()
                    setFilter(id)
                  }}>
                  {progressLabel[id]}
                  {count > 0 && <span className="progress-filter-count">{count}</span>}
                </button>
              )
            })}
          </div>
          <div className="progress-tools">
            {products.length > 0 && (
              <ProductFilter products={products} selected={activeProducts} onChange={changeProducts} />
            )}
            <div className="progress-date-filter">
              <Select label="批次日期" value={filterDate}
                options={[{ value: "", label: "全部日期" }, ...dates.map((value) => ({ value, label: value }))]}
                onChange={(value) => {
                  setDate(value)
                  resetResults()
                }} />
            </div>
            <button type="button" className="outline-btn filter-reset-button" onClick={reset}>重置</button>
          </div>
        </div>
        {!planningQueue && selectedIds && (
          <div className="library-actions progress-selection">
            <span role="status">已选 {selected.length} 套</span>
            <div className="library-selection">
              <button type="button" className="outline-btn" disabled={!selectable.length}
                onClick={() => setSelectedIds(new Set(allSelected ? [] : selectable.map((item) => item.id)))}>
                {allSelected ? "取消全选" : "全选"}
              </button>
              {filter === "planned" && selectable.some((item) => item.draft) && (
                <button type="button" className="outline-btn progress-primary" disabled={!draftsToGenerate.length}
                  onClick={() => void copyGeneration(draftsToGenerate)}>
                  复制指令
                </button>
              )}
              <button type="button" className="outline-btn selection-trash" disabled={deleting || !selected.length}
                aria-haspopup="dialog" onClick={() => confirmDelete(selected)}>删除</button>
              <button type="button" className="outline-btn" onClick={() => setSelectedIds(null)}>取消</button>
            </div>
          </div>
        )}
      </div>
      {planningQueue ? (
        <PlanningQueue key={JSON.stringify([filter, activeProducts, filterDate])} series={results} stage={filter}
          initialBatchId={filter === "pending" ? initialBatchId : undefined} deleting={deleting}
          hasAnyActive={activeSeries.length > 0} hasFilters={hasFilters}
          onNavigate={onNavigate} onNotify={onSuccess}
          onCopy={(items) => void copyPlanning(items)} onRemove={confirmDelete} />
      ) : results.length ? (
        <div className="progress-list">
          {results.map((item) => (
            <SeriesCard key={item.id} series={item}
              selected={selectedIds && canRemove(item) ? selectedIds.has(item.id) : undefined}
              onSelect={() => {
                if (selectedIds && canRemove(item)) toggleSelected(item.id)
                else if (item.draft) setDraftId(item.id)
                else onSelect(item.id)
              }}
              onToggleSelected={canRemove(item) ? () => toggleSelected(item.id) : undefined}
              onRemove={!selectedIds && canRemove(item) ? () => confirmDelete([item]) : undefined}
              deleting={deleting} />
          ))}
        </div>
      ) : (
        <div className="empty">
          <Workflow size={32} />
          <h2>{activeSeries.length && hasFilters ? "暂无符合筛选条件的图文"
            : `暂无${progressLabel[filter]}的图文`}</h2>
          {!activeSeries.length && (
            <>
              <p className="empty-hint">
                在「封面策划」挑好封面加入待策划，或者直接把 TikTok 案例链接发给 Agent 开始复刻，进度会自动同步到这里。
              </p>
              <div className="empty-actions">
                <button type="button" className="onboarding-primary-btn" onClick={() => onNavigate("cover-planning")}>
                  去封面策划挑图
                </button>
                <QuickRemakePromptButton onNotify={onSuccess} />
                <button type="button" className="outline-btn" onClick={onOpenGuide}>
                  查看上手指南
                </button>
              </div>
            </>
          )}
        </div>
      )}
      {trashTarget.length > 0 && <CoverDetailDialog title="确认删除图文任务？" closeLabel="关闭删除确认"
        className="progress-trash-dialog" busy={deleting} onClose={() => setTrashTarget([])}>
        <div className="progress-trash-content">
          <p>点击「保存」后，{trashTarget.length === 1 ? `「${trashTarget[0].name}」` : `所选的 ${trashTarget.length} 套图文任务`}将移到废纸篓。</p>
          {trashError && <p role="alert">{trashError}</p>}
          <div className="trash-actions">
            <button type="button" className="outline-btn" disabled={deleting} onClick={() => setTrashTarget([])}>取消</button>
            <button type="button" className="outline-btn trash-confirm" disabled={deleting}
              onClick={() => void deleteSeries()}>{deleting ? "正在删除…" : "保存"}</button>
          </div>
        </div>
      </CoverDetailDialog>}
      {openDraft && !manualCopy && <PlanningDraftDialog key={openDraft.id} series={openDraft}
        onClose={() => setDraftId(null)} onBoardChange={onBoardChange} onSuccess={onSuccess}
        onCopyGeneration={() => copyGeneration([openDraft])} />}
      {manualCopy && <CoverDetailDialog title={`手动复制${manualCopy.label}指令`} closeLabel="关闭手动复制"
        onClose={() => setManualCopy(null)}>
        <div className="cover-prompt inspiration-content">
          <textarea aria-label={`${manualCopy.label}指令`} rows={Math.min(12, manualCopy.text.split("\n").length + 2)}
            readOnly value={manualCopy.text} onFocus={(event) => event.currentTarget.select()} />
        </div>
      </CoverDetailDialog>}
    </section>
  )
}

const draftColumns = [
  ["purpose", "页面任务"],
  ["visual", "画面"],
  ["copy", "上图文案"],
  ["references", "参考素材"],
] as const

function PlanningDraftDialog({ series, onClose, onBoardChange, onSuccess, onCopyGeneration }: {
  series: Series
  onClose: () => void
  onBoardChange: (board: Board) => void
  onSuccess: (message: string) => void
  onCopyGeneration: () => Promise<void>
}) {
  const { draft, planningInput } = series
  const [edit, setEdit] = useState<PlanningDraft | null>(null)
  const [version, setVersion] = useState<string>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const content = edit ?? draft
  const stage = progressStage(series)

  async function save() {
    if (!edit || saving) return
    setSaving(true)
    setError("")
    try {
      onBoardChange(await updatePlanning(series.id, { version, draft: edit }))
      setEdit(null)
      onSuccess("已保存逐页策划")
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : "暂时无法保存策划")
    } finally {
      setSaving(false)
    }
  }

  if (!content || !draft) return null

  return (
    <CoverDetailDialog title={series.name} subtitle={`${productName(series.product)} · ${seriesProgressLabel(series)}`}
      closeLabel="关闭策划草案" className="progress-draft-dialog" onClose={onClose}>
      <form className="progress-draft-content" onSubmit={(event) => { event.preventDefault(); void save() }}>
        <div className="progress-draft-overview">
          {planningInput && <img className="progress-draft-cover"
            src={coverPreviewUrl(planningInput.gridId, planningInput.cell)} alt="封面" />}
          <div className="progress-draft-summary">
            {(["theme", "cover"] as const).map((key) => (
              <section key={key}>
                <h3>{key === "theme" ? "主题" : "封面思路"}</h3>
                {edit ? <textarea required rows={2} aria-label={key === "theme" ? "主题" : "封面思路"}
                  value={edit[key]} onChange={(event) => setEdit({ ...edit, [key]: event.target.value })} />
                  : <p>{content[key]}</p>}
              </section>
            ))}
            {content.pattern && <dl className="progress-draft-pattern">
              <dt>范式名称</dt><dd>{content.pattern.name}</dd>
              <dt>类型</dt><dd>{content.pattern.type}</dd>
              <dt>范式编号</dt><dd>{content.pattern.id}</dd>
              <dt>选用依据</dt><dd>{content.pattern.reason}</dd>
            </dl>}
          </div>
        </div>
        <section>
          <h3>逐页策划</h3>
          <div className="progress-draft-table-scroll" tabIndex={0} role="region" aria-label="逐页策划表">
            <table className="progress-draft-table">
              <thead><tr><th scope="col">页码</th>{draftColumns.map(([key, label]) => <th key={key} scope="col">{label}</th>)}</tr></thead>
              <tbody>{content.pages.map((page, index) => (
                <tr key={index}>
                  <th scope="row">
                    {index === 0 ? "1 · 封面" : index + 1}
                    {typeof page !== "string" && page.patternRole && <small className="progress-draft-role">{page.patternRole}</small>}
                  </th>
                  {typeof page === "string" ? <td colSpan={4}>
                    {edit ? <textarea required rows={3} aria-label={`第 ${index + 1} 页安排`} value={page}
                      onChange={(event) => setEdit({ ...edit, pages: edit.pages.map((row, n) => n === index ? event.target.value : row) })} />
                      : page}
                  </td> : draftColumns.map(([key, label]) => <td key={key}>
                    {edit ? <textarea required rows={4} aria-label={`第 ${index + 1} 页${label}`} value={page[key]}
                      onChange={(event) => setEdit({ ...edit, pages: edit.pages.map((row, n) => n === index ? { ...page, [key]: event.target.value } : row) })} />
                      : page[key]}
                  </td>)}
                </tr>
              ))}</tbody>
            </table>
          </div>
        </section>
        {error && <p role="alert">{error}</p>}
        <div className="progress-draft-actions">
          {edit ? <>
            <button type="button" className="outline-btn" disabled={saving} onClick={() => { setEdit(null); setError("") }}>取消编辑</button>
            <button type="submit" className="outline-btn progress-primary" disabled={saving}>{saving ? "正在保存…" : "保存策划"}</button>
          </> : <>
            <button type="button" className="outline-btn" onClick={() => { setEdit(draft); setVersion(series.draftVersion) }}>编辑策划</button>
            <button type="button" className="outline-btn progress-primary" onClick={() => void onCopyGeneration()}>复制指令</button>
          </>}
        </div>
      </form>
    </CoverDetailDialog>
  )
}

function canRemove(series: Series) {
  return Boolean(series.batchId)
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

function SeriesCard({ series, selected, onSelect, onToggleSelected, onRemove, deleting }: {
  series: Series
  selected?: boolean
  onSelect: () => void
  onToggleSelected?: () => void
  onRemove?: () => void
  deleting: boolean
}) {
  const { pages } = series
  const cover = pages.find((page) => page.image)
  const input = series.planningInput
  const thumbnail = cover ? imageUrl(series, cover, true) : input && coverPreviewUrl(input.gridId, input.cell, true)
  const generated = pages.filter((page) => page.image).length
  const problem = pages.find(page => page.submissionError)
  const pendingLabels = (["rate_limited", "waiting", "unconfirmed"] as const).map(status => {
    const count = pages.filter(page => page.status === status).length
    return count ? `${count} 页${pageLabel[status]}` : ""
  }).filter(Boolean).join(" · ")
  const issues = pages.filter((page) => page.status === "failed" || page.status === "rework").length
  const feedback = pages.filter((page) => page.feedback).length
  const stage = progressStage(series)
  const draft = stage === "planned" ? series.draft : undefined

  return (
    <article className="progress-card" data-selected={selected} data-draft={Boolean(series.draft && !thumbnail)}>
      <button type="button" className="progress-card-button" onClick={onSelect} aria-pressed={selected}>
        {(!series.draft || thumbnail) && <span className="progress-thumb">
          {thumbnail ? <img loading="lazy" decoding="async" src={thumbnail} alt="" /> : <ImageIcon size={19} aria-hidden="true" />}
        </span>}
        <span className="progress-card-info">
          {draft ? (
            <>
              <strong>{draft.theme}</strong>
              <span className="progress-card-cover">{draft.cover}</span>
            </>
          ) : (
            <>
              <span className="sr-only">{seriesProgressLabel(series)}</span>
              <strong>{series.name}</strong>
              <span className="progress-card-meta">
                <small>{productName(series.product)}</small>
                {(input || series.draft) && <small>{seriesProgressLabel(series)}</small>}
              </span>
              {series.summary && <span className="progress-card-summary">{series.summary}</span>}
              {stage === "generating" && <small>出图 {generated}/{pages.length}{issues > 0 && ` · ${issues} 页需处理`}</small>}
              {problem && <small className="attention-note">第 {problem.number} 页 · {pageLabel[problem.status]} · {problem.submissionError}</small>}
              {pendingLabels && <small className="attention-note">{pendingLabels}</small>}
              {feedback > 0 && <small className="attention-note">{feedback} 页有修改意见</small>}
            </>
          )}
        </span>
      </button>
      {onToggleSelected && (
        <CardSelectionButton label={`勾选「${series.name}」`} checked={selected ?? false}
          onToggle={onToggleSelected} />
      )}
      {onRemove && <button type="button" disabled={deleting}
        className="outline-btn progress-card-remove"
        aria-label={`删除「${series.name}」`} title="删除" aria-haspopup="dialog" onClick={onRemove}>
        <Trash2 size={14} aria-hidden="true" />
      </button>}
    </article>
  )
}
