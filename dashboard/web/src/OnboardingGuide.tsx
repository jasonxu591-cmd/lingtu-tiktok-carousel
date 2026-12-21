import {
  ArrowRight,
  CheckCircle2,
  CircleHelp,
  Copy,
  Sparkles,
} from "lucide-react"
import useSWR from "swr"
import type { Board } from "./data"
import "./onboarding-guide.css"

export type GuideView =
  | "product-library"
  | "creation-center"
  | "cover-planning"
  | "remakes"
  | "progress"
  | "library"
  | "authorizations"
  | "auto-publishing"

interface CliStatusResponse {
  state?: string
}

interface ProductLibraryResponse {
  products?: { id: string }[]
}

interface CoverPlanningResponse {
  groups?: { id: string }[]
}

const ORGANIZE_PROMPT = "请帮我整理产品素材"

async function fetchJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return response.json()
}

export async function copyAgentPrompt(
  text: string,
  onNotify: (message: string, tone?: "success" | "warning") => void,
  label = "指令",
) {
  try {
    await navigator.clipboard.writeText(text)
    onNotify(`已复制${label}，粘贴到 Agent 对话即可执行`)
  } catch {
    onNotify(`复制失败，请手动输入：${text}`, "warning")
  }
}

interface OnboardingContentProps {
  board?: Board
  onNavigate: (view: GuideView) => void
  onNotify: (message: string, tone?: "success" | "warning") => void
}

function OnboardingSteps({
  board,
  onNavigate,
  onNotify,
}: OnboardingContentProps) {
  const { data: cliStatus } = useSWR<CliStatusResponse>("/api/cli-status", fetchJson, {
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  })
  const { data: productData } = useSWR<ProductLibraryResponse>("/api/product-library", fetchJson, {
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  })
  const { data: coverData } = useSWR<CoverPlanningResponse>("/api/cover-planning", fetchJson, {
    shouldRetryOnError: false,
    revalidateOnFocus: false,
  })

  const cliReady = cliStatus?.state === "signed_in"
  const productCount = productData?.products?.length ?? 0
  const hasProducts = productCount > 0
  const activeSeries = board?.series.filter((item) => item.status !== "trashed") ?? []
  const deliveredCount = activeSeries.filter((item) => item.status === "delivered").length
  const hasCoversOrTasks = (coverData?.groups?.length ?? 0) > 0 || activeSeries.length > 0
  const hasDelivered = deliveredCount > 0

  const steps = [
    {
      num: 1,
      title: "连接灵途 CLI",
      done: cliReady,
      statusText: cliReady ? "已连接" : "待授权",
      description: cliReady
        ? "CLI 授权正常，可以随时生成图文和发布。"
        : "首次使用需先安装并登录灵途 CLI，用于调用生图与自动发布能力。",
      actions: !cliReady ? (
        <button
          type="button"
          className="onboarding-primary-btn"
          onClick={() => {
            onNavigate("authorizations")
          }}
        >
          去授权
          <ArrowRight size={14} aria-hidden="true" />
        </button>
      ) : (
        <button
          type="button"
          className="outline-btn"
          onClick={() => {
            onNavigate("authorizations")
          }}
        >
          查看授权
        </button>
      ),
    },
    {
      num: 2,
      title: "准备第一个产品素材",
      done: hasProducts,
      statusText: hasProducts ? `已有 ${productCount} 个产品` : "下一步",
      description:
        "把商品图放进「产品素材/<产品名>/来源素材/」，复制下方指令发给 Agent。Agent 会看原图选图，再验收处理后的参考图，通过后自动入库。",
      actions: (
        <button
          type="button"
          className={!hasProducts && cliReady ? "onboarding-primary-btn" : "outline-btn"}
          onClick={() => void copyAgentPrompt(ORGANIZE_PROMPT, onNotify, "整理指令")}
        >
          <Copy size={14} aria-hidden="true" />
          复制整理指令
        </button>
      ),
    },
    {
      num: 3,
      title: "挑选封面或复刻爆款",
      done: hasCoversOrTasks,
      statusText: hasCoversOrTasks ? "已开始" : "待开始",
      description:
        "在创作中心选择「灵感创作」，新建一组，发给 Agent 生成 16 张候选图。勾选后复制策划指令，或在「爆款复刻」填链接、选产品和套数，复制复刻指令。",
      actions: (
        <button
          type="button"
          className={hasProducts && !hasCoversOrTasks ? "onboarding-primary-btn" : "outline-btn"}
          onClick={() => {
            onNavigate("creation-center")
          }}
        >
          去创作中心
          <ArrowRight size={14} aria-hidden="true" />
        </button>
      ),
    },
    {
      num: 4,
      title: "策划、生成并发布图文",
      done: hasDelivered,
      statusText: hasDelivered ? `已交付 ${deliveredCount} 套` : "待生成",
      description:
        "把指令粘贴给 Agent。在「任务中心」审核草案并复制生成指令。确认交付后可在「交付内容」导出或自动发布。",
      actions: (
        <button
          type="button"
          className="outline-btn"
          onClick={() => {
            onNavigate(hasDelivered ? "library" : "progress")
          }}
        >
          {hasDelivered ? "查看交付内容" : "查看任务中心"}
          <ArrowRight size={14} aria-hidden="true" />
        </button>
      ),
    },
  ]

  const completedCount = steps.filter((step) => step.done).length

  return (
    <div className="onboarding-card">
      <div className="onboarding-intro">
        <div>
          <h2>欢迎使用灵途图文工作台</h2>
          <p className="onboarding-subtitle">
            工作台负责<strong>选图、看进度和管理成品</strong>，点按钮复制指令后粘贴到{" "}
            <strong>Agent（Codex / WorkBuddy / Antigravity）</strong> 对话即可执行。
          </p>
        </div>
        <span className="onboarding-progress-badge" role="status">
          已完成 {completedCount} / {steps.length} 步
        </span>
      </div>

      <ol className="onboarding-steps">
        {steps.map((step) => {
          const isCurrent =
            !step.done && steps.slice(0, step.num - 1).every((previous) => previous.done)
          return (
            <li
              key={step.num}
              className="onboarding-step"
              data-done={step.done}
              data-current={isCurrent}
            >
              <div className="onboarding-step-marker" aria-hidden="true">
                {step.done ? <CheckCircle2 size={20} /> : <span>{step.num}</span>}
              </div>
              <div className="onboarding-step-main">
                <div className="onboarding-step-heading">
                  <h3>{step.title}</h3>
                  <span className="onboarding-step-status">{step.statusText}</span>
                </div>
                <p className="onboarding-step-desc">{step.description}</p>
                <div className="onboarding-step-actions">{step.actions}</div>
              </div>
            </li>
          )
        })}
      </ol>

      <div className="onboarding-shortcut">
        <div className="onboarding-shortcut-text">
          <Sparkles size={16} aria-hidden="true" />
          <span>
            <strong>已有 TikTok 爆款链接？</strong>
            选好产品和数量，直接从案例开始。
          </span>
        </div>
        <button className="outline-btn" onClick={() => onNavigate("remakes")}>去爆款复刻</button>
      </div>
    </div>
  )
}

export function OnboardingCard({
  board,
  onNavigate,
  onNotify,
}: OnboardingContentProps) {
  return (
    <section aria-label="新手上手指南">
      <OnboardingSteps
        board={board}
        onNavigate={onNavigate}
        onNotify={onNotify}
      />
    </section>
  )
}

export function GuideButton({ variant = "icon" }: { variant?: "icon" | "text" }) {
  return (
    <a
      className={variant === "icon" ? "guide-trigger" : "outline-btn"}
      href="https://link2.cn/t/image-remake-workflow"
      target="_blank"
      rel="noopener noreferrer"
      aria-label={variant === "icon" ? "上手指南（在新标签页打开）" : undefined}
      title="上手指南"
    >
      {variant === "icon" ? <CircleHelp size={17} aria-hidden="true" /> : "查看上手指南"}
    </a>
  )
}
