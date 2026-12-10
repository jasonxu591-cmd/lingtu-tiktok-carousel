import { Terminal } from "lucide-react"
import useSWR, { mutate } from "swr"

const endpoint = "/api/cli-status"

export function refreshCliStatus() {
  void mutate(endpoint)
}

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
  nickname?: string
  workspace?: string
  accountId?: string
}

async function fetchStatus(url: string): Promise<Status> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error("无法读取灵途 CLI 状态")
  return response.json()
}

export function CliStatus({ active, onOpen }: { active: boolean; onOpen: () => void }) {
  const { data, error } = useSWR<Status>(endpoint, fetchStatus, {
    focusThrottleInterval: 15000,
    shouldRetryOnError: false,
  })
  const state = error ? "unavailable" : data?.state
  const signedIn = state === "signed_in"
  const nickname = signedIn ? data?.nickname : ""
  const workspace = signedIn ? data?.workspace : ""
  const account = signedIn && data?.accountId ? `账号 ${data.accountId}` : ""
  const label = nickname || workspace || account || (state ? labels[state] : "检测中")
  const description = signedIn
    ? [labels.signed_in, nickname, workspace && `工作区 ${workspace}`, account].filter(Boolean).join("，")
    : label
  return (
    <button
      type="button"
      className="cli-status"
      data-state={state}
      aria-current={active ? "page" : undefined}
      aria-label={`授权信息，灵途 CLI，${description}`}
      title={`授权信息 · ${description}`}
      onClick={onOpen}
    >
      <Terminal size={14} aria-hidden="true" />
      <span>CLI</span>
      <span className="cli-status-details" aria-live="polite">
        <span className="cli-status-label">{label}</span>
        {nickname && workspace && (
          <>
            <span aria-hidden="true">·</span>
            <span className="cli-status-workspace">{workspace}</span>
          </>
        )}
      </span>
    </button>
  )
}
