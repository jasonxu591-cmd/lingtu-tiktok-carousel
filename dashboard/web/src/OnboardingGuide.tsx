import {
  ArrowRight,
  CheckCircle2,
  CircleHelp,
  Copy,
  Sparkles,
} from "lucide-react"
import useSWR from "swr"
import { CoverDetailDialog } from "./CoverDetailDialog"
import type { Board } from "./data"
import "./onboarding-guide.css"

export type GuideView =
  | "product-library"
  | "cover-planning"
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
const SHARE_CODE_PROMPT = "请把这个分享码对应的产品加到产品库：<粘贴商家分享码>"
const LINK_REMAKE_PROMPT = "请用这条 TikTok 图文做 3 套，商品素材在 产品素材/<产品名称>/：<粘贴 TikTok 链接>"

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

export function QuickRemakePromptButton({
  onNotify,
  label = "复制链接复刻话术",
}: {
  onNotify: (message: string, tone?: "success" | "warning") => void
  label?: string
}) {
  return (
    <button
      type="button"
      className="outline-btn"
      onClick={() => void copyAgentPrompt(LINK_REMAKE_PROMPT, onNotify, "复刻话术")}
    >
      <Copy size={14} aria-hidden="true" />
      {label}
    </button>
  )
}

interface OnboardingContentProps {
  board?: Board
  onNavigate: (view: GuideView) => void
  onNotify: (message: string, tone?: "success" | "warning") => void
  onClose?: () => void
  embedded?: boolean
}

function OnboardingSteps({
  board,
  onNavigate,
  onNotify,
  onClose,
  embedded = false,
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
            onClose?.()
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
            onClose?.()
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
        "把商品图放进本地「产品素材/<产品名>/来源素材/」后让 Agent 整理，或直接把商家分享码发给 Agent 导入。",
      actions: (
        <>
          <button
            type="button"
            className={!hasProducts && cliReady ? "onboarding-primary-btn" : "outline-btn"}
            onClick={() => void copyAgentPrompt(ORGANIZE_PROMPT, onNotify, "整理指令")}
          >
            <Copy size={14} aria-hidden="true" />
            复制整理指令
          </button>
          <button
            type="button"
            className="outline-btn"
            onClick={() => void copyAgentPrompt(SHARE_CODE_PROMPT, onNotify, "分享码导入指令")}
          >
            <Copy size={14} aria-hidden="true" />
            用分享码导入
          </button>
        </>
      ),
    },
    {
      num: 3,
      title: "生成并挑选候选封面",
      done: hasCoversOrTasks,
      statusText: hasCoversOrTasks ? "已开始" : "待开始",
      description:
        "在「封面策划」点「新建一组」复制任务给 Agent，一次出 16 张候选封面；勾选喜欢的封面「加入待策划」。",
      actions: (
        <button
          type="button"
          className={hasProducts && !hasCoversOrTasks ? "onboarding-primary-btn" : "outline-btn"}
          onClick={() => {
            onClose?.()
            onNavigate("cover-planning")
          }}
        >
          去封面策划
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
        "在「生成进度」复制策划/生成指令交给 Agent；验收完成后自动归档到「成品库」，支持导出或「自动发布」到 TikTok。",
      actions: (
        <button
          type="button"
          className="outline-btn"
          onClick={() => {
            onClose?.()
            onNavigate(hasDelivered ? "library" : "progress")
          }}
        >
          {hasDelivered ? "查看成品库" : "查看生成进度"}
          <ArrowRight size={14} aria-hidden="true" />
        </button>
      ),
    },
  ]

  const completedCount = steps.filter((step) => step.done).length

  return (
    <div className={embedded ? "onboarding-card" : "onboarding-dialog-body"}>
      <div className="onboarding-intro">
        <div>
          {embedded && <h2>欢迎使用灵途图文工作台</h2>}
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
            也可以直接把链接发给 Agent，跳过封面策划直接批量复刻，进度会自动同步到工作台。
          </span>
        </div>
        <QuickRemakePromptButton onNotify={onNotify} label="复制复刻话术" />
      </div>
    </div>
  )
}

export function OnboardingCard({
  board,
  onNavigate,
  onNotify,
}: Omit<OnboardingContentProps, "onClose" | "embedded">) {
  return (
    <section aria-label="新手上手指南">
      <OnboardingSteps
        board={board}
        onNavigate={onNavigate}
        onNotify={onNotify}
        embedded
      />
    </section>
  )
}

export function OnboardingDialog({
  board,
  onNavigate,
  onNotify,
  onClose,
}: Omit<OnboardingContentProps, "embedded">) {
  return (
    <CoverDetailDialog
      title="快速上手指南"
      subtitle="4 步跑通第一套 TikTok 图文"
      closeLabel="关闭快速上手指南"
      className="onboarding-dialog"
      onClose={onClose!}
    >
      <OnboardingSteps
        board={board}
        onNavigate={onNavigate}
        onNotify={onNotify}
        onClose={onClose}
      />
    </CoverDetailDialog>
  )
}

export function GuideButton({ onOpen }: { onOpen: () => void }) {
  return (
    <button
      type="button"
      className="guide-trigger"
      aria-haspopup="dialog"
      aria-label="上手指南"
      title="上手指南"
      onClick={onOpen}
    >
      <CircleHelp size={17} aria-hidden="true" />
    </button>
  )
}
