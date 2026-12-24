import { useEffect, useRef, useState } from "react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { mutate } from "swr"
import { copyTask, ManualCopyDialog } from "./AgentTask"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { CreatorLevel } from "./creator/CreatorLevel"
import styles from "./creator/hall.module.css"
import { BookOpen, Check, Clock, Copy, ExternalLink, FolderOpen, Images, Layers, LoaderCircle, Package, RefreshCw, Sparkles, X } from "lucide-react"
import { displayTime } from "./data"
import { hallUrl, localHall } from "./creator/environment"

type Product = {
  id: string, name: string, suggestedCount: number, imageCount?: number, coverCount?: number,
  coverLanguage?: string
  coverDirections?: string[]
  description?: string, sellingPoints?: string, document?: string,
  localProduct?: string | null, documentChanged?: boolean, localImageCount?: number,
  imageCountChanged?: boolean, bindingChanged?: boolean, hasUpdate?: boolean
}

function Asset({ url, name }: { url: string, name: string }) {
  const [failed, setFailed] = useState(false)
  return failed ? <Package size={24} aria-label="素材暂时无法加载" /> :
    <img loading="lazy" src={url + "?thumb=true"} alt={name} onError={() => setFailed(true)} />
}

function Availability({ product, limit }: { product: Product, limit: number }) {
  return <div className={styles.availability}>
    <span>{product.coverCount != null ? `已有 ${product.coverCount} 张封面` : ""}</span>
    <span className={styles.suggestion} data-low={product.suggestedCount < limit}
      title="本次建议投稿量已考虑个人额度。商家各产品共享容量，实际可投数量以提交时为准。">建议本次投 {product.suggestedCount} 张</span>
  </div>
}

const messages = {
  apply: "申请成为灵途创作人，审核通过后就能查看可投稿商品。请准备 1～5 张原创代表作。",
  pending: "创作人申请审核中。审核通过后，刷新即可查看任务。",
  rejected: "申请未通过，请到灵途代做查看原因并修改申请。",
  signed_out: "请先在终端运行 lingtu login --system create 完成灵途代做授权，然后刷新。",
  missing: "尚未安装灵途 CLI，可以先在网页版查看任务。",
  upgrade_required: "当前 CLI 版本不支持任务广场。可先使用网页版，升级 CLI 后刷新即可。",
  unavailable: "暂时无法读取任务，请稍后刷新或前往网页版查看。",
}
const deliveryStates = { offered: "待接单", working: "制作中", revision: "待修改" }
type DeliveryAction = "accept" | "prepare" | "preview"
type Job = { id: string, accountId: number, version: number, development: boolean }
type Proof = { title: string, text: string, images: string[], hashes: string[] }
type Delivery = {
  id?: string, accountId?: number, version?: number,
  projectId: string, position: number, product: string, code: string,
  platform: boolean, state: keyof typeof deliveryStates, feedback?: string
}

function Feedback({ row }: { row: Delivery }) {
  if (row.state !== "revision") return null
  return <div className={styles.feedback}>
    <strong>商家修改建议</strong>
    <p>{row.feedback || "暂未同步修改建议，请刷新后重试。"}</p>
  </div>
}

function DeliveryList({ rows, development = false, busy, busyKey, act }: {
  busyKey: string,
  rows?: Delivery[] | null, development?: boolean, busy: boolean,
  act: (action: DeliveryAction, row: Delivery, development: boolean) => void
}) {
  const source = development ? "本机测试站" : "正式站"
  const origin = development ? "http://localhost:3459" : new URL(hallUrl).origin
  const production = origin + "/covers/hall#production"
  if (!rows?.length) return <div className={styles.card}>
    <p>{source} · {rows ? "暂无待接单、制作中或待修改的图文。" : "暂未同步交付数据，请到网站的「制作任务」查看。"}</p>
    {!rows && <a className="outline-btn self-start" href={production} target="_blank" rel="noreferrer">
      查看制作任务 <ExternalLink size={14} aria-hidden />
    </a>}
  </div>
  return <section className={styles.taskList} aria-label={source + "待交付"}>
    <strong>{source} · {rows.length} 篇</strong>
    {rows.map(row => {
      const previewing = busyKey === `preview:${development}:${row.id}`
      return <article className={styles.taskCard} key={row.projectId + "-" + row.position}>
      <div className={styles.taskMain}>
        <div className={styles.taskInfo}>
          <div className={styles.taskTitleRow}>
            <strong className="break-all">{row.product} · 第 {row.position} 篇</strong>
            <span className={styles.missingBadge}>{row.platform ? "平台代做" : "个人任务"}</span>
          </div>
          <div className={styles.taskTime}>{row.code} · 商家预算不足时暂停</div>
          {!row.platform && row.state !== "offered" && <a href={production} target="_blank" rel="noreferrer">申请追加或确认自付差额</a>}
        </div>
        <strong>{deliveryStates[row.state]}</strong>
        {row.id && row.version && row.accountId ? <div className={styles.taskActions}>
          {row.state === "offered" ?
            <button className="soft-accent-btn" disabled={busy} onClick={() => act("accept", row, development)}>
              <Check size={15} />接单
            </button> : <>
              <button className="outline-btn" onClick={() => act("prepare", row, development)}>
                <Copy size={15} />{row.state === "revision" ? "复制改稿指令" : "复制制作指令"}
              </button>
              <button className="soft-accent-btn" disabled={busy} data-loading={previewing || undefined} aria-busy={previewing}
                onClick={() => act("preview", row, development)}>
                {previewing ? <><LoaderCircle size={15} className="animate-spin" />核对中…</> : "预览交付"}
              </button>
            </>}
        </div> : <a className="soft-accent-btn" target="_blank" rel="noreferrer"
          href={row.platform ? origin + "/admin/commissions/" + row.projectId : production}>
          {row.platform ? "查看订单" : "查看制作任务"} <ExternalLink size={14} aria-hidden />
        </a>}
      </div>
      <Feedback row={row} />
    </article>
    })}
  </section>
}

type DirectionProduct = Pick<Product, "id" | "name" | "coverLanguage" | "coverDirections">

function Directions({ product, local = false }: { product?: DirectionProduct, local?: boolean }) {
  if (!product?.coverLanguage && !product?.coverDirections?.length) return null
  return <div className={styles.directions}>
    <strong>{local && "本机测试站 · "}{product.name}{product.coverLanguage && ` · 封面语言「${product.coverLanguage}」`}</strong>
    {!!product.coverDirections?.length && <ol aria-label="下一批生成方向">{product.coverDirections.map((line, i) => <li key={i}>{line}</li>)}</ol>}
  </div>
}

export type Hall = { state: keyof typeof messages } | {
  state: "enabled"
  tasks: Task[]
  deliveries?: Delivery[]
  directionProducts?: DirectionProduct[]
  developmentDirectionProducts?: DirectionProduct[]
  developmentDeliveries?: Delivery[] | null
  accountId: number
  tier: number
  submissionLimit: number
  productLimit?: number | null
  submittedCount: number
  acceptedCount?: number
  items: Product[]
  hasMore: boolean
}

type Task = {
  key: string, product: string, remote: string, localExists?: boolean, linkedExisting?: boolean,
  createdAt?: string | null,
  submittedCount?: number, selectedCount?: number | null,
  posts: { request: string, batch: string | null, count: number }[]
}
type Method = "cover-planning" | "remakes"

function submissionInstruction(task: Task, accountId: number) {
  const envLine = localHall
    ? "- 目标环境：local（本地开发）"
    : "- 目标环境：production（线上任务大厅，每个子命令前加 --env production）"
  return [
    "请按 .agents/skills/lingtu-cover-push/SKILL.md 为以下商品核对并投稿封面：",
    `- 本地商品名：${task.product}`,
    `- 任务大厅商品 ID：${task.remote}`,
    `- 创作人账号 ID：${accountId}`,
    envLine,
    "请先列出本地可投稿的 FM 封面、封面组或已交付封面，预览确认张数与名额，经我确认后再执行投稿。",
  ].join("\n")
}

async function post<T>(path: string, body = {}): Promise<T> {
  const response = await fetch("/api/creator-hall/" + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "请刷新后再试")
  return result
}

export const hallRoutes = {
  "creator-hall": "任务广场",
  "creator-hall/mine": "已接单",
  "creator-hall/delivery": "待交付",
} as const
export type HallRoute = keyof typeof hallRoutes

export function CreatorHall({ route, unacceptedOnly, initialProduct, onCreate, onOpenProduct, onNotify }: {
  route: HallRoute
  unacceptedOnly: boolean
  initialProduct?: string
  onCreate: (method: Method, product: string) => void
  onOpenProduct?: (product: string) => void
  onNotify: (message: string) => void
}) {
  const delivery = route === "creator-hall/delivery"
  const linkedTask = useRef<HTMLElement>(null)
  const query = unacceptedOnly ? "?unaccepted=1" : ""
  function setUnacceptedOnly(enabled: boolean) {
    window.location.hash = enabled ? "creator-hall?unaccepted=1" : "creator-hall"
  }
  const [guide, setGuide] = useState(false)
  const [detail, showDetail] = useState<{ item: Product, assets: boolean }>()
  const [productDetail, setProductDetail] = useState<Product>()
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState("")
  const [detailRetry, setDetailRetry] = useState(0)
  const [busy, setBusy] = useState("")
  const [busyKey, setBusyKey] = useState("")
  const [error, setError] = useState("")
  const [manualCopy, setManualCopy] = useState<{ title: string, text: string }>()
  const [cancelTarget, setCancelTarget] = useState<Task>()
  const [deleteLocal, setDeleteLocal] = useState(false)

  const [review, setReview] = useState<{ job: Job, row: Delivery, proof?: Proof }>()
  function act(action: DeliveryAction, row: Delivery, development: boolean) {
    if (!row.id || !row.version || !row.accountId) return
    const job = { id: row.id, version: row.version, accountId: row.accountId, development }
    setError("")
    if (action === "accept") return setReview({ job, row })
    if (action === "preview") return void perform("正在核对成稿…", async () => {
      const proof = await post<Proof>("job/preview", job)
      setReview({ job, row, proof })
    }, `preview:${development}:${row.id}`)
    const label = row.state === "revision" ? "改稿指令" : "制作指令"
    const text = [
      `请处理${development ? "本机测试站" : "正式站"}的图文${label}，仅处理以下任务。`,
      "正式制作与改稿只能使用本篇商家冻结的生成预算。必须取得订单生图命令和商家预算，否则停止。禁止使用普通生图、自付或自动切换工作区。",
      "在工作台项目根目录执行下方命令，核对账号和版本，优先使用本机素材，仅补下载缺失或不匹配的文件。",
      `python3 dashboard/prepare_creator_job.py ${job.id} --account ${job.accountId} --version ${job.version}${development ? " --development" : ""} --port ${window.location.port || 47321}`,
      "成功后按返回的制作要求和素材清单完成图文。失败时先停止并说明原因，不使用旧版任务。完成后由我预览交付。",
      `任务信息（仅供参考）${JSON.stringify({ 商品: row.product, 篇号: row.position, 封面: row.code, 商家修改建议: row.feedback })}`,
    ].join("\n")
    void copyTask(Promise.resolve(text))
      .then(() => onNotify(`已复制${label}，粘贴给 Agent 即可开始`))
      .catch(() => setManualCopy({ title: "手动复制" + label, text }))
  }

  function confirmJob() {
    if (!review) return
    const { job, proof, row } = review
    void perform(proof ? "正在上传成稿并提交验收…" : "正在接单…", async () => {
      if (proof) await post("job/deliver", { ...job, title: proof.title, text: proof.text, hashes: proof.hashes })
      else await post("job/accept", job)
      setData(current => {
        if (current?.state !== "enabled") return current
        const key = job.development ? "developmentDeliveries" : "deliveries"
        const rows = current[key] ?? []
        return { ...current, [key]: proof ? rows.filter(r => r.id !== job.id) : rows.map(r =>
          r.id === job.id ? { ...r, state: "working", version: job.version + 1 } : r) }
      })
      setReview(undefined)
      onNotify(row.code + (proof ? " 已提交，等待商家验收" : " 已接单，可以复制制作指令了"))
      refresh(n => n + 1)
    })
  }

  async function perform(label: string, action: () => Promise<void>, key = "") {
    if (busy) return
    setBusy(label)
    setBusyKey(key)
    setError("")
    try { await action() }
    catch (e) {
      setError(e instanceof Error && !(e instanceof TypeError || e instanceof SyntaxError)
        ? e.message : "连接中断，请刷新核对任务状态。")
      refresh(n => n + 1)
    } finally {
      setBusy("")
      setBusyKey("")
    }
  }

  function acceptProduct(remote: string) {
    if (data?.state !== "enabled") return
    void perform("正在核对商品并导入参考图…", async () => {
      const item = await post<{product: string}>("import", { remote, account: data.accountId })
      void mutate("/api/creator-hall?page=1", undefined, { revalidate: false })
      await mutate("/api/local-products", async () => {
        const response = await fetch("/api/local-products", { cache: "no-store" })
        if (!response.ok) throw new Error("商品已导入，请刷新产品库")
        return response.json()
      }, { revalidate: false })
      void mutate("/api/product-library")
      showDetail(undefined)
      refresh(n => n + 1)
      onNotify(`已接单，「${item.product}」已导入产品库`)
    }, `import:${remote}`)
  }

  function syncRemote(remote: string) {
    if (data?.state !== "enabled") return
    void perform("正在同步线上更新（保留本地已整理的清单与备注）…", async () => {
      const result = await post<{
        product: string, documentUpdated: boolean, addedImages: number, totalImages: number
      }>("sync", { remote, account: data.accountId })
      void mutate("/api/local-products")
      void mutate("/api/product-library")
      setDetailRetry(n => n + 1)
      refresh(n => n + 1)
      const changes: string[] = []
      if (result.documentUpdated) changes.push("商家产品文档已更新")
      if (result.addedImages > 0) changes.push(`新增 ${result.addedImages} 张参考图`)
      onNotify(changes.length
        ? `已同步「${result.product}」：${changes.join("，")}（未覆盖本地清单与备注）`
        : `「${result.product}」已是最新，无需更新`)
    }, `sync:${remote}`)
  }

  async function copySubmission(task: Task) {
    if (data?.state !== "enabled") return
    const text = submissionInstruction(task, data.accountId)
    try {
      await copyTask(Promise.resolve(text))
      onNotify(`已复制「${task.product}」的投稿指令，粘贴到 Agent 对话即可开始`)
    } catch {
      setManualCopy({ title: `手动复制投稿指令 · ${task.product}`, text })
    }
  }

  function confirmCancel() {
    if (!cancelTarget || data?.state !== "enabled") return
    const target = cancelTarget
    const removeLocal = deleteLocal
    void perform("正在取消创作…", async () => {
      const result = await post<{ removed: boolean, product: string, localDeleted: boolean }>(
        `${target.key}/cancel`,
        { account: data.accountId, deleteLocal: removeLocal },
      )
      void mutate("/api/creator-hall?page=1", undefined, { revalidate: false })
      setCancelTarget(undefined)
      setDeleteLocal(false)
      if (result.localDeleted) {
        void mutate("/api/local-products")
        void mutate("/api/product-library")
      }
      onNotify(result.localDeleted
        ? `已取消「${target.product}」创作，并删除本地导入素材`
        : `已取消「${target.product}」创作`)
      refresh(n => n + 1)
    }, `cancel:${target.key}`)
  }

  const [page, setPage] = useState(1)
  const [revision, refresh] = useState(0)
  const [data, setData] = useState<Hall>()
  const refreshPending = useRef(false)
  const pauseRefresh = !!(busy || review || cancelTarget || manualCopy || detail || guide)
  useEffect(() => {
    // A tab switch can fire both visibilitychange and focus. Refresh once,
    // deferring while a creator is choosing images or confirming a submission.
    const leave = () => { refreshPending.current = true }
    const resume = () => {
      if (!document.hidden && refreshPending.current && !pauseRefresh) {
        refreshPending.current = false
        refresh(n => n + 1)
      }
    }
    const visibility = () => document.hidden ? leave() : resume()
    resume()
    window.addEventListener("blur", leave)
    window.addEventListener("focus", resume)
    document.addEventListener("visibilitychange", visibility)
    return () => {
      window.removeEventListener("blur", leave)
      window.removeEventListener("focus", resume)
      document.removeEventListener("visibilitychange", visibility)
    }
  }, [pauseRefresh])
  useEffect(() => {
    const controller = new AbortController()
    fetch(`/api/creator-hall?page=${page}`, { signal: controller.signal, cache: "no-store" })
      .then(response => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(result => {
        if (controller.signal.aborted) return
        setData(result)
        if (page === 1) void mutate("/api/creator-hall?page=1", result, { revalidate: false })
      })
      .catch(() => { if (!controller.signal.aborted) setData({ state: "unavailable" }) })
    return () => controller.abort()
  }, [page, revision, delivery])

  useEffect(() => {
    if (!detail?.assets) {
      setProductDetail(undefined)
      setDetailLoading(false)
      setDetailError("")
      return
    }
    const controller = new AbortController()
    setProductDetail(undefined)
    setDetailLoading(true)
    setDetailError("")
    fetch(`/api/creator-hall/products/${encodeURIComponent(detail.item.id)}`, {
      signal: controller.signal,
      cache: "no-store",
    })
      .then(async response => {
        const body = await response.json().catch(() => ({}))
        if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "无法加载商品档案")
        return body as Product
      })
      .then(result => {
        if (!controller.signal.aborted) {
          setProductDetail({ ...detail.item, ...result })
          setDetailLoading(false)
        }
      })
      .catch(e => {
        if (!controller.signal.aborted) {
          setDetailError(e instanceof Error && e.message ? e.message : "无法加载商品档案，请重试")
          setDetailLoading(false)
        }
      })
    return () => controller.abort()
  }, [detail?.assets, detail?.item.id, detailRetry])

  const ready = data?.state === "enabled"
  useEffect(() => {
    if (!ready || !initialProduct) return
    if (linkedTask.current) linkedTask.current.scrollIntoView({ block: "center" })
    else setError(`当前账号未找到「${initialProduct}」对应的接单记录，请核对账号和本地素材。`)
  }, [ready, initialProduct])

  const activeDetail = productDetail ?? detail?.item
  const acceptedRemotes = new Set(
    data?.state === "enabled" ? data.tasks.map(t => t.remote) : []
  )
  const importedByRemote = new Map(
    data?.state === "enabled"
      ? data.tasks.filter(t => t.localExists !== false).map(t => [t.remote, t] as const)
      : []
  )
  const itemByRemote = new Map(
    data?.state === "enabled" ? data.items.map(item => [item.id, item] as const) : []
  )
  const visibleItems = data?.state === "enabled"
    ? (unacceptedOnly ? data.items.filter(item => !acceptedRemotes.has(item.id)) : data.items)
    : []
  const detailLocalProduct = activeDetail?.localProduct ?? (detail ? importedByRemote.get(detail.item.id)?.product : undefined)

  function acceptButton(item: Product) {
    const loading = busyKey === `import:${item.id}`
    return <button className={`soft-accent-btn ${styles.primary}`} disabled={!!busy || item.imageCount === 0}
      data-loading={loading || undefined} aria-busy={loading} onClick={() => acceptProduct(item.id)}>
      {loading
        ? <><LoaderCircle size={15} className="animate-spin" aria-hidden="true" />导入中…</>
        : <><Check size={15} aria-hidden="true" />接单并导入</>}
    </button>
  }

  function detailActions(item: Product) {
    const product = importedByRemote.get(item.id)?.product
    if (!product) return acceptButton(item)
    function create(method: Method) {
      if (!product) return
      showDetail(undefined)
      onCreate(method, product)
    }
    return <>
      <button className="outline-btn" disabled={!!busy || item.imageCount === 0} onClick={() => create("remakes")}>
        <Layers size={16} aria-hidden="true" />爆款复刻
      </button>
      <button className={`soft-accent-btn ${styles.primary}`} disabled={!!busy || item.imageCount === 0}
        onClick={() => create("cover-planning")}>
        <Sparkles size={16} aria-hidden="true" />灵感创作
      </button>
    </>
  }

  const assetUrl = (item: Product, number: number) =>
    `/api/creator-hall/assets/${data?.state === "enabled" ? data.accountId : 0}/${item.id}/${number}`

  return <div className={`main-inner ${styles.page}`}>
    {busy && !delivery && !review && !cancelTarget && !detail && <div role="status" className={`${styles.busyStatus} mb-4`}>
      <LoaderCircle size={16} className="animate-spin shrink-0" aria-hidden="true" />
      <span>{busy}</span>
    </div>}
    {error && !review && !cancelTarget && !detail && <p className="authorization-notice" role="alert">{error}</p>}
    {!data ? <div role="status" className={styles.loadingState}>
      <LoaderCircle size={18} className="animate-spin shrink-0" aria-hidden="true" />
      <span>正在读取创作人信息…</span>
    </div> : data.state !== "enabled" ? (
      <div className={styles.card}>
        <p>{messages[data.state]}</p>
        {data.state === "unavailable" && <button className="outline-btn self-start" onClick={() => refresh(n => n + 1)}>重试</button>}
        <a className="outline-btn self-start" href={hallUrl} target="_blank" rel="noreferrer">
          {data.state === "apply" ? "申请成为创作人" : data.state === "rejected" ? "修改申请" : "打开灵途代做任务大厅"}
        </a>
      </div>
    ) : <div className={styles.layout}>
      <CreatorLevel tier={data.tier} submissionLimit={data.submissionLimit} productLimit={data.productLimit} acceptedCount={data.acceptedCount} />
      <div className={styles.products}>
        <div className={styles.taskTypes}>
          <nav className={styles.tabs} aria-label="任务广场分区">
            {(Object.keys(hallRoutes) as HallRoute[]).map(path =>
              <a key={path} href={busy ? undefined : "#" + path + query} aria-disabled={!!busy}
                aria-current={route === path ? "page" : undefined}
                onClick={() => { if (delivery && path === route) refresh(n => n + 1) }}>
                {hallRoutes[path]}
                {path === "creator-hall/delivery" && !!data.deliveries?.length &&
                  <span className={styles.tabCount}>{data.deliveries.length}</span>}
              </a>)}
          </nav>
          <div className={styles.toolbarActions}>
            {route === "creator-hall" && <button type="button" className={`outline-btn ${styles.filterToggle}`}
              aria-pressed={unacceptedOnly} onClick={() => setUnacceptedOnly(!unacceptedOnly)}>
              <span className={styles.switchTrack} aria-hidden="true" />
              只看未接单
            </button>}
            <button type="button" className={`outline-btn ${styles.guideButton}`} onClick={() => setGuide(true)}><BookOpen size={16} />使用指南</button>
          </div>
        </div>
        {!delivery && data.developmentDirectionProducts?.map(p => <Directions key={p.id} product={p} local />)}
        {delivery ? <div className={styles.taskList}>
          {data.developmentDeliveries !== undefined && <DeliveryList busyKey={busyKey} busy={!!busy} act={act} rows={data.developmentDeliveries} development />}
          <DeliveryList busyKey={busyKey} busy={!!busy} act={act} rows={data.deliveries} />
        </div> : route === "creator-hall/mine" ? data.tasks.length ? <section className={styles.orders} aria-label="已接单商品">
          <div className={styles.orderHeader} aria-hidden="true">
            <span>商品信息</span>
            <div className={styles.taskMetrics}><span>可投稿</span><span>已提交</span><span>已选中</span></div>
            <span>操作</span>
          </div>
          {data.tasks.map(task => {
            const suggested = itemByRemote.get(task.remote)?.suggestedCount
            const submitted = task.submittedCount ?? task.posts.reduce((sum, p) => sum + (p.batch ? p.count : 0), 0)
            const selectedNum = task.selectedCount ?? (submitted === 0 ? 0 : null)
            const pendingPosts = task.posts.filter(p => !p.batch)
            const acceptedAt = displayTime(task.createdAt ?? undefined, true)
            const thumbUrl = `/api/creator-hall/assets/${data.accountId}/${task.remote}/1`
            const linked = task.localExists && task.product === initialProduct
            return <article className={styles.orderRow} key={task.key} ref={linked ? linkedTask : undefined}
              aria-current={linked || undefined}>
              <div className={styles.orderMain}>
                <div className={styles.taskThumb} aria-hidden="true">
                  <Asset key={thumbUrl} url={thumbUrl} name="" />
                </div>
                <div className={styles.taskInfo}>
                  <div className={styles.taskTitleRow}>
                    <strong className="break-all">{task.product}</strong>
                    {task.localExists === false && <span className={styles.missingBadge}>本地素材已移除</span>}
                  </div>
                  <Directions product={data.directionProducts?.find(p => p.id === task.remote) ?? itemByRemote.get(task.remote)} />
                  {acceptedAt && <div className={styles.taskMeta}>
                    <span className={styles.taskTime}>
                      <Clock size={13} aria-hidden="true" />
                      接单时间 {acceptedAt}
                    </span>
                  </div>}
                </div>
                <div className={styles.taskMetrics}>
                  <div className={styles.metricItem}
                    title={suggested != null
                      ? "本次建议投稿量已考虑个人额度。商家各产品共享容量，实际可投数量以提交时为准。"
                      : "当前页未匹配到该商品的实时名额，实际可投数量以投稿核对为准"}>
                    <span className={styles.metricLabel}>可投稿</span>
                    <span className={styles.metricValue}>
                      {suggested != null ? <><b>{suggested}</b><small>张</small></> : <b>—</b>}
                    </span>
                  </div>
                  <div className={styles.metricItem}>
                    <span className={styles.metricLabel}>已提交</span>
                    <span className={styles.metricValue}><b>{submitted}</b><small>张</small></span>
                  </div>
                  <div className={styles.metricItem}
                    title={task.selectedCount == null && submitted > 0 ? "更新灵途 CLI 后可同步线上选中数" : undefined}>
                    <span className={styles.metricLabel}>已选中</span>
                    <span className={styles.metricValue} data-positive={(selectedNum ?? 0) > 0 || undefined}>
                      {selectedNum != null ? <><b>{selectedNum}</b><small>张</small></> : <b>—</b>}
                    </span>
                  </div>
                </div>
                <div className={styles.taskActions}>
                  <button type="button" className="icon-btn" disabled={!!busy}
                    aria-label={`取消「${task.product}」创作`} title="取消创作" aria-haspopup="dialog"
                    onClick={() => { setError(""); setDeleteLocal(false); setCancelTarget(task) }}>
                    <X size={18} aria-hidden="true" />
                  </button>
                  <button type="button" className="soft-accent-btn" disabled={!!busy}
                    aria-label={`复制「${task.product}」的投稿指令`} title="复制投稿指令"
                    onClick={() => void copySubmission(task)}>
                    <Copy size={15} aria-hidden="true" />复制投稿指令
                  </button>
                </div>
              </div>
              {pendingPosts.length > 0 && <div className={styles.pendingList}>
                {pendingPosts.map(p => <p key={p.request} className="text-sm break-all">
                  {p.count} 张 · <button className="outline-btn" disabled={!!busy}
                    onClick={() => void perform("正在核对投稿…", async () => {
                      const receipt = await post<{batch?: string}>(task.key + "/receipt/" + p.request)
                      if (receipt.batch) {
                        onNotify("已核实投稿批次 " + receipt.batch)
                        refresh(n => n + 1)
                        return
                      }
                      onNotify("暂未查到回执，请稍后再核对或通过投稿指令查询")
                    })}>结果待确认 · 核对回执</button>
                </p>)}
              </div>}
            </article>
          })}
        </section> : <div className={styles.card}>
          <p>你还没有导入商品。请在任务广场选择商品，点击「接单并导入」。</p>
          <button className="soft-accent-btn self-start" onClick={() => window.location.hash = "creator-hall"}>查看可投稿商品</button>
        </div> : <>
        {visibleItems.length ? <div className={styles.grid} aria-label="可投稿商品">
          {visibleItems.map(item => {
            const imported = importedByRemote.get(item.id)
            return <article key={item.id} className={styles.card}>
              <div className={styles.summary}>
                <button className={styles.thumb} aria-label={"查看" + item.name + "素材"}
                  onClick={() => showDetail({ item, assets: true })}>
                  {item.imageCount ? <Asset key={assetUrl(item, 1)} url={assetUrl(item, 1)} name="" /> : <Package size={26} />}
                </button>
                <div className={styles.summaryMeta}>
                  <div className={styles.titleRow}>
                    <h2 title={item.name}>{item.name}</h2>
                    {imported && <span className={styles.importedBadge} title={`已导入本机产品库：${imported.product}`}>
                      <Check size={12} aria-hidden="true" />已导入
                    </span>}
                  </div>
                  <span>{item.imageCount == null ? "商品素材" : item.imageCount ? item.imageCount + " 张素材" : "暂无图片素材"}</span>
                </div>
              </div>
              {(item.description || item.sellingPoints) && <p>{item.description || item.sellingPoints}</p>}
              <Directions product={item} />
              <Availability product={item} limit={data.submissionLimit} />
              <div className={styles.actions}>
                <button className="outline-btn" onClick={() => showDetail({ item, assets: true })}><Images size={15} />查看素材</button>
                {imported ? <button className={`soft-accent-btn ${styles.primary}`} disabled={!!busy || item.imageCount === 0}
                  onClick={() => showDetail({ item, assets: false })}><Sparkles size={15} />继续创作</button> : acceptButton(item)}
              </div>
            </article>
          })}
        </div> : data.items.length && unacceptedOnly ? <div className={styles.card}>
          <p role="status">当前页商品均已接单。</p>
          <button type="button" className="soft-accent-btn self-start" onClick={() => setUnacceptedOnly(false)}>显示全部商品</button>
        </div> : <p role="status">暂无可投稿的商品</p>}
        {(page > 1 || data.hasMore) && <div className="flex items-center justify-center gap-3 mt-5">
          <button className="outline-btn" disabled={!!busy || page === 1} onClick={() => { setData(undefined); setPage(page - 1) }}>上一页</button>
          第 {page} 页
          <button className="outline-btn" disabled={!!busy || !data.hasMore} onClick={() => { setData(undefined); setPage(page + 1) }}>下一页</button>
        </div>}
        </>}
      </div>
      {detail && <CoverDetailDialog title={activeDetail?.name ?? detail.item.name} closeLabel="关闭商品详情" busy={!!busy}
        className={detail.assets ? styles.assetDialog : "cover-planning-dialog"} onClose={() => { showDetail(undefined); setError("") }}>
        {detail.assets ? (
          <div className={styles.assetDialogLayout}>
            <div className={styles.assetColumns}>
              <section className={styles.assetSection} aria-label="产品素材">
                {(activeDetail?.imageCount ?? 0) > 0 ? <>
                  <strong>产品素材 · 点击查看原图</strong>
                  <div className={styles.images}>
                    {Array.from({ length: activeDetail?.imageCount ?? 0 }, (_, i) =>
                      <a key={i} href={assetUrl(detail.item, i + 1)} target="_blank" rel="noreferrer">
                        <Asset url={assetUrl(detail.item, i + 1)} name={"查看原图 " + (i + 1)} />
                      </a>)}
                  </div>
                </> : <span>暂无图片素材</span>}
              </section>
              <section className={styles.assetSection} aria-label="商品档案" tabIndex={0}>
                <Directions product={activeDetail ?? detail.item} />
                <Availability product={activeDetail ?? detail.item} limit={data.submissionLimit} />
                {detailLocalProduct && !detailLoading && !detailError && (
                  activeDetail?.hasUpdate ? (
                    <div className={styles.updateBanner} role="status">
                      <div className={styles.bannerText}>
                        <strong>线上商家资料有更新</strong>
                        <span>
                          {[
                            activeDetail.documentChanged && "产品文档已更新",
                            activeDetail.imageCountChanged && `参考图数量变化（本地 ${activeDetail.localImageCount ?? 0} 张 → 线上 ${activeDetail.imageCount ?? 0} 张）`,
                            activeDetail.bindingChanged && "商品授权或资料版本已变化",
                          ].filter(Boolean).join("；")}
                          。同步只会更新商家原始文档并补入新增参考图，不会覆盖你在产品库中整理的清单和备注。
                        </span>
                      </div>
                      <div className={styles.bannerActions}>
                        <button className="outline-btn" disabled={!!busy}
                          data-loading={busyKey === `sync:${detail.item.id}` || undefined}
                          onClick={() => syncRemote(detail.item.id)}>
                          {busyKey === `sync:${detail.item.id}`
                            ? <><LoaderCircle size={14} className="animate-spin" aria-hidden="true" />同步中…</>
                            : <><RefreshCw size={14} aria-hidden="true" />同步线上更新</>}
                        </button>
                        {onOpenProduct && <button className="outline-btn" disabled={!!busy}
                          onClick={() => { showDetail(undefined); onOpenProduct(detailLocalProduct) }}>
                          <FolderOpen size={14} aria-hidden="true" />前往产品库
                        </button>}
                      </div>
                    </div>
                  ) : (
                    <div className={styles.localBanner}>
                      <div className={styles.bannerText}>
                        <strong><Check size={14} aria-hidden="true" />已导入本机产品库：{detailLocalProduct}</strong>
                        <span>与线上资料一致，直接复用本地已整理的档案与参考图。</span>
                      </div>
                      {onOpenProduct && <button className="outline-btn shrink-0" disabled={!!busy}
                        onClick={() => { showDetail(undefined); onOpenProduct(detailLocalProduct) }}>
                        <FolderOpen size={14} aria-hidden="true" />前往产品库
                      </button>}
                    </div>
                  )
                )}
                {detailLoading ? (
                  <div role="status" className={styles.loadingState}>
                    <LoaderCircle size={16} className="animate-spin shrink-0" aria-hidden="true" />
                    <span>正在加载商品档案…</span>
                  </div>
                ) : detailError ? (
                  <div role="alert" className={styles.detailError}>
                    <p>{detailError}</p>
                    <button className="outline-btn self-start" onClick={() => setDetailRetry(n => n + 1)}>重试</button>
                  </div>
                ) : activeDetail?.document ? (
                  <div className={styles.profileBlock}>
                    <strong>商品档案</strong>
                    <div className={`markdown ${styles.document}`}>
                      <Markdown remarkPlugins={[remarkGfm]}
                        components={{ a: ({ children }) => <span>{children}</span>, img: ({ alt }) => <span>{alt}</span> }}>
                        {activeDetail.document}
                      </Markdown>
                    </div>
                  </div>
                ) : (
                  <div className={styles.profileBlock}>
                    {activeDetail?.description && <><strong>产品介绍</strong><p>{activeDetail.description}</p></>}
                    {activeDetail?.sellingPoints && <><strong>核心卖点</strong><p>{activeDetail.sellingPoints}</p></>}
                  </div>
                )}
                <small>
                  {detailLocalProduct
                    ? `已导入本机产品库（${detailLocalProduct}），选择创作方式后直接复用本地档案，不会重复导入。`
                    : "点击「接单并导入」后，商品资料和参考图会保存到本机产品库，仅供本商品创作。"}
                </small>
              </section>
            </div>
            {busy && <div role="status" className={styles.busyStatus}>
              <LoaderCircle size={16} className="animate-spin shrink-0" aria-hidden="true" />
              <span>{busy}</span>
            </div>}
            {error && <p role="alert" className={styles.errorText}>{error}</p>}
            <div className={`${styles.actions} ${styles.assetActions}`}>
              {detailActions(activeDetail ?? detail.item)}
            </div>
          </div>
        ) : (
          <div className={styles.details}>
            <Availability product={detail.item} limit={data.submissionLimit} />
            {detailLocalProduct ? (
              <div className={styles.localBanner}>
                <div className={styles.bannerText}>
                  <strong><Check size={14} aria-hidden="true" />已导入本机产品库：{detailLocalProduct}</strong>
                  <span>选择创作方式后将直接复用本地已整理的档案与参考图，不会重复导入或覆盖你的修改。</span>
                </div>
                <div className={styles.bannerActions}>
                  {onOpenProduct && <button className="outline-btn" disabled={!!busy}
                    onClick={() => { showDetail(undefined); onOpenProduct(detailLocalProduct) }}>
                    <FolderOpen size={14} aria-hidden="true" />前往产品库
                  </button>}
                  <button className="outline-btn" disabled={!!busy}
                    onClick={() => showDetail({ item: detail.item, assets: true })}>
                    <Images size={14} aria-hidden="true" />核对线上资料
                  </button>
                </div>
              </div>
            ) : (
              <p>点击「接单并导入」后，商品资料和参考图会保存到本机产品库，仅供本商品创作。</p>
            )}
            <small>灵感创作会生成一组候选封面。爆款复刻需要你提供参考帖链接。</small>
            {busy && <div role="status" className={styles.busyStatus}>
              <LoaderCircle size={16} className="animate-spin shrink-0" aria-hidden="true" />
              <span>{busy}</span>
            </div>}
            {error && <p role="alert">{error}</p>}
            <div className={styles.actions}>
              {detailActions(detail.item)}
            </div>
          </div>
        )}
      </CoverDetailDialog>}
    </div>}
    {guide && <CoverDetailDialog title="使用指南" className="cover-planning-dialog" onClose={() => setGuide(false)} closeLabel="关闭指南">
      <div className={styles.guide}>
        <strong>为商家创作并提交封面</strong>
        <ol>
          <li>在「任务广场」查看商品素材，点击「接单并导入」，商品资料和参考图会保存到本机产品库。</li>
          <li>准备创作时，在「创作中心」选择创作方式和已导入的商品，把工作台生成的指令发给 Agent，在「任务中心」审核并确认交付。</li>
          <li>回到「已接单」，点击「复制投稿指令」发给 Agent 核对并投稿。实际名额以提交时为准。</li>
          <li>商家下单后，到「待交付」核对封面编号，点击「接单」，复制制作指令给 Agent。完成后点击「预览交付」，核对图片和文案再提交。提交验收后，该篇会从列表移出。</li>
        </ol>
        <p>投稿样稿消耗你的算力。制作和改稿优先使用商家冻结的生成预算，预算不足时暂停。可申请追加，或在网页制作任务中逐张确认自付差额。商家验收正式作品后，按接单约定计算收益。</p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <a className="outline-btn" href={hallUrl} target="_blank" rel="noreferrer">代做任务大厅<ExternalLink size={14} aria-hidden /></a>
          <button className="soft-accent-btn" onClick={() => setGuide(false)}>知道了</button>
        </div>
      </div>
    </CoverDetailDialog>}
    {review && <CoverDetailDialog title={review.proof ? "预览交付" : "确认接单"}
      subtitle={(review.job.development ? "本机测试站" : "正式站") + " · " + review.row.code}
      busy={!!busy} onClose={() => { setReview(undefined); setError("") }} closeLabel="关闭确认" className="cover-planning-dialog">
      <div className={styles.guide}>
        <strong>{review.row.product} · 第 {review.row.position} 篇 · {review.row.platform ? "平台代做" : "个人任务"}</strong>
        <Feedback row={review.row} />
        {review.proof ? <>
          <div className={styles.proofImages}>
            {review.proof.images.map((src, i) => <figure key={i}>
              <img src={src} alt={"第 " + (i + 1) + " 张"} />
              <figcaption>{i ? "第 " + (i + 1) + " 张" : "封面"}</figcaption>
            </figure>)}
          </div>
          <label>标题<input aria-label="标题" className={styles.proofField} maxLength={200} value={review.proof.title}
            onChange={e => setReview({ ...review, proof: { ...review.proof!, title: e.target.value } })} /></label>
          <label>正文<textarea aria-label="正文" rows={5} className={styles.proofField} maxLength={5000} value={review.proof.text}
            onChange={e => setReview({ ...review, proof: { ...review.proof!, text: e.target.value } })} /></label>
          <p>将按上方顺序提交 {review.proof.images.length} 张原图和文案给商家验收。</p>
        </> : <p>确认后，这篇图文将进入制作中。你可以复制制作指令，获取商家选中的封面和商品素材。</p>}
        {busy && <p role="status">{busy}</p>}
        {error && <p className="authorization-notice" role="alert">{error}</p>}
        <div className={styles.taskActions}>
          <button className="outline-btn" disabled={!!busy} onClick={() => { setReview(undefined); setError("") }}>取消</button>
          <button className="soft-accent-btn" disabled={!!busy || !!(review.proof && (!review.proof.title.trim() || !review.proof.text.trim()))}
            onClick={confirmJob}>{review.proof ? "确认提交验收" : "确认接单"}</button>
        </div>
      </div>
    </CoverDetailDialog>}
    {manualCopy && <ManualCopyDialog title={manualCopy.title} text={manualCopy.text} onClose={() => setManualCopy(undefined)} />}
    {cancelTarget && <CoverDetailDialog title="取消创作该商品" subtitle={cancelTarget.product}
      busy={!!busy} closeLabel="关闭取消确认" className="cover-planning-dialog"
      onClose={() => { setCancelTarget(undefined); setDeleteLocal(false); setError("") }}>
      <div className={styles.details}>
        <p>取消后，该商品会从「已接单」中移出。已投稿到灵途代做的封面和统计不受影响，之后也可在「任务广场」重新接单。</p>
        {cancelTarget.localExists !== false && !(cancelTarget.linkedExisting ?? !cancelTarget.product.startsWith("广场-")) && (
          <label className={styles.cancelOption}>
            <input type="checkbox" checked={deleteLocal} disabled={!!busy}
              onChange={e => setDeleteLocal(e.target.checked)} />
            <span>同时删除本地导入的商品素材（产品素材/{cancelTarget.product}）</span>
          </label>
        )}
        {error && <p role="alert" className={styles.errorText}>{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button className="outline-btn" disabled={!!busy}
            onClick={() => { setCancelTarget(undefined); setDeleteLocal(false); setError("") }}>
            再想想
          </button>
          <button className="soft-accent-btn" disabled={!!busy}
            data-loading={busyKey === `cancel:${cancelTarget.key}` || undefined}
            onClick={confirmCancel}>
            {busyKey === `cancel:${cancelTarget.key}`
              ? <><LoaderCircle size={15} className="animate-spin" aria-hidden="true" />取消中…</>
              : "确认取消创作"}
          </button>
        </div>
      </div>
    </CoverDetailDialog>}
  </div>
}
