import { useEffect, useRef, useState } from "react"
import { ChevronDown, ImageIcon, Trash2, Workflow } from "lucide-react"
import { CardSelectionButton } from "./CardSelectionButton"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { coverPreviewUrl, imageUrl, pageLabel, productName, progressLabel, progressStage, seriesProgressLabel, type Board, type PlanningDraft, type Series } from "./data"
import { post,type Check } from "./SketchArt"
import { Strip, Storyboard } from "./Storyboard"
import { Select } from "./Select"
import { planningText } from "./AgentTask"
import { GuideButton, type GuideView } from "./OnboardingGuide"
import { PlanningQueue } from "./PlanningQueue"
import "./select.css"
import "./progress.css"

interface Props {
  series: Series[]
  onSelect: (id: string) => void
  onBoardChange: (board: Board) => void
  onSuccess: (message: string, tone?: "success" | "warning") => void
  onNavigate: (view: GuideView) => void
  batches: Board["batches"]
}

const filters = ["all", "planning", "planned", "generating", "review"] as const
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

export function Progress({ series, onSelect, onBoardChange, onSuccess, onNavigate, batches }: Props) {
  const activeSeries = series.filter((item) => progressStage(item) !== "delivered")
  const [filter, setFilter] = useState<ActiveStage>("all")
  const [source, setSource] = useState("")
  const byBatch = new Map(batches.map(batch => [batch.id, batch]))
  function origin(item: Series) {
    if (item.batchId?.startsWith("cover-")) return "灵感创作"
    if (item.batchId?.startsWith("remake-") || byBatch.get(item.batchId ?? "")?.source) return "爆款复刻"
    return "其他"
  }
  const [selectedProducts, setSelectedProducts] = useState<string[]>(() => {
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
    .filter((item) => (!filterDate || item.date === filterDate) && (!source || origin(item) === source))
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
  const byStage: Record<ActiveStage, Series[]> = { all: matching, planning: [], planned: [], generating: [], review: [] }
  for (const item of matching) {
    const stage = progressStage(item)
    if (stage !== "delivered" && stage !== "pending") byStage[stage].push(item)
  }
  const results = byStage[filter]
  const planningQueue = filter === "planning"
  const selectable = results.filter(canRemove)
  const selected = selectable.filter((item) => selectedIds?.has(item.id))
  const waiting = selected.filter(item => progressStage(item) === "pending" && item.planningInput)
  const draftsToGenerate = selected.filter((item) => item.batchId && item.draft)
  const allSelected = selectable.length > 0 && selected.length === selectable.length
  const openDraft = activeSeries.find((item) => item.id === draftId && item.draft)
  const hasFilters = Boolean(activeProducts.length || filterDate || source)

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
    setSource("")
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
      setManualCopy({ label: label + "指令", text })
    }
  }

  async function copyLocation() {
    const text = selected.map(item => {
      const id = item.seriesId ?? item.draft?.seriesId ?? item.planningInput?.seriesId
      return [item.name, item.batchId, id].filter(Boolean).join(" / ")
    }).join("\n")
    try {
      await navigator.clipboard.writeText(text)
      onSuccess("已复制")
    } catch {
      setManualCopy({ label: "定位信息", text })
    }
  }

  async function copyGeneration(items: Series[]) {
    for(const item of items){
      if(!item.draft?.pages.some(p=>typeof p!=="string"&&p.sketch))continue
      try{
        const report=await post<Check[]>("check",JSON.stringify(item.draft))
        const issue=report.findIndex(v=>v.errors.length)
        if(issue>=0){onSuccess(item.name+" 第 "+(issue+1)+" 页 · "+report[issue].errors[0],"warning");return}
      }catch{onSuccess("分镜检查暂时不可用，请检查工作台服务","warning");return}
    }
    await copyInstruction("生成", [
      `请使用本项目的 .agents/skills/lingtu-content-inspiration/SKILL.md，按已保存的策划生成以下 ${items.length} 套图文。`,
      "只处理列出的系列。读取原批次最新草案和商品素材，按项目分镜指南核对无字参考、动作接触、跨页设定和留白，使用共用排字，逐页记录分镜偏差。爆款复刻系列按原案例与已审核草案生成首图。已选封面的系列，重生成清晰首图。有 sketch 的页面以最新草图为准，按保存的画幅和文字框生成，原切片仅参考场景风格，无草图时沿用原构图。首图有商品时按最新商品资料和对应实拍重绘商品；无商品时不传商品资料或图片。有草图时沿用已保存的文字框，无草图时按新首图留白排字。按草案 dependsOn 和 waitOnly 执行 remake_v2 的 schedule，独立页与已选封面一起提交，每页验收后立即调度新就绪页，恢复已有任务避免重提。按已保存的页序、画面、文案和参考素材准备生图提示词，沿用原档案提交或续跑。",
      ...items.map((item) =>
        `- 批次 ${item.batchId} / 系列 ${item.draft?.seriesId}：${item.name} · ${item.product}`),
    ], items.length)
  }

  async function copyPlanning(items: Series[]) {
    await copyInstruction(items.every(item => item.planningInput?.kind === "remake") ? "复刻" : "策划", [planningText(items)], items.length)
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
    <section className="progress" aria-label="任务中心">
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
                  {id === "all" ? "全部" : progressLabel[id]}
                  {count > 0 && <span className="progress-filter-count">{count}</span>}
                </button>
              )
            })}
          </div>
          <div className="progress-tools">
            <div className="progress-date-filter">
              <Select label="任务来源" value={source}
                options={["", "灵感创作", "爆款复刻", "其他"].map(value => ({ value, label: value || "全部来源" }))}
                onChange={value => { setSource(value); resetResults() }} />
            </div>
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
              {selected.some(item => progressStage(item) === "review") && (
                <button type="button" className="outline-btn progress-primary"
                  onClick={() => void copyLocation()}>复制</button>
              )}
              {waiting.length > 0 && (
                <button type="button" className="outline-btn progress-primary"
                  onClick={() => void copyPlanning(waiting)}>复制待接手指令（{waiting.length}）</button>
              )}
              {draftsToGenerate.length > 0 && (
                <button type="button" className="outline-btn progress-primary" disabled={!draftsToGenerate.length}
                  onClick={() => void copyGeneration(draftsToGenerate)}>
                  复制生成指令（{draftsToGenerate.length}）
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
        <PlanningQueue key={JSON.stringify([filter, activeProducts, filterDate, source])} series={results} stage={filter}
          origin={origin} deleting={deleting}
          hasAnyActive={activeSeries.length > 0} hasFilters={hasFilters}
          onNavigate={onNavigate}
          onCopy={(items) => void copyPlanning(items)} onRemove={confirmDelete} />
      ) : results.length ? (
        <div className="progress-list">
          {results.map((item) => (
            <SeriesCard key={item.id} series={item} origin={origin(item)}
              selected={selectedIds && canRemove(item) ? selectedIds.has(item.id) : undefined}
              onSelect={() => {
                if (selectedIds && canRemove(item)) toggleSelected(item.id)
                else if (progressStage(item) === "pending") void copyPlanning([item])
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
            : filter === "all" ? "暂无进行中的任务" : `暂无${progressLabel[filter]}的图文`}</h2>
          {!activeSeries.length && (
            <>
              <p className="empty-hint">
                从创作中心复制指令，发给 Agent 后在这里跟进任务。
              </p>
              <div className="empty-actions">
                <button type="button" className="onboarding-primary-btn" onClick={() => onNavigate("creation-center")}>
                  去创作中心
                </button>
                <GuideButton variant="text" />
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
      {manualCopy && <CoverDetailDialog title={`手动复制${manualCopy.label}`} closeLabel="关闭手动复制"
        onClose={() => setManualCopy(null)}>
        <div className="cover-prompt inspiration-content">
          <textarea aria-label={`${manualCopy.label}`} rows={Math.min(12, manualCopy.text.split("\n").length + 2)}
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
  if (stage === "planned" && draft.pages.every(page => typeof page !== "string")) {
    return <Storyboard series={series} onClose={onClose} update={updatePlanning}
      onBoardChange={onBoardChange} onCopyGeneration={onCopyGeneration}
      reference={planningInput && planningInput.kind !== "remake" ? coverPreviewUrl(planningInput.gridId, planningInput.cell) : undefined} />
  }

  return (
    <CoverDetailDialog title={series.name} subtitle={`${productName(series.product)} · ${seriesProgressLabel(series)}`}
      closeLabel="关闭策划草案" className="progress-draft-dialog" onClose={onClose}>
      <form className="progress-draft-content" onSubmit={(event) => { event.preventDefault(); void save() }}>
        <div className="progress-draft-overview">
          {planningInput?.kind === "remake" && <a href={planningInput.url} target="_blank" rel="noreferrer">查看原案例</a>}
          {planningInput && planningInput.kind !== "remake" && <img className="progress-draft-cover"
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
            <button type="button" className="outline-btn progress-primary" onClick={() => void onCopyGeneration()}>复制生成指令</button>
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

function SeriesCard({ series, origin, selected, onSelect, onToggleSelected, onRemove, deleting }: {
  series: Series
  origin: string
  selected?: boolean
  onSelect: () => void
  onToggleSelected?: () => void
  onRemove?: () => void
  deleting: boolean
}) {
  const { pages } = series
  const cover = pages.find((page) => page.image)
  const input = series.planningInput
  const thumbnail = cover ? imageUrl(series, cover, true) : input && input.kind !== "remake" && coverPreviewUrl(input.gridId, input.cell, true)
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
  const visual = draft?.pages.some(page => typeof page !== "string" && page.sketch)

  return (
    <article className="progress-card" data-selected={selected} data-draft={Boolean(series.draft && (!thumbnail || visual))}>
      <button type="button" className="progress-card-button" onClick={onSelect} aria-pressed={selected}>
        {!visual && (!series.draft || thumbnail) && <span className="progress-thumb">
          {thumbnail ? <img loading="lazy" decoding="async" src={thumbnail} alt="" /> : <ImageIcon size={19} aria-hidden="true" />}
        </span>}
        <span className="progress-card-info">
          {draft ? (
            <>
              <strong>{draft.theme}</strong>
              {visual && <Strip pages={draft.pages} />}
              <span className="progress-card-cover">{draft.cover}</span>
            </>
          ) : (
            <>
              <strong>{series.name}</strong>
              {series.summary && <span className="progress-card-summary">{series.summary}</span>}
              {stage === "generating" && <small>出图 {generated}/{pages.length}{issues > 0 && ` · ${issues} 页需处理`}</small>}
              {problem && <small className="attention-note">第 {problem.number} 页 · {pageLabel[problem.status]} · {problem.submissionError}</small>}
              {pendingLabels && <small className="attention-note">{pendingLabels}</small>}
              {feedback > 0 && <small className="attention-note">{feedback} 页有修改意见</small>}
            </>
          )}
          <span className="progress-card-meta">
            <small>{productName(series.product)}</small>
            <small>{origin} · {seriesProgressLabel(series)}</small>
          </span>
          {stage === "pending" && selected === undefined && <small className="task-copy">重新复制指令</small>}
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
