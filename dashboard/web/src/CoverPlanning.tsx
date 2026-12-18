import { useEffect, useMemo, useState, type Dispatch, type SetStateAction } from "react"
import { Copy, Plus, Search, Trash2 } from "lucide-react"
import { CardSelectionButton } from "./CardSelectionButton"
import useSWR, { useSWRConfig } from "swr"
import { CoverDetailDialog } from "./CoverDetailDialog"
import type { GuideView } from "./OnboardingGuide"
import { Select } from "./Select"
import { coverPreviewUrl, coverGridUrl, type Board } from "./data"
import "./cover-planning.css"

const storageKey = "lingtu.cover-planning.groups"
const legacyKey = "lingtu.cover-planning.form"
const productFilterKey = "lingtu.cover-planning.selectedProduct"
const ideaTemplates = [
  { label: "日常场景", text: "围绕买家日常会用到这款商品的时刻做封面，试几种典型场景，让人一眼看出它在什么情况下派得上用场。" },
  { label: "卖点特写", text: "从商品素材里挑最值得看的细节，用不同角度、距离和光线做特写，让买家看清它特别在哪里。" },
  { label: "买家疑问", text: "从买家下单前最常问的问题切入，每张封面聚焦一个问题，用画面给出线索，并让后续图文有内容可讲。" },
  { label: "第一眼好奇", text: "用不同的构图和简短提问做封面，先让人看见一个有趣的细节，再留下一个想翻页看答案的问题。" },
]
const maxIdeaLength = 4000
type PlanningForm = { product: string; idea: string }
type PlanningDraft = PlanningForm & { id: string; createdAt?: string; existing?: true }
type PlanningGroup = PlanningForm & { id: string; createdAt: string; removedCells?: number[] }
type Grid = { cells: number[]; codes: Record<number, string> }
type CoverRef = { group: PlanningGroup; cell: number; code: string }

const cellKey = ({ group, cell }: Pick<CoverRef, "group" | "cell">) => `${group.id}:${cell}`
const cellNumber = (cell: number) => String(cell).padStart(2, "0")
const candidateGridUrl = (id: string) => coverGridUrl(id) + "?candidates=true"
const matchesSearch = (query: string, product: string, code = "") =>
  product.toLowerCase().includes(query) || code.toLowerCase().includes(query)

function isPlanningForm(value: unknown): value is PlanningForm & { id: string } {
  return typeof value === "object" && value !== null && "id" in value && typeof value.id === "string" &&
    /^[0-9a-f]{32}$/.test(value.id) && "product" in value && typeof value.product === "string" &&
    "idea" in value && typeof value.idea === "string"
}

function restoreGroups(): PlanningGroup[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "[]")
    const groups = Array.isArray(stored) ? stored.filter((entry): entry is PlanningGroup =>
      isPlanningForm(entry) && "createdAt" in entry && typeof entry.createdAt === "string") : []
    const legacy: unknown = JSON.parse(sessionStorage.getItem(legacyKey) ?? "null")
    if (isPlanningForm(legacy) && (legacy.product || legacy.idea || ("waiting" in legacy && legacy.waiting)) &&
      !groups.some((group) => group.id === legacy.id)) {
      return [{ ...legacy, createdAt: new Date().toISOString() }, ...groups]
    }
    return groups
  } catch {
    return []
  }
}

async function readResponse<T>(response: Response, fallback: string): Promise<T> {
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) throw new Error(typeof data?.detail === "string" ? data.detail : fallback)
  return data
}

async function fetchGrid(url: string): Promise<Grid | null> {
  const response = await fetch(url, { cache: "no-store" })
  return response.status === 404 ? null : readResponse<Grid>(response, "暂时无法读取封面合集")
}

async function copyTask(task: Promise<string>) {
  if (typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {
    const data = task.then((text) => new Blob([text], { type: "text/plain" }))
    // Clipboard permission can fail before the browser reads the item.
    void data.catch(() => {})
    try {
      await navigator.clipboard.write([new ClipboardItem({
        "text/plain": data,
      })])
      return
    } catch {
      // Fall back to the text-only clipboard API.
    }
  }
  await navigator.clipboard.writeText(await task)
}

export function CoverPlanning({ board, onSuccess, onEnter, onNavigate }: {
  board?: Board
  onSuccess: (message: string, tone?: "success" | "warning") => void
  onEnter: (board: Board, count: number) => Promise<void>
  onNavigate: (view: GuideView) => void
}) {
  const [groups, setGroups] = useState(restoreGroups)
  const [query, setQuery] = useState("")
  const [savedProduct, setProductFilter] = useState(() => {
    try {
      return localStorage.getItem(productFilterKey) ?? ""
    } catch {
      return ""
    }
  })
  const [draft, setDraft] = useState<PlanningDraft | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState("")
  const [gridsByGroup, setGridsByGroup] = useState<Record<string, Grid>>({})
  const [selection, setSelection] = useState<Set<string> | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<CoverRef[]>([])
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState("")
  const { mutate: mutateGrid } = useSWRConfig()
  const [manualCopy, setManualCopy] = useState("")
  const [manualPrompt, setManualPrompt] = useState("")
  const [entering, setEntering] = useState<string | null>(null)
  const [choosingGroup, setChoosingGroup] = useState(false)
  const { data: products, error: productError, mutate: retryProducts } = useSWR("/api/local-products", async (url) =>
    readResponse<{ products: string[] }>(await fetch(url), "暂时无法读取产品素材"))
  const { data: storedGroups } = useSWR("/api/cover-planning", async (url) =>
    readResponse<{ groups: PlanningGroup[] }>(await fetch(url, { cache: "no-store" }), "暂时无法读取封面策划"))

  useEffect(() => {
    try {
      localStorage.setItem(storageKey, JSON.stringify(groups))
      sessionStorage.removeItem(legacyKey)
    } catch {
      // The current page keeps its batches in memory.
    }
  }, [groups])

  useEffect(() => {
    try {
      if (savedProduct) localStorage.setItem(productFilterKey, savedProduct)
      else localStorage.removeItem(productFilterKey)
    } catch {
      // The current view still keeps the filter in memory.
    }
  }, [savedProduct])

  const search = query.trim().toLowerCase()
  const catalog = useMemo(() => {
    const byId = new Map(groups.map((group) => [group.id, group]))
    for (const remote of storedGroups?.groups ?? []) {
      if (!isPlanningForm(remote) || typeof remote.createdAt !== "string") continue
      const local = byId.get(remote.id)
      byId.set(remote.id, local ? { ...local, createdAt: remote.createdAt } : remote)
    }
    return [...byId.values()]
  }, [groups, storedGroups])
  const enteredCells = new Set((board?.series ?? []).flatMap((item) =>
    item.planningInput ? [`${item.planningInput.gridId}:${item.planningInput.cell}`] : []))
  const filterProducts = [...new Set(catalog.map(({ product }) => product).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, "zh-CN", { numeric: true }))
  const productFilter = filterProducts.includes(savedProduct) ? savedProduct : ""
  const pendingGroups = catalog.filter((group) => !productFilter || group.product === productFilter)
    .sort((a, b) => Date.parse(b.createdAt) - Date.parse(a.createdAt))
  const covers = pendingGroups.flatMap((group) => {
    const grid = gridsByGroup[group.id]
    return grid?.cells.filter((cell) => !group.removedCells?.includes(cell) &&
      !enteredCells.has(`${group.id}:${cell}`) &&
      matchesSearch(search, group.product, grid.codes[cell]))
      .map((cell) => ({ group, cell, code: grid.codes[cell] })) ?? []
  })
  const hasResults = covers.length > 0 ||
    pendingGroups.some((group) => !gridsByGroup[group.id] && matchesSearch(search, group.product))
  const selected = covers.filter((cover) => selection?.has(cellKey(cover)))
  const planningGroups = pendingGroups.flatMap((group) => {
    if (!group.product) return []
    const items = selected.filter((cover) => cover.group.id === group.id)
    return items.length ? [{ group, items }] : []
  })

  function toggleCover(cover: CoverRef) {
    setSelection((current) => {
      const next = new Set(current)
      const key = cellKey(cover)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next.size ? next : null
    })
  }

  async function copyCovers(items: CoverRef[]) {
    const text = items.map(({ group, cell, code }) => [
      group.product && `产品素材：产品素材/${group.product}/`,
      `${code}：.dashboard/cover-grids/${group.id}/${cellNumber(cell)}.jpg`,
    ].filter(Boolean).join("\n")).join("\n\n")
    try {
      await navigator.clipboard.writeText(text)
      onSuccess(`已复制 ${items.length} 张封面的定位信息`)
    } catch {
      setManualCopy(text)
    }
  }

  function confirmDelete(items: CoverRef[]) {
    setDeleteError("")
    setDeleteTarget(items)
  }

  async function deleteCovers() {
    if (deleting) return
    setDeleting(true)
    setDeleteError("")
    const byGroup = new Map<string, CoverRef[]>()
    for (const cover of deleteTarget) {
      const items = byGroup.get(cover.group.id) ?? []
      items.push(cover)
      byGroup.set(cover.group.id, items)
    }
    const fallback = "暂时无法移到废纸篓，请重试"
    const results = await Promise.all([...byGroup].map(async ([id, items]) => {
      try {
        const response = await fetch(coverGridUrl(id) + "/trash", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ cells: items.map(({ cell }) => cell) }),
        })
        if (response.status === 404 || response.status === 409) void mutateGrid(candidateGridUrl(id))
        const { removed } = await readResponse<{ removed: number[] }>(response, fallback)
        if (removed.length) {
          await mutateGrid<Grid | null>(candidateGridUrl(id), (grid) => grid && ({
            ...grid, cells: grid.cells.filter((cell) => !removed.includes(cell)),
          }), { revalidate: false })
        }
        return { removed: items.filter(({ cell }) => removed.includes(cell)), error: removed.length < items.length ? fallback : "" }
      } catch (cause) {
        return { removed: [], error: cause instanceof Error ? cause.message : fallback }
      }
    }))
    const removedKeys = new Set(results.flatMap(({ removed }) => removed.map(cellKey)))
    setSelection((current) => {
      const remaining = new Set([...(current ?? [])].filter((key) => !removedKeys.has(key)))
      return remaining.size ? remaining : null
    })
    const remaining = deleteTarget.filter((cover) => !removedKeys.has(cellKey(cover)))
    setDeleteTarget(remaining)
    if (remaining.length) {
      const reasons = [...new Set(results.map(({ error }) => error).filter(Boolean))].join("；")
      setDeleteError(`${remaining.length} 张封面移除失败。${reasons}`)
    }
    setDeleting(false)
    if (removedKeys.size) onSuccess(`已将 ${removedKeys.size} 张候选封面移到废纸篓`)
  }

  async function enter(group: PlanningGroup, cells: number[]) {
    setChoosingGroup(false)
    setEntering(group.id)
    try {
      const response = await fetch(coverGridUrl(group.id) + "/enter", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product: group.product, idea: group.idea, cells }),
      })
      if (response.status === 404 || response.status === 409) void mutateGrid(candidateGridUrl(group.id))
      const { board, added } = await readResponse<{ board: Board; added: number }>(response, "暂时无法登记策划")
      await mutateGrid<Grid | null>(candidateGridUrl(group.id), (grid) => grid && ({
        ...grid, cells: grid.cells.filter((cell) => !cells.includes(cell)),
      }), { revalidate: false })
      await onEnter(board, added)
      const sent = new Set(cells.map((cell) => `${group.id}:${cell}`))
      setSelection((current) => {
        const remaining = new Set([...(current ?? [])].filter((key) => !sent.has(key)))
        return remaining.size ? remaining : null
      })
    } catch (cause) {
      onSuccess(cause instanceof Error ? cause.message : "暂时无法登记策划", "warning")
    } finally {
      setEntering(null)
    }
  }

  async function saveGroup() {
    if (saving || !draft || !products?.products.includes(draft.product)) return
    if (draft.existing) {
      const next = { id: draft.id, product: draft.product, idea: draft.idea.trim(),
        createdAt: draft.createdAt ?? new Date().toISOString() }
      setGroups((current) => current.some((group) => group.id === draft.id)
        ? current.map((group) => group.id === draft.id ? { ...group, product: next.product, idea: next.idea } : group)
        : [next, ...current])
      if (productFilter && productFilter !== draft.product) {
        setProductFilter(draft.product)
        setSelection(null)
      }
      setDraft(null)
      return
    }
    const group = { id: draft.id, product: draft.product, idea: draft.idea.trim(),
      createdAt: new Date().toISOString() }
    setSaving(true)
    setSaveError("")
    const task = fetch(coverGridUrl(group.id) + "/request", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ product: group.product, idea: group.idea }),
    }).then((response) => readResponse<{ taskFile: string }>(response, "暂时无法保存封面任务"))
      .then(({ taskFile }) => `请使用本项目的 .agents/skills/lingtu-cover-grid/SKILL.md（「封面合集」技能），处理「${group.product}」的封面任务。\n任务文件：${taskFile}`)
    const copied = copyTask(task).then(() => true, () => false)
    try {
      const text = await task
      setGroups((current) => [group, ...current])
      setQuery("")
      if (productFilter) setProductFilter(group.product)
      setSelection(null)
      setDraft(null)
      window.scrollTo(0, 0)
      if (await copied) onSuccess("已复制封面任务，粘贴到 Agent 对话即可")
      else setManualPrompt(text)
    } catch (cause) {
      setSaveError(cause instanceof Error ? cause.message : "暂时无法保存封面任务")
    } finally {
      setSaving(false)
    }
  }

  return <div className="main-inner cover-planning" data-selecting={selected.length > 0}>
    <header className="sticky-controls">
      <div className="cover-planning-toolbar cover-planning-header">
        <label className="search-box cover-planning-search">
          <Search size={16} aria-hidden="true" />
          <input type="search" aria-label="搜索封面编号或产品" placeholder="搜索封面编号或产品"
            value={query} disabled={entering !== null} onChange={(event) => {
              setQuery(event.target.value)
              setSelection(null)
            }} />
        </label>
        <div className="cover-planning-create-tools">
          <Select label="产品筛选" value={productFilter} disabled={entering !== null || !filterProducts.length}
            options={[{ value: "", label: "全部产品" }, ...filterProducts.map((name) => ({ value: name, label: name }))]}
            onChange={(value) => {
              setProductFilter(value)
              setSelection(null)
            }} />
          <button type="button" className="soft-accent-btn" aria-haspopup="dialog"
            disabled={saving} onClick={() => {
              setSaveError("")
              setDraft({ id: crypto.randomUUID().replaceAll("-", ""), product: productFilter, idea: "" })
            }}><Plus size={15} aria-hidden="true" /> 新建一组</button>
        </div>
      </div>
      {selected.length > 0 && (
        <div className="library-actions cover-planning-selection">
          <span role="status">已选 {selected.length} 张</span>
          <div className="library-selection">
            <button type="button" className="outline-btn cover-planning-enter"
              disabled={entering !== null || !planningGroups.length} aria-haspopup={planningGroups.length > 1 ? "dialog" : undefined}
              onClick={() => {
                if (planningGroups.length > 1) setChoosingGroup(true)
                else if (planningGroups[0]) void enter(planningGroups[0].group, planningGroups[0].items.map(({ cell }) => cell))
              }}>{entering ? "正在登记…" : "加入待策划"}</button>
            <button type="button" className="outline-btn" disabled={entering !== null || !selected.length}
              onClick={() => void copyCovers(selected)}>复制</button>
            <button type="button" className="outline-btn selection-trash" disabled={entering !== null || !selected.length}
              onClick={() => confirmDelete(selected)}>删除</button>
            <button type="button" className="outline-btn" disabled={entering !== null} onClick={() => setSelection(null)}>取消</button>
          </div>
        </div>
      )}
    </header>
    {pendingGroups.map((group) => (
      <PlanningGridSource key={group.id} id={group.id} showError={matchesSearch(search, group.product)}
        reportGrid={setGridsByGroup} />
    ))}
    {!hasResults && (
      <div className="empty">
        {search || productFilter ? (
          <p>没有匹配的封面。</p>
        ) : products && products.products.length === 0 ? (
          <>
            <h2>先准备一个产品素材</h2>
            <p className="empty-hint">
              封面策划需要基于产品库里的商品参考图生成 16 张候选封面。先在产品库导入商品素材，再来新建第一组封面。
            </p>
            <div className="empty-actions">
              <button type="button" className="onboarding-primary-btn" onClick={() => onNavigate("product-library")}>
                去产品库准备素材
              </button>
            </div>
          </>
        ) : (
          <>
            <h2>还没有候选封面</h2>
            <p className="empty-hint">
              选一个产品「新建一组」，把自动复制的任务粘贴到 Agent 对话，即可一次生成 16 张候选封面；挑中喜欢的再加入待策划。
            </p>
            <div className="empty-actions">
              <button type="button" className="onboarding-primary-btn" disabled={saving} onClick={() => {
                setSaveError("")
                setDraft({ id: crypto.randomUUID().replaceAll("-", ""), product: productFilter, idea: "" })
              }}>
                <Plus size={16} aria-hidden="true" />
                新建一组封面
              </button>
            </div>
          </>
        )}
      </div>
    )}
    {covers.length > 0 && <section className="gallery" aria-label="候选封面">
      {covers.map((cover) => (
        <PlanningCover key={cellKey(cover)} cover={cover}
          checked={selection?.has(cellKey(cover)) ?? false} locked={entering !== null}
          onToggle={() => toggleCover(cover)}
          onCopy={() => void copyCovers([cover])} onDelete={() => confirmDelete([cover])}
          onChooseProduct={() => { setSaveError(""); setDraft({ ...cover.group, existing: true }) }} />
      ))}
    </section>}
    {choosingGroup && <CoverDetailDialog title="选择要加入待策划的批次" closeLabel="关闭批次选择"
      className="cover-planning-dialog" onClose={() => setChoosingGroup(false)}>
      <div className="cover-planning-dialog-body cover-planning-batch-options">
        {planningGroups.map(({ group, items }) => (
          <button key={group.id} type="button" className="outline-btn" onClick={() => void enter(group, items.map(({ cell }) => cell))}>
            {group.product} · {items[0].code} · 已选 {items.length} 张
          </button>
        ))}
      </div>
    </CoverDetailDialog>}
    {deleteTarget.length > 0 && <CoverDetailDialog title={`将 ${deleteTarget.length} 张候选封面移到废纸篓？`}
      closeLabel="关闭删除确认" className="cover-planning-dialog" busy={deleting} onClose={() => setDeleteTarget([])}>
      <div className="cover-planning-dialog-body">
        <p>移除后，可在系统废纸篓中恢复图片。</p>
        {deleteError && <p className="alert" role="alert">{deleteError}</p>}
        <div className="trash-actions">
          <button type="button" className="outline-btn" disabled={deleting} onClick={() => setDeleteTarget([])}>取消</button>
          <button type="button" className="outline-btn trash-confirm" disabled={deleting}
            onClick={() => void deleteCovers()}>{deleting ? "正在移除…" : "移到废纸篓"}</button>
        </div>
      </div>
    </CoverDetailDialog>}
    {manualCopy && <ManualCopyDialog title="手动复制封面定位信息" text={manualCopy} onClose={() => setManualCopy("")} />}
    {manualPrompt && <ManualCopyDialog title="手动复制封面任务" text={manualPrompt} onClose={() => setManualPrompt("")} />}
    {draft && <CoverDetailDialog title={draft.existing ? "补选产品" : "新建一组"} closeLabel="关闭批次弹窗" className="cover-planning-dialog"
      busy={saving} onClose={() => setDraft(null)}>
      <form className="cover-planning-form" onSubmit={(event) => { event.preventDefault(); void saveGroup() }}>
        {!draft.existing && <p className="cover-planning-form-note">每组生成 16 张候选封面，每张带一条示例文案。</p>}
        <div className="cover-planning-product">
          <span>产品</span>
          <Select label="产品" value={draft.product} disabled={saving || !products?.products.length}
            options={[{ value: "", label: products ? "选择产品" : "读取产品中…" },
              ...(products?.products ?? []).map((name) => ({ value: name, label: name }))]}
            onChange={(product) => setDraft({ ...draft, product })} />
          {productError && <p role="alert">暂时无法读取产品素材 <button type="button" className="outline-btn" onClick={() => void retryProducts()}>重试</button></p>}
          {products?.products.length === 0 && <p className="muted">产品库暂无可选产品。</p>}
        </div>
        {!draft.existing && <div className="cover-planning-idea">
          <label htmlFor="cover-planning-idea">你的想法 <span className="cover-planning-optional">（选填）</span></label>
          <textarea id="cover-planning-idea" value={draft.idea} rows={3} maxLength={maxIdeaLength} disabled={saving}
            placeholder="留空时，Agent 会根据商品素材探索不同封面方向"
            onChange={(event) => setDraft({ ...draft, idea: event.target.value })} />
          <div className="cover-planning-templates" role="group" aria-label="快捷模板">
            <span className="cover-planning-form-note">快捷模板</span>
            {ideaTemplates.map(({ label, text }) => {
              const idea = [draft.idea.trimEnd(), text].filter(Boolean).join("\n")
              return <button key={label} type="button" className="outline-btn"
                disabled={saving || draft.idea.includes(text) || idea.length > maxIdeaLength}
                onClick={() => setDraft({ ...draft, idea })}>{label}</button>
            })}
          </div>
        </div>}
        {saveError && <p className="alert" role="alert">{saveError}</p>}
        {!draft.existing && (
          <p className="agent-handoff-hint">
            点击「复制任务」后会自动复制指令到剪贴板，切回 Agent 对话框粘贴发送即可开始生成。
          </p>
        )}
        <div className="cover-planning-actions cover-planning-dialog-actions">
          <button type="button" className="outline-btn" disabled={saving} onClick={() => setDraft(null)}>取消</button>
          <button type="submit" className="outline-btn cover-planning-enter"
            disabled={saving || !products?.products.includes(draft.product)}>{draft.existing ? "保存" : saving ? "复制中…" : "复制任务"}</button>
        </div>
      </form>
    </CoverDetailDialog>}
  </div>
}

function PlanningGridSource({ id, showError, reportGrid }: {
  id: string
  showError: boolean
  reportGrid: Dispatch<SetStateAction<Record<string, Grid>>>
}) {
  const { data: grid, error, mutate } = useSWR(candidateGridUrl(id), fetchGrid, {
    refreshInterval: (current) => current?.cells.length === 0 ? 0 : 3000,
    errorRetryInterval: 3000,
  })

  useEffect(() => {
    if (grid) reportGrid((current) => current[id] === grid ? current : { ...current, [id]: grid })
  }, [grid, id, reportGrid])

  return showError && error
    ? <p className="alert" role="alert">{error.message} <button type="button" className="outline-btn" onClick={() => void mutate()}>重试</button></p>
    : null
}

function PlanningCover({ cover, checked, locked, onToggle, onCopy, onDelete, onChooseProduct }: {
  cover: CoverRef
  checked: boolean
  locked: boolean
  onToggle: () => void
  onCopy: () => void
  onDelete: () => void
  onChooseProduct: () => void
}) {
  const { group, cell, code } = cover
  return <div className="cover-planning-cell" data-selected={checked}>
    <div className="cover-planning-card-image">
      <button type="button" className="cover-planning-photo"
        aria-label={checked ? `取消选中封面 ${code}` : `选中封面 ${code}`}
        aria-pressed={checked} disabled={locked} onClick={onToggle}>
        <img alt="" src={coverPreviewUrl(group.id, cell, true)} loading="lazy" decoding="async" />
      </button>
      <CardSelectionButton label={`勾选封面 ${code}`} checked={checked} disabled={locked} onToggle={onToggle} />
      <div className="cover-planning-card-tools">
        <button type="button" className="icon-btn cover-planning-card-action" disabled={locked}
          aria-label={`复制封面 ${code} 的定位信息`} title="复制" onClick={onCopy}>
          <Copy size={14} aria-hidden="true" />
        </button>
        <button type="button" className="icon-btn cover-planning-card-action cover-planning-delete" disabled={locked}
          aria-label={`删除封面 ${code}`} title="删除" aria-haspopup="dialog" onClick={onDelete}>
          <Trash2 size={14} aria-hidden="true" />
        </button>
      </div>
    </div>
    <p className="cover-planning-card-caption">
      <span>{code}</span>
      {group.product && <span className="cover-planning-card-meta" title={group.product}>{group.product}</span>}
    </p>
    {!group.product && <div className="cover-planning-card-product">
      <button type="button" className="outline-btn" disabled={locked} onClick={onChooseProduct}>选择产品</button>
    </div>}
  </div>
}

function ManualCopyDialog({ title, text, onClose }: { title: string; text: string; onClose: () => void }) {
  return <CoverDetailDialog title={title} onClose={onClose}>
    <div className="cover-prompt inspiration-content">
      <textarea aria-label="复制内容" readOnly rows={Math.min(12, text.split("\n").length + 2)}
        value={text} onFocus={(event) => event.currentTarget.select()} />
    </div>
  </CoverDetailDialog>
}
