import { useEffect, useRef, useState } from "react"
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileText,
  FolderOpen,
  ImageOff,
  LoaderCircle,
  X,
} from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { displayTime, imageUrl, pageLabel, productName, progressLabel, progressStage, seriesUrl, type Board, type Series } from "./data"

export function SeriesDialog({ series, source, onClose, onBoardChange }: {
  series: Series
  source?: string
  onClose: () => void
  onBoardChange: (board: Board) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [index, setIndex] = useState(0)
  const [tab, setTab] = useState<"pages" | "plan">("pages")
  const [plan, setPlan] = useState<string | null>(null)
  const [planError, setPlanError] = useState(false)
  const [retry, setRetry] = useState(0)
  const [message, setMessage] = useState("")
  const [copied, setCopied] = useState(false)
  const [feedbackPage, setFeedbackPage] = useState<number | null>(null)
  const [note, setNote] = useState("")
  const [saving, setSaving] = useState(false)
  const pages = series.pages
  const active = Math.min(index, Math.max(0, pages.length - 1))
  const current = pages[active]
  const stage = progressStage(series)
  const [broken, setBroken] = useState("")
  const full = current?.image ? imageUrl(series, current) : ""
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    const before = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => {
      dialog.close()
      document.body.style.overflow = before
    }
  }, [])
  useEffect(() => {
    if (tab !== "plan" || !series.publication) return
    const controller = new AbortController()
    setPlanError(false)
    fetch(seriesUrl(series.id) + "/publication", { signal: controller.signal })
      .then(async (r) => {
        if (!r.ok) throw Error()
        const body = await r.json()
        if (!controller.signal.aborted) setPlan(body.text)
      })
      .catch(() => {
        if (!controller.signal.aborted) setPlanError(true)
      })
    return () => controller.abort()
  }, [tab, series.id, series.publication, series.updatedAt, retry])
  async function openFolder() {
    setMessage("")
    try {
      const r = await fetch(seriesUrl(series.id) + "/open", { method: "POST" })
      if (!r.ok) throw Error()
    } catch {
      setMessage("打开目录失败，请检查成品目录是否仍在原位置。")
    }
  }
  async function copyPlan() {
    try {
      await navigator.clipboard.writeText(plan ?? "")
      setCopied(true)
    } catch {
      setMessage("复制失败，可选中发布计划正文后复制。")
    }
  }
  async function confirm(action: "deliver" | "revise" | "discard") {
    if (!series.reviewToken || saving) return
    setSaving(true)
    setMessage("")
    try {
      const response = await fetch(seriesUrl(series.id) + "/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, token: series.reviewToken, page: feedbackPage, note }),
      })
      const result = await response.json()
      if (!response.ok) {
        setMessage(typeof result.detail === "string" ? result.detail : "操作未完成，请刷新后重试。")
        return
      }
      onBoardChange(result)
      setFeedbackPage(null)
      setNote("")
      if (action === "discard") onClose()
      if (action === "deliver") {
        setPlan(null)
        setTab("plan")
      }
    } catch {
      setMessage("暂时无法确认操作结果，请刷新后查看当前状态。")
    } finally {
      setSaving(false)
    }
  }
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => setCopied(false), 1800)
    return () => window.clearTimeout(timer)
  }, [copied])
  const move = (step: number) => setIndex(Math.min(Math.max(active + step, 0), pages.length - 1))
  return (
    <dialog
      ref={ref}
      aria-labelledby="detail-title"
      className="detail-dialog"
      onCancel={(e) => {
        e.preventDefault()
        onClose()
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
      onKeyDown={(e) => {
        if (e.altKey || e.ctrlKey || e.metaKey || !pages.length) return
        if (e.key === "ArrowLeft") {
          e.preventDefault()
          move(-1)
        } else if (e.key === "ArrowRight") {
          e.preventDefault()
          move(1)
        }
      }}
    >
      <div className="dialog-shell">
        <header className="dialog-heading">
          <div className="min-w-0">
            <p>
              {productName(series.product)}
              <span> / </span>
              {series.date || progressLabel[stage]}
              {source && /^https?:\/\//i.test(source) && (
                <>
                  <span> / </span>
                  <a className="underline" href={source} target="_blank" rel="noreferrer">参考帖</a>
                </>
              )}
            </p>
            <h2 id="detail-title">{series.name}</h2>
          </div>
          <button className="icon-btn close-btn" onClick={onClose} aria-label="关闭详情" autoFocus>
            <X size={21} />
          </button>
        </header>
        <div className="dialog-body">
          <div className="viewer">
            {full && broken !== full ? (
              <img
                src={full}
                className="large-image"
                alt={series.name + "，第 " + current.number + " 页"}
                onError={() => setBroken(full)}
              />
            ) : (
              <div className="no-image">
                <ImageOff size={28} />
                <p>{full ? "图片暂不可用" : current ? pageLabel[current.status] : "正在准备逐页计划"}</p>
              </div>
            )}
            {pages.length > 0 && (
              <div className="viewer-pager">
                <button aria-label="上一页" disabled={active === 0} onClick={() => move(-1)}>
                  <ChevronLeft size={17} />
                </button>
                <span>
                  {active + 1} / {pages.length}
                </span>
                <button aria-label="下一页" disabled={active === pages.length - 1} onClick={() => move(1)}>
                  <ChevronRight size={17} />
                </button>
              </div>
            )}
          </div>
          <div className="detail-side">
            <div className="tabs detail-tabs">
              <button className={tab === "pages" ? "active" : ""} onClick={() => setTab("pages")}>
                逐页进度
              </button>
              <button className={tab === "plan" ? "active" : ""} onClick={() => setTab("plan")}>
                发布计划
              </button>
            </div>
            <div className="detail-scroll">
              {tab === "pages" ? (
                <>
                  <div className="detail-status">
                    <span>{progressLabel[stage]}</span>
                    <small>
                      {displayTime(series.updatedAt) && "更新于 " + displayTime(series.updatedAt)}
                    </small>
                  </div>
                  {series.attention && (
                    <p className="action-error attention-message">待确认 · {series.attention}</p>
                  )}
                  {pages.length === 0 && <p className="muted">逐页计划准备好后会显示在这里。</p>}
                  {pages.map((p, i) => (
                    <button
                      key={p.number}
                      className={"page-row " + (i === active ? "active" : "")}
                      aria-pressed={i === active}
                      onClick={() => setIndex(i)}
                    >
                      <span className="page-thumb">
                        {p.image ? (
                          <img src={imageUrl(series, p, true)} alt="" loading="lazy" />
                        ) : (
                          <ImageOff size={16} />
                        )}
                      </span>
                      <span>
                        <strong>第 {p.number} 页</strong>
                        {p.feedback && <small className="page-feedback">{p.feedback}</small>}
                      </span>
                      <span
                        className={
                          "status-pill " +
                          (["failed", "review", "rework", "compose"].includes(p.status) ? "attention" : "")
                        }
                      >
                        {pageLabel[p.status]}
                      </span>
                    </button>
                  ))}
                </>
              ) : !series.publication ? (
                <div className="empty compact">
                  <FileText size={25} />
                  <p>发布计划尚未就绪</p>
                </div>
              ) : planError ? (
                <div className="empty compact">
                  <p>发布计划读取失败</p>
                  <button className="outline-btn" onClick={() => setRetry((v) => v + 1)}>
                    重试
                  </button>
                </div>
              ) : plan === null ? (
                <div className="empty compact">
                  <LoaderCircle size={22} className="animate-spin" />
                  <p>正在读取发布计划</p>
                </div>
              ) : (
                <>
                  <button className="copy-btn" onClick={copyPlan}>
                    {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "已复制" : "复制全文"}
                  </button>
                  <article className="markdown">
                    <Markdown
                      remarkPlugins={[remarkGfm]}
                      components={{
                        a: ({ children, href }) => (
                          <a
                            href={/^https?:\/\//i.test(href ?? "") ? href : undefined}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {children}
                          </a>
                        ),
                        img: ({ alt }) => <span>{alt}</span>,
                      }}
                    >
                      {plan}
                    </Markdown>
                  </article>
                </>
              )}
            </div>
            {message && (
              <p role="alert" className="action-error">
                {message}
              </p>
            )}
            {stage === "review" && series.reviewToken && (
              <div className="detail-foot review-actions">
                {feedbackPage !== null ? (
                  <form onSubmit={(event) => { event.preventDefault(); void confirm("revise") }}>
                    <label>
                      第 {feedbackPage} 页修改意见
                      <textarea rows={2} maxLength={2000} value={note} onChange={(event) => setNote(event.target.value)} />
                    </label>
                    <div className="review-buttons">
                      <button type="submit" className="outline-btn review-primary" disabled={saving || !note.trim()}>保存意见</button>
                      <button type="button" className="outline-btn" disabled={saving} onClick={() => setFeedbackPage(null)}>取消</button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="review-buttons">
                      <button type="button" className="outline-btn review-primary" disabled={saving || !series.canDeliver}
                        onClick={() => void confirm("deliver")}>确认交付</button>
                      <button type="button" className="outline-btn" disabled={saving || !current?.image}
                        onClick={() => {
                          setFeedbackPage(current.number)
                          setNote(current.feedback ?? "")
                        }}>修改本页</button>
                      <button type="button" className="outline-btn" disabled={saving}
                        onClick={() => void confirm("discard")}>不采用这套</button>
                    </div>
                    {saving && <small role="status">正在保存…</small>}
                    {!series.canDeliver && !saving && <small>逐页质检、修改和发布计划就绪后可确认交付。</small>}
                  </>
                )}
              </div>
            )}
            {series.folder && (
              <div className="detail-foot">
                <button onClick={openFolder} className="outline-btn">
                  <FolderOpen size={16} />
                  打开成品目录
                </button>
              </div>
            )}
          </div>
        </div>
      </div>
    </dialog>
  )
}
