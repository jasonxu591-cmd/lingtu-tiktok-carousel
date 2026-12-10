import { useState } from "react"
import useSWR from "swr"
import { Select } from "./Select"

const endpoint = "/api/image-model"

type ImageModelSettings = {
  model: string
  label: string
  options: { value: string; label: string }[]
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
  const unavailable = error || (data && data.options.length === 0)
  const selectedLabel = data?.label ?? (unavailable ? "读取失败" : "读取中")

  async function changeModel(model: string) {
    setSaving(true)
    try {
      await mutate(async () => {
        const response = await fetch(endpoint, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model }),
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
    <div className="header-model" title={unavailable ? "暂无可选模型，请检查 CLI 授权" : `生图模型 · ${selectedLabel}`}>
      <span className="header-model-label" aria-hidden="true">生图模型</span>
      <Select label={`生图模型，${selectedLabel}`} selectedLabel={saving ? "切换中…" : selectedLabel}
        value={data?.model ?? ""} options={data?.options ?? []} disabled={saving || Boolean(unavailable)}
        onChange={(model) => void changeModel(model)} />
    </div>
  )
}
