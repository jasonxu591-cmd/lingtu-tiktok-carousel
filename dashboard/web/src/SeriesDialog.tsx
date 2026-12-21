import useSWR from "swr"
import { Frame } from "./Storyboard"
import { Favorite } from "./SketchArt"
import type { PlanningDraft } from "./data"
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
  Pencil,
  X,
} from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import { displayTime, imageUrl, pageLabel, productName, progressStage, seriesProgressLabel, seriesUrl, type Board, type Series } from "./data"

type Publication = { text: string; version: string; editable: boolean }

export function SeriesDialog({ series, source, onClose, onBoardChange }: {
  series: Series
  source?: string
  onClose: () => void
  onBoardChange: (board: Board) => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const [compare,setCompare]=useState<"off"|"draft"|"source">("off")
  const {data:draft}=useSWR<PlanningDraft>(series.hasStoryboard?"/api/storyboard/draft/"+series.id:null,async (url:string)=>(await fetch(url)).json())
  const [archiveError,setArchiveError]=useState("")
  const [index, setIndex] = useState(0)
  const [tab, setTab] = useState<"pages" | "plan">("pages")
  const [plan, setPlan] = useState<Publication | null>(null)
  const [planEdit, setPlanEdit] = useState<{ text: string; version: string } | null>(null)
  const [planSaved, setPlanSaved] = useState(false)
  const [planError, setPlanError] = useState(false)
  const [retry, setRetry] = useState(0)
  const [message, setMessage] = useState("")
  const [copied, setCopied] = useState(false)
  const [imageCopy, setImageCopy] = useState<{ url: string; status: "copied" | "failed" } | null>(null)
  const [feedbackPage, setFeedbackPage] = useState<number | null>(null)
  const feedbackButton = useRef<HTMLButtonElement>(null)
  const [note, setNote] = useState("")
  const [saving, setSaving] = useState(false)
  const pages = series.pages
  const active = Math.min(index, Math.max(0, pages.length - 1))
  const current = pages[active]
  const planPage=draft?.pages[(current?.number??1)-1]
  const sketchPage=planPage&&typeof planPage!=="string"&&planPage.sketch?planPage:null
  const comparing=sketchPage&&compare!=="off"&&current?.image
  const archive="/api/storyboard/archive/"+series.id+"/"+current?.number+"?v="+encodeURIComponent(series.updatedAt)
  const stage = progressStage(series)
  const canReview = stage === "review" && Boolean(series.reviewToken)
  const [broken, setBroken] = useState("")
  const [imageSize, setImageSize] = useState<{ url: string; ratio: number } | null>(null)
  const full = current?.image ? imageUrl(series, current) : ""
  const imageRatio = imageSize?.url === full ? imageSize.ratio : null
  const imageModel = current?.imageModel || "模型版本未记录"
  const modelLabel = current?.imageEdited ? "局部修图" : "生图模型"
  const imageCopyStatus = imageCopy?.url === full ? imageCopy.status : undefined
  const canOpenPlan = series.publication || Boolean(series.reviewToken)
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
    if (tab !== "plan" || !canOpenPlan) return
    const controller = new AbortController()
    setPlanError(false)
    fetch(seriesUrl(series.id) + "/publication", { signal: controller.signal })
      .then(async (r) => {
        if (!r.ok) throw Error()
        const body = await r.json()
        if (!controller.signal.aborted) setPlan(body)
      })
      .catch(() => {
        if (!controller.signal.aborted) setPlanError(true)
      })
    return () => controller.abort()
  }, [tab, series.id, canOpenPlan, series.updatedAt, series.reviewToken, retry])
  function close() {
    if (!saving && (!planEdit || window.confirm("关闭后，本次未保存的发布计划修改会丢失。确定关闭？")) &&
      leaveFeedback()) onClose()
  }
  async function savePlan() {
    if (!planEdit || saving) return
    setSaving(true)
    setMessage("")
    try {
      const response = await fetch(seriesUrl(series.id) + "/publication", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(planEdit),
      })
      const result = await response.json()
      if (!response.ok) {
        setMessage(typeof result.detail === "string" ? result.detail : "保存失败，请重试。")
        return
      }
      onBoardChange(result)
      setPlanEdit(null)
      setPlan(null)
      setPlanSaved(true)
      setRetry((value) => value + 1)
    } catch {
      setMessage("暂时无法确认保存结果，请重新打开发布计划核对。")
    } finally {
      setSaving(false)
    }
  }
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
      await navigator.clipboard.writeText(plan?.text ?? "")
      setCopied(true)
    } catch {
      setMessage("复制失败，可选中发布计划正文后复制。")
    }
  }
  async function copyImageAddress() {
    try {
      await navigator.clipboard.writeText(new URL(full, window.location.origin).href)
      setImageCopy({ url: full, status: "copied" })
    } catch {
      setImageCopy({ url: full, status: "failed" })
    }
  }
  async function confirm(action: "deliver" | "revise" | "discard") {
    if (!series.reviewToken || saving || planEdit) return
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
      if (action === "deliver" || action === "discard") onClose()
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
  useEffect(() => {
    if (!imageCopy) return
    const timer = window.setTimeout(() => setImageCopy(null), 1800)
    return () => window.clearTimeout(timer)
  }, [imageCopy])
  function leaveFeedback() {
    if (feedbackPage === null) return true
    if (saving) return false
    const original = pages.find((page) => page.number === feedbackPage)?.feedback ?? ""
    if (note !== original && !window.confirm("放弃尚未保存的修改意见？")) return false
    setFeedbackPage(null)
    setMessage("")
    return true
  }
  function selectPage(next: number) {
    if (next !== active && leaveFeedback()) setIndex(next)
  }
  const move = (step: number) => selectPage(Math.min(Math.max(active + step, 0), pages.length - 1))
  return (
    <dialog
      ref={ref}
      aria-labelledby="detail-title"
      className="detail-dialog"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
      onKeyDown={(e) => {
        if (e.target instanceof HTMLTextAreaElement || e.altKey || e.ctrlKey || e.metaKey || !pages.length) return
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
              {series.date || seriesProgressLabel(series)}
              {source && /^https?:\/\//i.test(source) && (
                <>
                  <span> / </span>
                  <a className="underline" href={source} target="_blank" rel="noreferrer">参考帖</a>
                </>
              )}
            </p>
            <h2 id="detail-title">{series.name}</h2>
          </div>
          <button className="icon-btn close-btn" onClick={close} aria-label="关闭详情" autoFocus>
            <X size={21} />
          </button>
        </header>
        <div className="dialog-body">
          <div className={comparing?"viewer sk-compare":"viewer"}>
            {comparing&&<section>
              <span>{compare==="draft"?"当前分镜预览":"当时提交的无字图"}</span>
              {compare==="draft"?<Frame key={active} page={sketchPage} large/>:
                archiveError===archive?<p>没有可核对的原始分镜</p>:<img src={archive} alt="提交时的无字参考" onError={()=>setArchiveError(archive)}/>}
            </section>}
            {full && broken !== full ? (
              <img
                src={full}
                className="large-image"
                alt={series.name + "，第 " + current.number + " 页"}
                onLoad={({ currentTarget: image }) => {
                  setImageSize({ url: full, ratio: image.naturalWidth / image.naturalHeight })
                }}
                onError={() => setBroken(full)}
              />
            ) : (
              <div className="no-image">
                <ImageOff size={28} />
                <p>{full ? "图片暂不可用" : current ? pageLabel[current.status] : "正在准备逐页计划"}</p>
              </div>
            )}
            {!comparing && full && broken !== full && (
              <div className="viewer-toolbar" style={{
                left: imageRatio ? `clamp(14px, calc((100cqw - 100cqh * ${imageRatio}) / 2 + 8px), 33cqw)` : undefined,
              }}>
                <span className="viewer-model">
                  {current.imageModel || current.imageEdited ? `${modelLabel} · ${imageModel}` : "生图模型未记录"}
                  {current.chargedCredits != null && ` · 本图实扣 ${current.chargedCredits} 算力`}
                </span>
                <button type="button" className="viewer-copy"
                  aria-label={`复制第 ${current.number} 页图片地址`} onClick={copyImageAddress}>
                  {imageCopyStatus === "copied" ? <Check size={15} /> : <Copy size={15} />}
                  <span aria-live="polite">
                    {imageCopyStatus === "copied" ? "已复制" : imageCopyStatus === "failed" ? "复制失败，重试" : "复制地址"}
                  </span>
                </button>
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
              <button className={tab === "plan" ? "active" : ""} onClick={() => {
                if (leaveFeedback()) setTab("plan")
              }}>
                发布计划
              </button>
            </div>
            <div className="detail-scroll">
              {tab === "pages" ? (
                <>
                  <div className="detail-status">
                    <span>{seriesProgressLabel(series)}</span>
                    <small>
                      {displayTime(series.updatedAt) && "更新于 " + displayTime(series.updatedAt)}
                    </small>
                  </div>
                  {draft&&sketchPage&&current.image&&<div className="sk-compare-controls">
                    <div className="sk-row">
                      <button className="outline-btn" aria-pressed={compare==="draft"} onClick={()=>setCompare(compare==="draft"?"off":"draft")}>对照分镜</button>
                      <button className="outline-btn" aria-pressed={compare==="source"} onClick={()=>setCompare(compare==="source"?"off":"source")}>实际参考图</button>
                      <Favorite draft={draft} product={series.product}/>
                    </div>
                    {comparing&&<><strong>{sketchPage.patternRole||sketchPage.purpose}</strong>
                      <p>{sketchPage.visual}</p><small>核对主体位置、商品状态、动作接触和文字留白</small></>}
                  </div>}
                  {current?.submissionError && (
                    <p className="action-error attention-message" role="status">第 {current.number} 页 · {current.submissionError}</p>
                  )}
                  {series.attention && (
                    <p className="action-error attention-message">待确认 · {series.attention}</p>
                  )}
                  {pages.length === 0 && <p className="muted">逐页计划准备好后会显示在这里。</p>}
                  {pages.map((p, i) => {
                    const editing = canReview && feedbackPage === p.number
                    const editId = `page-feedback-${p.number}`
                    return (
                      <div key={p.number} className={"page-row " + (i === active ? "active" : "")}>
                        <button type="button" className="page-select" aria-pressed={i === active}
                          onClick={() => selectPage(i)}>
                          <span className="page-thumb">
                            {p.image ? (
                              <img src={imageUrl(series, p, true)} alt="" loading="lazy" />
                            ) : (
                              <ImageOff size={16} />
                            )}
                          </span>
                          <span>
                            <strong>第 {p.number} 页</strong>
                            {p.feedback && !editing && <small className="page-feedback">{p.feedback}</small>}
                          </span>
                          <span className={"status-pill " +
                            (["blocked", "unconfirmed", "failed", "review", "rework", "compose"].includes(p.status) ? "attention" : "")}>
                            {pageLabel[p.status]}
                          </span>
                        </button>
                        {canReview && i === active && p.image && (
                          <button type="button" className="icon-btn page-edit" disabled={saving || !!planEdit}
                            ref={editing ? feedbackButton : undefined}
                            aria-label={`编辑第 ${p.number} 页修改意见`} title={`编辑第 ${p.number} 页修改意见`}
                            aria-expanded={editing} aria-controls={editing ? editId : undefined}
                            onClick={() => {
                              if (editing) return
                              setFeedbackPage(p.number)
                              setNote(p.feedback ?? "")
                              setMessage("")
                            }}>
                            <Pencil size={16} />
                          </button>
                        )}
                        {editing && (
                          <form id={editId} className="page-feedback-editor"
                            onSubmit={(event) => { event.preventDefault(); void confirm("revise") }}>
                            <label>
                              第 {p.number} 页修改意见
                              <textarea rows={2} maxLength={2000} value={note} disabled={saving}
                                onChange={(event) => setNote(event.target.value)} autoFocus />
                            </label>
                            {sketchPage&&<div className="sk-row">{["构图","商品","姿态","连续性","文案"].map(reason=>
                              <button key={reason} type="button" className="outline-btn" onClick={()=>setNote("【"+reason+"】"+note.replace(/^【[^】]+】/,"").slice(0,1980))}>{reason}</button>)}</div>}
                            <div className="review-buttons">
                              <button type="submit" className="outline-btn review-primary" disabled={saving || !note.trim()}>
                                {saving ? "正在保存…" : "保存意见"}
                              </button>
                              <button type="button" className="outline-btn" disabled={saving} onClick={() => {
                                setFeedbackPage(null)
                                setMessage("")
                                feedbackButton.current?.focus()
                              }}>取消</button>
                            </div>
                            {message && <p role="alert" className="page-feedback">{message}</p>}
                          </form>
                        )}
                      </div>
                    )
                  })}
                </>
              ) : planEdit ? (
                <form className="publication-editor" onSubmit={(event) => { event.preventDefault(); void savePlan() }}>
                  <label htmlFor="publication-edit">发布计划（Markdown）</label>
                  <textarea id="publication-edit" rows={12} value={planEdit.text} maxLength={100000} disabled={saving}
                    onChange={(event) => setPlanEdit({ ...planEdit, text: event.target.value })} autoFocus />
                  <div className="review-buttons">
                    <button type="submit" className="outline-btn review-primary" disabled={saving || !planEdit.text.trim()}>
                      {saving ? "正在保存…" : "保存发布计划"}
                    </button>
                    <button type="button" className="outline-btn" disabled={saving} onClick={() => {
                      setPlanEdit(null)
                      setMessage("")
                      setRetry((value) => value + 1)
                    }}>取消</button>
                  </div>
                </form>
              ) : !canOpenPlan ? (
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
                  <div className="publication-toolbar">
                    {planSaved && <span role="status" className="muted">已保存发布计划</span>}
                    {plan.editable && <button className="copy-btn" disabled={saving || feedbackPage !== null}
                      onClick={() => {
                        setPlanSaved(false)
                        setMessage("")
                        setPlanEdit({ text: plan.text, version: plan.version })
                      }}><Pencil size={14} />{plan.text ? "编辑发布计划" : "填写发布计划"}</button>}
                    {plan.text && <button className="copy-btn" onClick={copyPlan}>
                      {copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "已复制" : "复制全文"}
                    </button>}
                  </div>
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
                      {plan.text}
                    </Markdown>
                  </article>
                </>
              )}
            </div>
            {message && (!canReview || feedbackPage === null) && (
              <p role="alert" className="action-error">
                {message}
              </p>
            )}
            {canReview && (
              <div className="detail-foot review-actions">
                <div className="review-buttons">
                  <button type="button" className="outline-btn review-primary"
                    disabled={saving || !!planEdit || feedbackPage !== null || !series.canDeliver}
                    onClick={() => void confirm("deliver")}>确认交付</button>
                  <button type="button" className="outline-btn" disabled={saving || !!planEdit || feedbackPage !== null}
                    onClick={() => void confirm("discard")}>不采用这套</button>
                </div>
                {saving && !planEdit && feedbackPage === null && <small role="status">正在保存…</small>}
                {!saving && (planEdit ? <small>请先保存或取消发布计划修改。</small> :
                  !series.canDeliver && <small>{series.deliveryBlocker || "逐页质检、修改和发布计划就绪后可确认交付。"}</small>)}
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
