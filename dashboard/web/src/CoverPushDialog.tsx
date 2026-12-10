import { useEffect, useId, useRef, useState } from "react"
import { CoverDetailDialog } from "./CoverDetailDialog"

const maxCovers = 24
const recommendationCode = /^[2-9A-HJ-NP-Z]{8}$/
const requestErrors = {
  verify: "暂时无法核对商家推荐码，请重试",
  reference: "参考图读取失败，请重试",
  send: "推送失败，请重试",
}
type SharedImage = { id: string; title: string }
export type CoverPushTarget = {
  token: string
  organizationName: string
  productName: string
  expiresAt: string | null
  used: boolean
  document: string
  images: SharedImage[]
}

async function post(path: keyof typeof requestErrors, body: object, signal?: AbortSignal) {
  const response = await fetch(`/api/cover-planning/push/${path}`, {
    method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new Error(typeof data?.detail === "string" ? data.detail : requestErrors[path])
  }
  return response
}

export function CoverPushDialog({ codes, target, onTarget, onClose, onSent }: {
  codes: string[]
  target: CoverPushTarget | null
  onTarget: (target: CoverPushTarget | null) => void
  onClose: () => void
  onSent: (count: number) => void
}) {
  const tokenInputId = useId()
  const tokenHelpId = `${tokenInputId}-help`
  const [token, setToken] = useState(target?.token ?? "")
  const [busy, setBusy] = useState<"verify" | "send" | null>(null)
  const [error, setError] = useState("")
  const [referenceError, setReferenceError] = useState("")
  const [preview, setPreview] = useState<{ url: string; image: SharedImage } | null>(null)
  const [previewing, setPreviewing] = useState<string | null>(null)
  const referenceRequest = useRef<AbortController | null>(null)

  useEffect(() => () => referenceRequest.current?.abort(), [])
  useEffect(() => {
    if (preview) return () => URL.revokeObjectURL(preview.url)
  }, [preview])

  async function verify() {
    const cleanToken = token.trim().toUpperCase()
    if (!recommendationCode.test(cleanToken)) {
      setError("请输入 8 位商家推荐码")
      return
    }
    setBusy("verify")
    setError("")
    try {
      const response = await post("verify", { token: cleanToken })
      onTarget({ ...await response.json(), token: cleanToken })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : requestErrors.verify)
    } finally {
      setBusy(null)
    }
  }

  async function send(destination: CoverPushTarget) {
    setBusy("send")
    setError("")
    try {
      const { token, organizationName, productName } = destination
      const response = await post("send", { token, organizationName, productName, codes })
      const { count } = await response.json()
      onTarget(null)
      onSent(count)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : requestErrors.send)
    } finally {
      setBusy(null)
    }
  }

  async function showReference(destination: CoverPushTarget, image: SharedImage) {
    referenceRequest.current?.abort()
    const controller = new AbortController()
    referenceRequest.current = controller
    setPreview(null)
    setPreviewing(image.id)
    setReferenceError("")
    try {
      const response = await post("reference", { token: destination.token, imageId: image.id }, controller.signal)
      const file = await response.blob()
      if (!controller.signal.aborted) setPreview({ url: URL.createObjectURL(file), image })
    } catch (cause) {
      if (!controller.signal.aborted) setReferenceError(cause instanceof Error ? cause.message : requestErrors.reference)
    } finally {
      if (!controller.signal.aborted) setPreviewing(null)
    }
  }

  function changeCode() {
    referenceRequest.current?.abort()
    setPreviewing(null)
    setPreview(null)
    setReferenceError("")
    setError("")
    onTarget(null)
  }

  const pushing = codes.length > 0
  const expired = target?.expiresAt && Date.parse(target.expiresAt) <= Date.now()
  return <CoverDetailDialog title={pushing ? "推送封面" : "读取商家产品"} closeLabel={pushing ? "关闭推送弹窗" : "关闭产品档案弹窗"}
    className="cover-planning-dialog" busy={busy !== null} onClose={onClose}>
    <form className="cover-planning-form" onSubmit={(event) => {
      event.preventDefault()
      if (busy || codes.length > maxCovers) return
      if (!target && token.trim()) void verify()
      else if (target && !expired && codes.length && codes.length <= maxCovers) void send(target)
    }}>
      {!target && <div className="cover-planning-push-field">
        <label htmlFor={tokenInputId}>商家推荐码</label>
        <input id={tokenInputId} aria-describedby={tokenHelpId} type="text" value={token} placeholder="粘贴商家推荐码" autoComplete="off"
          autoCapitalize="off" spellCheck={false} maxLength={50} required disabled={busy !== null}
          onChange={event => { setToken(event.target.value); setError("") }} />
        <p id={tokenHelpId} className="cover-planning-form-note">请商家在灵途创作的「工作区管理 → 推荐码管理」点击「生成推荐码」，选择对应产品档案后生成并复制。</p>
      </div>}
      {target && <div className="cover-planning-push-details">
        <dl>
          <dt>目标工作区</dt><dd>{target.organizationName}</dd>
          <dt>产品档案</dt><dd>{target.productName}</dd>
        </dl>
        {expired ? <p role="status">此码已过期，请向商家索取新码。</p>
          : target.used ? <p role="status">此码已用。可重试原来同一批封面。</p>
          : <>
            {target.document && <details open={!codes.length}>
              <summary>产品文档</summary>
              <textarea aria-label="产品文档" readOnly value={target.document} rows={7} />
              <a className="outline-btn" href={`data:text/markdown;charset=utf-8,${encodeURIComponent(target.document)}`}
                download="产品文档.md">下载文档</a>
            </details>}
            {target.images.length > 0 && <details open={!codes.length}>
              <summary>商品参考图（{target.images.length} 张）</summary>
              <div className="cover-planning-actions">
                {target.images.map((image, index) => <button type="button" key={image.id} className="outline-btn"
                  title={image.title} disabled={busy !== null || previewing === image.id}
                  onClick={() => void showReference(target, image)}>{previewing === image.id ? "读取中…" : `查看图 ${index + 1}`}</button>)}
              </div>
              {referenceError && <p role="alert" className="alert">{referenceError}</p>}
              {preview && <figure>
                <img src={preview.url} alt={preview.image.title} />
                <figcaption><a className="outline-btn" href={preview.url} download={preview.image.title || "商品参考图"}>下载参考图</a></figcaption>
              </figure>}
            </details>}
          </>}
      </div>}
      {codes.length > 0 && <p>{codes.length > maxCovers
        ? `已选 ${codes.length} 张，每批最多推送 ${maxCovers} 张。请减少选图数量。`
        : target ? `将 ${codes.length} 张封面推送到该商品的「推荐封面」。` : `已选 ${codes.length} 张封面`}</p>}
      {error && <p role="alert" className="alert">{error}</p>}
      <div className="cover-planning-actions cover-planning-dialog-actions">
        {!target && <button type="button" className="outline-btn" onClick={onClose} disabled={busy !== null}>取消</button>}
        {target && <button type="button" className="outline-btn" onClick={changeCode} disabled={busy !== null}>更换推荐码</button>}
        {!target
          ? <button type="submit" className="outline-btn cover-planning-enter"
            disabled={busy !== null || !token.trim() || codes.length > maxCovers}>
            {busy === "verify" ? "正在核对…" : pushing ? "核对推送目标" : "读取产品档案"}
          </button>
          : codes.length > 0
            ? <button type="submit" className="outline-btn cover-planning-enter" disabled={busy !== null || !!expired || codes.length > maxCovers}>
              {busy === "send" ? "正在推送…" : "确认推送"}
            </button>
            : <button type="button" className="outline-btn cover-planning-enter" onClick={onClose}>完成</button>}
      </div>
    </form>
  </CoverDetailDialog>
}
