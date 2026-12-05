import { Terminal } from "lucide-react"
import useSWR from "swr"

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
  const { data, error, isValidating, mutate } = useSWR<Status>("/api/cli-status", fetchStatus, {
    focusThrottleInterval: 15000,
    shouldRetryOnError: false,
  })
  const state = error ? "unavailable" : data?.state
  const label = state ? labels[state] : "检测中"

  return (
    <button
      type="button"
      className="cli-status"
      data-state={state}
      title={`灵途 CLI · ${label} · 点击刷新`}
      aria-label={`灵途 CLI，${label}，刷新状态`}
      aria-busy={isValidating}
      onClick={() => { if (!isValidating) void mutate() }}
    >
      <Terminal size={14} aria-hidden="true" />
      <span>CLI</span>
      <span className="cli-status-details" aria-live="polite">
        <span className="cli-status-label">{label}</span>
      </span>
    </button>
  )
}
