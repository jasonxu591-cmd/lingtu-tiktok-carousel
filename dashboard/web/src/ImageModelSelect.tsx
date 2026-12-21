import { CircleHelp } from "lucide-react"
import { useState } from "react"
import useSWR from "swr"
import { Select } from "./Select"

const endpoint = "/api/image-model"

type Spec = { model: string; quality?: string; priceTier?: string }
type ImageModelSettings = {
  current: Spec
  tier: string
  tiers: { value: string; label: string }[]
  options: { spec: Spec; credits?: string; billingMode?: "usage" | "fixed" | "unknown" }[] | null
}

const priceHint = "按 9:16、1K 展示。固定计费按所选规格逐张计费。按量计费的预估仅供参考，提示词长度、参考图和生成规格可能影响实际消耗，以结算为准。"

function billingLabel(mode?: string) {
  return mode === "fixed" ? "固定计费" : mode === "usage" ? "按量计费" : "参考价"
}

function unitPrice(credits?: string, mode?: string) {
  if (credits == null || !Number.isFinite(Number(credits)) || Number(credits) < 0) return "价格暂缺"
  return (mode === "fixed" ? "" : "预估 ") + credits + " 算力/张"
}

function specLabel(spec: Spec) {
  return [spec.model, spec.quality].filter(Boolean).join(" · ")
}

function specKey(spec: Spec) {
  return JSON.stringify([spec.model, spec.quality, spec.priceTier])
}

async function fetchSettings(url: string): Promise<ImageModelSettings> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error("无法读取生图模型设置")
  return response.json()
}

export function ImageModelSelect({ onError }: { onError: (message: string) => void }) {
  const { data, error, mutate } = useSWR(endpoint, fetchSettings, {
    focusThrottleInterval: 15000,
    refreshInterval: 30000,
  })
  const [saving, setSaving] = useState(false)
  const [group, setGroup] = useState<string | null>(null)
  const tiers = data?.tiers ?? []
  const active = tiers.find(item => item.label === group)?.value ?? data?.tier
  const pending = active && active !== data?.tier
  const preview = useSWR(pending ? `${endpoint}?priceTier=${active}` : null, fetchSettings)
  const catalog = pending ? preview.data : data
  const failed = (pending ? preview.error : error) || catalog?.options === null
  const options = failed ? [] : catalog?.options ?? []
  const current = data?.current
  const tier = tiers.find(item => item.value === current?.priceTier)?.label
  const selectedLabel = current ? specLabel(current) : error ? "读取失败" : "读取中"
  const compact = current?.model.replace(/^gemini-2\.5-flash-image-preview$/, "Gemini 2.5 Flash")
    .replace(/^gemini-nano-banana-/, "Nano Banana ").replace(/^gpt-image-/, "GPT ")
  const summary = [tier, compact ?? selectedLabel].filter(Boolean).join(" · ")

  const chosen = current && data?.options?.find(({spec}) => specKey(spec) === specKey(current))
  const help = chosen ? [specLabel(chosen.spec), billingLabel(chosen.billingMode), unitPrice(chosen.credits, chosen.billingMode)].join(" · ") + "。" + priceHint : priceHint

  async function changeModel(spec: Spec) {
    setSaving(true)
    try {
      await mutate(async () => {
        const response = await fetch(endpoint, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(spec),
        })
        const result = await response.json()
        if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "无法保存生图模型")
        return result
      }, { revalidate: false })
    } catch (error) {
      onError(error instanceof Error ? error.message : "无法保存生图模型，请重试")
      void mutate()
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="header-model">
      <Select label={`生图模型，当前为 ${summary}，${current?.quality ?? ""}`}
        title={failed ? "请检查 CLI 授权并确认已升级至 preview.59 或更高版本" : `${tier ?? "生图模型"} · ${selectedLabel}（9:16，1K）`}
        groups={tiers.map(item => item.label)} activeGroup={tiers.find(item => item.value === active)?.label}
        onGroupChange={setGroup}
        emptyLabel={failed ? "读取失败，请检查 CLI 版本和授权" : catalog ? "暂无 9:16、1K 规格" : "正在读取模型…"}
        groupLabel="生图档位" selectedLabel={saving ? "切换中…" : summary}
        value={current ? specKey(current) : ""} disabled={saving}
        options={options.map(({ spec, credits, billingMode }) => ({
          value: specKey(spec),
          label: specLabel(spec),
          detail: unitPrice(credits, billingMode),
          badge: billingLabel(billingMode),
          hint: priceHint,
        }))}
        onChange={(key) => {
          const option = options.find(({ spec }) => specKey(spec) === key)
          if (option) void changeModel(option.spec)
        }} />
      <button type="button" className="model-price-help" aria-label="生图计费说明" aria-describedby="model-price-tip">
        <CircleHelp size={15} />
      </button>
      <span role="tooltip" id="model-price-tip">{help}</span>
    </div>
  )
}
