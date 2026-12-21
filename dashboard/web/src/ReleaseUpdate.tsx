import { X } from "lucide-react"
import { useRef, useState } from "react"
import useSWR from "swr"

type Release = { current: string; tag: string; notes: string[]; url: string }

async function checkRelease(url: string): Promise<Release | null> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) return null
  return (await response.json()).update
}

export function ReleaseUpdate() {
  const { data } = useSWR("/api/release-update", checkRelease, {
    refreshInterval: 6 * 3600_000,
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  })
  const dialog = useRef<HTMLDialogElement>(null)
  const prompt = useRef<HTMLTextAreaElement>(null)
  const [status, setStatus] = useState<"idle" | "copied" | "manual">("idle")
  if (!data) return null
  const { current, tag, notes, url } = data
  const instruction = `请帮我将当前灵途图文复刻从 ${current} 升级到官方正式版 ${tag}。
官方发布页：${url}

请先核对项目、安装方式和本地修改，备份后按官方发布说明升级。保留产品素材、交付内容、任务记录、发布排期、授权信息和个人配置。
如有正在执行的任务、本地修改冲突或数据丢失风险，请暂停并先询问我。

升级后请安装所需依赖，重新启动工作台，核对版本、产品库、任务中心和交付内容，告诉我升级结果。`

  async function copy() {
    try {
      await navigator.clipboard.writeText(instruction)
      setStatus("copied")
    } catch {
      prompt.current?.focus()
      prompt.current?.select()
      setStatus("manual")
    }
  }

  return (
    <>
      <button type="button" className="brand-badge" aria-haspopup="dialog" title={`发现新版本 ${tag}`}
        onClick={() => {
          setStatus("idle")
          dialog.current?.showModal()
          if (dialog.current) dialog.current.scrollTop = 0
          if (prompt.current) prompt.current.scrollTop = 0
        }}>
        发现新版本
      </button>
      <dialog className="detail-dialog release-dialog" ref={dialog} aria-labelledby="release-title">
        <div className="dialog-heading">
          <h2 id="release-title">发现新版本</h2>
          <button className="icon-btn close-btn" type="button" aria-label="关闭" onClick={() => dialog.current?.close()}>
            <X size={18} />
          </button>
        </div>
        <div className="release-content">
          <strong>灵途图文复刻　{current} → {tag}</strong>
          {notes.length > 0 && <section>
            <h3>本次更新</h3>
            <ul>{notes.map((note, i) => <li key={i}>{note}</li>)}</ul>
          </section>}
          <a href={url} target="_blank" rel="noreferrer">查看官方发布页 ↗</a>
          <label htmlFor="release-prompt">复制以下指令，粘贴到 Agent 对话框即可开始更新。</label>
          <textarea id="release-prompt" ref={prompt} readOnly value={instruction} rows={6} />
          <div role="status">
            {status === "manual" && "无法自动复制，请手动复制已选中的指令。"}
            {status === "copied" && "已复制，请粘贴到 Agent 对话框。"}
          </div>
          <button type="button" onClick={copy}>{status === "copied" ? "✓ 已复制" : "复制更新指令"}</button>
        </div>
      </dialog>
    </>
  )
}
