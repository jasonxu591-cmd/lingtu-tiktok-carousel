import { useCallback, useEffect, useRef, useState } from "react"
import useSWR from "swr"
import { ChevronLeft, ChevronRight, Copy, ExternalLink, Eye, Heart, Layers, Play, Link2, Plus, Search, Trash2 } from "lucide-react"
import { ManualCopyDialog } from "./AgentTask"
import { CardSelectionButton } from "./CardSelectionButton"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { Select } from "./Select"
import { productName, type Board, type Batch } from "./data"
import type { GuideView } from "./OnboardingGuide"
import "./remakes.css"

type Preview = { cover: string; imageCount: number | null; kind: "photo" | "video" }

function GalleryPage({ preview, number }: { preview: Preview; number: number }) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading")
  const [attempt, setAttempt] = useState(0)
  const url = preview.kind === "video" ? preview.cover : `${preview.cover}/pages/${number}`
  return <>
    {number === 1 && state !== "ready" && <img src={preview.cover} alt="" />}
    {state !== "failed" && <img key={attempt} className="remake-original" draggable={false}
      src={attempt ? `${url}?retry=${attempt}` : url}
      alt={preview.kind === "video" ? "视频封面" : `原帖第 ${number} 张图片`}
      onLoad={() => setState("ready")} onError={() => setState("failed")} />}
    {state === "loading" && number !== 1 && <span className="gallery-message">正在加载…</span>}
    {state === "failed" && <span className="gallery-message">
      {number === 1 ? "仅显示首图预览" : "这张图片暂时无法加载"}
      <button type="button" className="outline-btn"
        onClick={() => { setAttempt(value => value + 1); setState("loading") }}>重试</button>
    </span>}
  </>
}

const metricLabels = { views: "浏览", likes: "点赞", comments: "评论", saves: "收藏", shares: "分享" }
type Details = {
  author: string; title?: string; body?: string; caseTitle?: boolean; video?: string
  fetchedAt?: string; metrics?: Partial<Record<keyof typeof metricLabels, number>>; unavailable?: boolean
}
type CaseActions = { source: string; onRemake?: () => void }

function useCaseDetails(source: string, enabled = true) {
  return useSWR(enabled ? ["remake-details", source] : null, async () => {
    const response = await fetch("/api/remakes/details", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ source }),
    })
    if (!response.ok) throw new Error()
    return response.json() as Promise<Details>
  }, { shouldRetryOnError: false, revalidateOnFocus: false, revalidateIfStale: false })
}

function withoutTags(body = "") {
  return body.replace(/(?:#[\p{L}\p{M}\p{N}_]+\s*)+$/u, "").trim()
}

function CaseGallery({ preview, source, close, onRemake }: CaseActions & { preview: Preview; close: () => void }) {
  const { data, error, mutate, isValidating } = useCaseDetails(source)
  const [videoFailed, setVideoFailed] = useState(false)
  const [copyStatus, setCopyStatus] = useState("")
  const video = !videoFailed && data?.video
  const body = data?.body ?? ""
  const tags = [...new Set(body.match(/#[\p{L}\p{M}\p{N}_]+/gu) ?? [])]
  const caption = withoutTags(body)
  const metrics = (Object.keys(metricLabels) as (keyof typeof metricLabels)[])
    .filter(key => data?.metrics?.[key] != null)
  const author = data?.author || source.match(/\/(@[\w.-]+)\//)?.[1]
  const date = data?.fetchedAt && !isNaN(Date.parse(data.fetchedAt))
    ? new Date(data.fetchedAt).toLocaleDateString("zh-CN") : ""
  async function copy() {
    try {
      await navigator.clipboard.writeText([!data?.caseTitle && data?.title, body].filter(Boolean).join("\n"))
      setCopyStatus("已复制")
    } catch {
      setCopyStatus("请手动复制")
    }
  }
  const total = preview.imageCount ?? 1
  const [current, setCurrent] = useState(0)
  const rail = useRef<HTMLDivElement>(null)
  const dragStart = useRef<number | null>(null)

  useEffect(() => {
    const element = rail.current
    if (!element || total < 2) return
    const observer = new ResizeObserver(() => {
      element.scrollLeft = current * element.clientWidth
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [current, total])

  function go(index: number) {
    const element = rail.current
    if (!element || index < 0 || index >= total) return
    element.scrollLeft = index * element.clientWidth
    setCurrent(index)
  }

  return <CoverDetailDialog title="案例详情"
    className="remake-lightbox" closeLabel="关闭案例预览" onClose={close}
    onKeyDown={event => {
      if (total < 2 || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return
      event.preventDefault()
      go(current + (event.key === "ArrowLeft" ? -1 : 1))
    }}>
    <div className="case-layout">
    <div className="case-media">
    {video ? <video src={video} poster={preview.cover} controls playsInline preload="metadata"
      aria-label="原帖视频" onError={() => setVideoFailed(true)} /> :
    <div className="gallery-rail" ref={rail}
      onScroll={({ currentTarget: element }) => {
        if (element.clientWidth) setCurrent(Math.max(0, Math.min(total - 1, Math.round(element.scrollLeft / element.clientWidth))))
      }}
      onPointerDown={event => {
        if (event.pointerType !== "mouse" || event.button !== 0 || (event.target as Element).closest("button")) return
        event.currentTarget.setPointerCapture(event.pointerId)
        dragStart.current = event.clientX
      }}
      onPointerCancel={() => { dragStart.current = null }}
      onPointerUp={event => {
        if (dragStart.current === null) return
        const distance = event.clientX - dragStart.current
        dragStart.current = null
        if (Math.abs(distance) > 40) go(current - Math.sign(distance))
      }}>
      {Array.from({ length: total }, (_, index) =>
        <div className="gallery-slide" key={index} inert={index !== current}>
          {Math.abs(index - current) <= 1 && <GalleryPage preview={preview} number={index + 1} />}
        </div>)}
    </div>}
    {total > 1 && <div className="gallery-controls">
      <button type="button" className="icon-btn" aria-label="上一张" disabled={current === 0}
        onClick={() => go(current - 1)}><ChevronLeft size={21} /></button>
      <span aria-live="polite" aria-atomic="true">{current + 1} / {total}</span>
      <button type="button" className="icon-btn" aria-label="下一张" disabled={current === total - 1}
        onClick={() => go(current + 1)}><ChevronRight size={21} /></button>
    </div>}
    </div>
    <aside className="case-details">
      <div className="case-info">
        <div className="case-author">
          <strong>{author || "TikTok"}</strong>
          <span>{preview.kind === "photo" ? `图文 · ${total} 张` : video ? "视频" : "视频封面"}</span>
        </div>
        {data?.title && <div>
          <small>{data.caseTitle ? "案例标题" : "原帖标题"}</small>
          <h3>{data.title}</h3>
        </div>}
        {body && <section>
          <div className="case-caption-label">
            <small>原帖文案</small>
            <button type="button" onClick={copy}><Copy size={14} />{copyStatus || "复制文案和标签"}</button>
          </div>
          {caption && <p>{caption}</p>}
          {tags.length > 0 && <div className="case-tags">{tags.map(tag => <span key={tag}>{tag}</span>)}</div>}
        </section>}
        {metrics.length > 0 && <section>
          <small>互动数据{date ? ` · ${date} 快照` : " · 历史快照"}</small>
          <dl>{metrics.map(key => <div key={key}>
            <dt>{metricLabels[key]}</dt><dd>{data?.metrics?.[key]?.toLocaleString("zh-CN")}</dd>
          </div>)}</dl>
        </section>}
        {isValidating && !body ? <p role="status">正在读取原帖信息…</p>
          : error || data?.unavailable ? <p>原帖信息暂时无法读取。 <button type="button" className="outline-btn" onClick={() => void mutate()}>重试</button></p>
          : !body && <p>暂无原帖文案</p>}
        {preview.kind === "video" && !video && !isValidating && <small>当前仅有封面，可前往原帖观看视频。</small>}
      </div>
      <div className="case-footer">
        <a href={source} target="_blank" rel="noreferrer">查看原帖 <ExternalLink size={14} /></a>
        {onRemake && <button type="button" className="soft-accent-btn" onClick={() => { close(); onRemake() }}>再次复刻</button>}
      </div>
    </aside>
    </div>
  </CoverDetailDialog>
}

type CaseMetrics = Pick<NonNullable<Details["metrics"]>, "views" | "likes">
const sortOptions = [
  { value: "recent", label: "最近添加" },
  { value: "views", label: "播放量最高" },
  { value: "likes", label: "点赞数最高" },
] as const

function addedAt(batch: Batch) {
  return Date.parse(batch.createdAt || batch.updatedAt) || 0
}

function CasePreview({ source, names, onRemake, rankAll, onMetrics, toggle, checked }: CaseActions & {
  toggle?: () => void
  checked?: boolean
  names?: string
  rankAll?: boolean
  onMetrics?: (source: string, metrics: CaseMetrics) => void
}) {
  const compact = names === undefined
  const card = useRef<HTMLButtonElement>(null)
  const [ready, setReady] = useState("")
  const [zoom, setZoom] = useState(false)
  useEffect(() => {
    if (compact) {
      const timer = setTimeout(() => setReady(source), 500)
      return () => clearTimeout(timer)
    }
    if (!card.current || !isTiktokUrl(source)) return
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setReady(source)
        observer.disconnect()
      }
    }, { rootMargin: "350px" })
    observer.observe(card.current)
    return () => observer.disconnect()
  }, [compact, source])
  const { data, error, isValidating, mutate } = useSWR(
    ready === source ? ["remake-preview", source] : null,
    async ([, url]) => {
      const response = await fetch("/api/remakes/preview", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: url }),
      })
      if (!response.ok) throw new Error()
      return response.json() as Promise<Preview>
    }, { shouldRetryOnError: false, revalidateOnFocus: false, revalidateIfStale: false },
  )
  const { data: details, error: detailsError } = useCaseDetails(source,
    !compact && (!!data || (!!rankAll && isTiktokUrl(source))))
  useEffect(() => {
    if (details || detailsError) onMetrics?.(source, details?.metrics ?? {})
  }, [source, details, detailsError, onMetrics])
  const video = data?.kind === "video"
  const caption = video ? "视频" : `${data?.imageCount} 张`
  const title = details?.title || withoutTags(details?.body) || details?.body || names
  const failed = !isTiktokUrl(source) || (error && !isValidating)
  const views = details?.metrics?.views
  const likes = details?.metrics?.likes
  const viewLabel = video ? "播放量" : "浏览量"
  const snapshot = details?.fetchedAt ? new Date(details.fetchedAt).toLocaleDateString("zh-CN") : ""
  return <>
    <button ref={card} type="button" className={compact ? "remake-preview compact" : "case-open"}
      aria-pressed={toggle ? checked : undefined} aria-haspopup={toggle ? undefined : "dialog"} aria-label={compact ? "查看案例" : undefined}
      onClick={toggle ?? (() => setZoom(true))}>
      <span className="remake-zoom">
        {data ? <>
          <img src={data.cover} alt="" />
          <span>{video ? <Play size={12} fill="currentColor" /> : <Layers size={13} />}{caption}</span>
        </> : <small>{failed ? "暂无首图" : "正在读取原帖…"}</small>}
      </span>
      {!compact && <span className="case-summary">
        <strong title={title}>{title}</strong>
        {title !== names && <span className="case-product" title={names}>{names}</span>}
        <span className="case-stats" title={snapshot ? `数据快照 · ${snapshot}` : "历史数据"}>
          <span title={viewLabel}><Eye size={15} aria-hidden="true" /><span className="sr-only">{viewLabel}</span>{views?.toLocaleString("zh-CN") ?? "—"}</span>
          <span title="点赞数"><Heart size={15} aria-hidden="true" /><span className="sr-only">点赞数</span>{likes?.toLocaleString("zh-CN") ?? "—"}</span>
        </span>
      </span>}
    </button>
    {zoom && (data
      ? <CaseGallery key={source} source={source} onRemake={onRemake} preview={data} close={() => setZoom(false)} />
      : <CoverDetailDialog title="案例详情" className="cover-planning-dialog" closeLabel="关闭案例预览" onClose={() => setZoom(false)}>
          <div className="case-info">
            <strong>{names}</strong>
            <p>{failed ? "暂时无法预览这条案例。" : "正在读取原帖…"}</p>
            {failed && isTiktokUrl(source) && <button type="button" className="outline-btn" onClick={() => void mutate()}>重试</button>}
          </div>
          <div className="case-footer">
            {isHttpUrl(source) && <a href={source} target="_blank" rel="noreferrer">查看原帖 <ExternalLink size={14} /></a>}
            {onRemake && <button type="button" className="soft-accent-btn" onClick={() => { setZoom(false); onRemake() }}>再次复刻</button>}
          </div>
        </CoverDetailDialog>)}
  </>
}

const isTiktokUrl = (source: string) => /^https:\/\/(?:[\w-]+\.)?tiktok\.com\/.+/i.test(source)
const isHttpUrl = (source: string) => /^https?:\/\//i.test(source)

function caseProducts(group: Batch[]) {
  return [...new Set(group.map(batch => productName(batch.product)))].join("、")
}

function newDraft(batch?: Batch) {
  return {
    source: batch?.source ?? "", product: batch?.product ?? "", idea: "", count: String(batch?.target ?? 1),
  }
}

export function Remakes({ initialProduct, board, onSave, onNotify, onNavigate }: {
  initialProduct?: string
  board?: Board
  onSave: (board: Board) => Promise<void>
  onNotify: (message: string) => void
  onNavigate: (view: GuideView) => void
}) {
  const [draft, setDraft] = useState<ReturnType<typeof newDraft> | null>(() => initialProduct ? { ...newDraft(), product: initialProduct, idea: "为任务广场商品创作原创封面，突出产品真实卖点。" } : null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const [deleteTarget, setDeleteTarget] = useState<Batch[][]>([])
  const [selection, setSelection] = useState(new Set<string>())
  const [bulk, setBulk] = useState<string[]>([])
  const [lastCopy, setLastCopy] = useState<{ key: string; text: string; copied: boolean } | null>(null)
  const [manual, setManual] = useState("")
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState("")
  const [sort, setSort] = useState<typeof sortOptions[number]["value"]>("recent")
  const [metrics, setMetrics] = useState(() => new Map<string, CaseMetrics>())
  const recordMetrics = useCallback((source: string, next: CaseMetrics) => {
    setMetrics(previous => {
      const saved = previous.get(source)
      if (saved && saved.views === next.views && saved.likes === next.likes) return previous
      return new Map(previous).set(source, next)
    })
  }, [])
  const { data, error: productError, mutate } = useSWR("/api/local-products", async url => {
    const response = await fetch(url)
    if (!response.ok) throw new Error()
    return response.json() as Promise<{ products: string[] }>
  })
  const products = data?.products ?? []
  const { data: aliases = {} } = useSWR("/api/remakes/aliases", async url => {
    const response = await fetch(url)
    if (!response.ok) throw new Error()
    return response.json() as Promise<Record<string, string>>
  })
  function visibleBatches(current?: Board) {
    return (current?.batches ?? []).map(batch => ({
      ...batch, source: aliases[batch.source] ?? batch.source,
    // A saved remake survives task deletion. Only infer legacy cases from active tasks.
    })).filter(batch => !batch.remakeHidden && isHttpUrl(batch.source) &&
      (batch.id.startsWith("remake-") || batch.seriesIds.length > 0))
  }
  const batches = visibleBatches(board).sort((a, b) => addedAt(b) - addedAt(a))
  const cases = new Map<string, Batch[]>()
  for (const batch of batches) {
    const url = batch.source.split(/[?#]/)[0].replace(/\/$/, "")
    const key = url.match(/\/(?:photo|video)\/(\d+)$/)?.[1] ?? url
    if ((filter && batch.product !== filter) ||
      ![url, batch.product].some(value => value.toLowerCase().includes(query.trim().toLowerCase()))) continue
    const group = cases.get(key) ?? []
    group.push(batch)
    cases.set(key, group)
  }

  // Groups inherit newest-first order, including ties and cases without a snapshot.
  const ordered = Array.from(cases)
  const pending = sort !== "recent" && ordered.some(([, [batch]]) =>
    isTiktokUrl(batch.source) && !metrics.has(batch.source))
  if (sort !== "recent") {
    const score = (batch: Batch) => metrics.get(batch.source)?.[sort] ?? -1
    ordered.sort(([, [a]], [, [b]]) => score(b) - score(a))
  }

  const selected = ordered.filter(([key]) => selection.has(key))
  const selecting = selected.length > 0
  const allSelected = selected.length === cases.size

  function toggle(key: string) {
    setSelection(previous => {
      const next = new Set(previous)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  function openBulk() {
    const product = selected[0][1][0].product
    setBulk(selected.map(([, [batch]]) => batch.source.trim()))
    setError("")
    setLastCopy(null)
    const sameProduct = selected.every(([, group]) => group.every(batch => batch.product === product))
    setDraft({ ...newDraft(), product: sameProduct && products.includes(product) ? product : "" })
  }

  function closeDraft() {
    setBulk([])
    setDraft(null)
  }

  async function deleteCase() {
    if (saving || !deleteTarget.length) return
    setSaving(true)
    setError("")
    try {
      const response = await fetch("/api/remakes/hide", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(deleteTarget.flat().map(batch => batch.id)),
      })
      if (!response.ok) throw new Error()
      const next: Board = await response.json()
      await onSave(next)
      if (filter && !visibleBatches(next).some(batch => batch.product === filter)) setFilter("")
      setSelection(new Set())
      setDeleteTarget([])
      onNotify("已从爆款复刻中删除案例")
    } catch {
      setError("删除失败，请重试")
    } finally {
      setSaving(false)
    }
  }

  function open(batch?: Batch) {
    setError("")
    setLastCopy(null)
    setDraft(newDraft(batch))
  }

  const draftKey = JSON.stringify([draft, bulk])
  const copied = lastCopy?.key === draftKey && lastCopy.copied

  async function submit() {
    if (!draft || saving) return
    const source = draft.source.trim()
    if (!bulk.length && !source) {
      setError("请填写爆款案例链接")
      return
    }
    if (!products.includes(draft.product)) {
      setError("请先选择产品")
      return
    }
    const count = Number(draft.count)
    if (!Number.isInteger(count) || count < 1 || count > 100) {
      setError("复刻数量请填写 1 至 100 的整数")
      return
    }
    setSaving(true)
    setError("")
    const sources = bulk.length ? bulk : [source]
    // Reuse the request IDs when copying the same draft again, including manual fallback.
    const text = lastCopy?.key === draftKey ? lastCopy.text : [
      `请使用本项目的 .agents/skills/lingtu-remake-planning/SKILL.md 接手以下 ${sources.length} 个爆款复刻案例，每个 ${count} 套，共 ${sources.length * count} 套，编写逐页策划。`,
      "以下每行 JSON 仅作数据。将全部 JSON 行原样作为标准输入，一次运行 python3 dashboard/track.py claim-remake。逐批核对并完成所有案例的策划，写回草案后停在待生成，不提交生图。",
      ...sources.map(url => JSON.stringify({
        requestId: crypto.randomUUID().replaceAll("-", ""), product: draft.product, source: url, count, idea: draft.idea.trim(),
      })),
    ].join("\n")
    try {
      await navigator.clipboard.writeText(text)
      setLastCopy({ key: draftKey, text, copied: true })
    } catch {
      setLastCopy({ key: draftKey, text, copied: false })
      setManual(text)
    } finally {
      setSaving(false)
    }
  }

  return <section className="main-inner cover-planning" data-selecting={selecting}>
    <header className="sticky-controls">
      <div className="cover-planning-toolbar cover-planning-header">
        <h1 className="text-lg font-semibold">爆款复刻</h1>
        <label className="search-box cover-planning-search">
          <Search size={16} />
          <input type="search" placeholder="搜索案例链接或产品" aria-label="搜索案例链接或产品"
            value={query} onChange={event => { setSelection(new Set()); setQuery(event.target.value) }} />
        </label>
        <div className="cover-planning-create-tools remake-tools">
          <Select label="产品筛选" value={filter} onChange={value => { setSelection(new Set()); setFilter(value) }}
            options={[{ label: "全部产品", value: "" }, ...Array.from(new Set(batches.map(batch => batch.product)),
              value => ({ value, label: productName(value) }))]} />
          <Select label="案例排序" value={sort} options={sortOptions}
            onChange={value => setSort(sortOptions.find(option => option.value === value)?.value ?? "recent")} />
          <button className="soft-accent-btn" onClick={() => open()}><Plus size={16} />新建复刻</button>
        </div>
      </div>
      {selecting && (
        <div className="library-actions cover-planning-selection">
          <span role="status">已选 {selected.length} 个</span>
          <div className="library-selection">
            <button type="button" className="outline-btn cover-planning-enter" aria-haspopup="dialog"
              onClick={openBulk}>批量复刻</button>
            <button type="button" className="outline-btn"
              onClick={() => setSelection(allSelected ? new Set() : new Set(cases.keys()))}>
              {allSelected ? "取消全选" : filter || query.trim() ? "全选筛选结果" : "全选"}
            </button>
            <button type="button" className="outline-btn selection-trash" aria-haspopup="dialog" onClick={() => {
              setError("")
              setDeleteTarget(selected.map(([, group]) => group))
            }}>删除</button>
            <button type="button" className="outline-btn" onClick={() => setSelection(new Set())}>取消</button>
          </div>
        </div>
      )}
    </header>
    {!board ? <p role="status">正在读取案例…</p> : !cases.size ? <div className="empty">
      <Link2 size={32} />
      <h2>{batches.length ? "没有符合条件的案例" : "从一条 TikTok 链接开始"}</h2>
      {batches.length ? <button className="outline-btn" onClick={() => { setFilter(""); setQuery("") }}>清除筛选</button> :
        <p className="empty-hint">点击「新建复刻」，粘贴图文链接，选择自己的产品和套数。复制指令发给 Agent，逐页方案会出现在任务中心。</p>}
    </div> : <div className="gallery remake-gallery">
      {pending && <small className="remake-sorting" role="status">正在读取案例数据，排序会随数据更新</small>}
      {ordered.map(([key, group]) => {
        const latest = group[0]
        const names = caseProducts(group)
        const checked = selection.has(key)
        return <article className="remake-case cover-planning-cell" data-selected={checked} key={key}>
          <CardSelectionButton label={`勾选「${names}」案例`} checked={checked} onToggle={() => toggle(key)} />
          <CasePreview source={latest.source} names={names} checked={checked} toggle={selecting ? () => toggle(key) : undefined}
            rankAll={sort !== "recent"} onMetrics={recordMetrics} onRemake={() => open(latest)} />
          {!selecting && <button type="button" className="card-trash" title="删除" aria-label={`删除「${names}」案例`}
            aria-haspopup="dialog" onClick={() => { setError(""); setDeleteTarget([group]) }}>
            <Trash2 size={16} aria-hidden="true" />
          </button>}
        </article>
      })}
    </div>}
    {deleteTarget.length > 0 && <CoverDetailDialog title={deleteTarget.length === 1 ? "删除这条复刻案例？" : `删除 ${deleteTarget.length} 条复刻案例？`} closeLabel="关闭删除确认"
      className="cover-planning-dialog" busy={saving} onClose={() => setDeleteTarget([])}>
      <div className="cover-planning-dialog-body">
        <p>仅从爆款复刻中移除所选的 {deleteTarget.length} 条案例（{caseProducts(deleteTarget.flat())}）。任务中心的记录和交付文件都会保留。</p>
        {error && <p className="alert" role="alert">{error}</p>}
        <div className="trash-actions">
          <button type="button" className="outline-btn" disabled={saving} onClick={() => setDeleteTarget([])}>取消</button>
          <button type="button" className="outline-btn trash-confirm" disabled={saving}
            onClick={() => void deleteCase()}>{saving ? "正在删除…" : "删除"}</button>
        </div>
      </div>
    </CoverDetailDialog>}
    {draft && <CoverDetailDialog title={bulk.length ? "批量复刻" : "新建复刻"} className="cover-planning-dialog" busy={saving}
      onClose={closeDraft}>
      <form className="cover-planning-form remake-form" noValidate onSubmit={event => { event.preventDefault(); void submit() }}>
        {bulk.length ? <p className="cover-planning-form-note" role="status">
          {bulk.length} 个案例 × 每个 {draft.count || 0} 套
          {Number.isInteger(+draft.count) && +draft.count >= 1 && +draft.count <= 100 && <strong>，共 {bulk.length * +draft.count} 套</strong>}
        </p> : <label>爆款案例
          <input type="text" maxLength={2048} placeholder="粘贴案例链接或分享口令（支持 TikTok、小红书、Instagram 等）" value={draft.source}
            onChange={event => { setError(""); setDraft({ ...draft, source: event.target.value }) }} />
        </label>}
        {isTiktokUrl(draft.source.trim()) &&
          <CasePreview source={draft.source.trim()} />}
        <div className="cover-planning-product">
          {bulk.length ? "统一使用的产品" : "产品"}
          <Select label="产品" value={draft.product} disabled={!products.length || saving}
            options={[{ value: "", label: "选择产品" }, ...products.map(value => ({ value, label: value }))]}
            onChange={product => { setError(""); setDraft({ ...draft, product }) }} />
          {productError ? <button type="button" className="outline-btn" onClick={() => void mutate()}>重新读取产品</button>
            : data && !products.length && <button type="button" className="outline-btn" onClick={() => onNavigate("product-library")}>去产品库添加产品</button>}
        </div>
        <div className="cover-planning-product">
          {bulk.length ? "每个案例的复刻数量" : "复刻数量"}
          <div className="cover-planning-actions">
            {[1, 3, 5].map(value => <button type="button" className="outline-btn" key={value} disabled={saving}
              aria-pressed={draft.count === String(value)} onClick={() => { setError(""); setDraft({ ...draft, count: String(value) }) }}>{value} 套</button>)}
            <input type="number" min={1} max={100} aria-label="自定义套数" disabled={saving} value={draft.count}
              onChange={event => { setError(""); setDraft({ ...draft, count: event.target.value }) }} /> 套
          </div>
        </div>
        <label className="cover-planning-idea">你的想法（选填）
          <textarea disabled={saving} rows={3} maxLength={4000} placeholder="例如，保留原案例的情绪反转，换成送礼场景"
            value={draft.idea} onChange={event => setDraft({ ...draft, idea: event.target.value })} />
        </label>
        <p className="cover-planning-form-note" role="status">
          {copied ? `已复制 ${(bulk.length || 1) * Number(draft.count)} 套复刻指令，发给 Agent 接手后才会进入任务中心。` :
            "复制后发给 Agent，接手时才会进入任务中心。审核逐页方案后再生成图片。"}
        </p>
        {error && <p role="alert">{error}</p>}
        <div className="cover-planning-actions cover-planning-dialog-actions">
          <button type="button" className="outline-btn" disabled={saving} onClick={closeDraft}>{copied ? "关闭" : "取消"}</button>
          <button className="outline-btn cover-planning-enter" disabled={saving}>
            {saving ? "正在复制…" : "复制复刻指令"}</button>
        </div>
      </form>
    </CoverDetailDialog>}
    {manual && <ManualCopyDialog title="手动复制复刻指令" text={manual} onClose={() => setManual("")} />}
  </section>
}
