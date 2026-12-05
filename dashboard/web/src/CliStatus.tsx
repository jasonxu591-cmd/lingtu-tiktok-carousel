import { Terminal, X } from "lucide-react"
import { useRef, useState } from "react"
import useSWR from "swr"

const installCommand = "python3 .agents/skills/lingtu-content-inspiration/scripts/setup_cli.py --ensure --capability inspiration --require-command auth status"

const labels = {
  missing: "未安装",
  upgrade_required: "需升级",
  unavailable: "无法检测",
  signed_out: "未登录",
  unverified: "授权待验证",
  signed_in: "已连接",
}

type Status = {
  state: keyof typeof labels
}

async function fetchStatus(url: string): Promise<Status> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error("无法读取灵途 CLI 状态")
  return response.json()
}

export function CliStatus() {
  const guide = useRef<HTMLDialogElement>(null)
  const [copyFeedback, setCopyFeedback] = useState("")
  const { data, error, isValidating, mutate } = useSWR<Status>("/api/cli-status", fetchStatus, {
    focusThrottleInterval: 15000,
    shouldRetryOnError: false,
  })
  const state = error ? "unavailable" : data?.state
  const needsSetup = state === "missing" || state === "upgrade_required"
  const label = state ? labels[state] : "检测中"
  const action = needsSetup ? "查看安装指引" : "刷新状态"

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(installCommand)
      setCopyFeedback("已复制")
    } catch {
      setCopyFeedback("请选中命令后手动复制")
    }
  }

  return (
    <>
      <button
        type="button"
        className="cli-status"
        data-state={state}
        title={`灵途 CLI · ${label} · ${action}`}
        aria-label={`灵途 CLI，${label}，${action}`}
        aria-busy={isValidating}
        aria-haspopup={needsSetup ? "dialog" : undefined}
        onClick={() => {
          if (needsSetup) {
            setCopyFeedback("")
            guide.current?.showModal()
          } else if (!isValidating) {
            void mutate()
          }
        }}
      >
        <Terminal size={14} aria-hidden="true" />
        <span>CLI</span>
        <span className="cli-status-details" aria-live="polite">
          <span className="cli-status-label">{label}</span>
          {needsSetup && <span className="cli-status-guide-link">安装指引</span>}

        </span>
      </button>
      <dialog ref={guide} className="detail-dialog cli-guide" aria-labelledby="cli-guide-title">
        <div className="dialog-heading">
          <h2 id="cli-guide-title">安装或升级灵途 CLI</h2>
          <button type="button" className="icon-btn close-btn" aria-label="关闭安装指引" onClick={() => guide.current?.close()}>
            <X size={18} aria-hidden="true" />
          </button>
        </div>
        <ol className="cli-guide-steps">
          <li>
            <p>在终端进入项目根目录。准备好 Python 3.9+ 和 OpenSSL 3+ 后，运行下面的命令。</p>
            <pre><code>{installCommand}</code></pre>
            <button type="button" className="outline-btn" onClick={copyCommand}>复制命令</button>
            <span role="status">{copyFeedback}</span>
          </li>
          <li>安装成功后，使用输出中 <code>cli</code> 字段的路径运行 <code>"&lt;CLI 路径&gt;" login --system create</code>，按网页提示完成灵途创作授权。</li>
        </ol>
        <div className="cli-guide-footer">
          <button type="button" className="outline-btn" onClick={() => {
            guide.current?.close()
            void mutate()
          }}>重新检测</button>
        </div>
      </dialog>
    </>
  )
}
