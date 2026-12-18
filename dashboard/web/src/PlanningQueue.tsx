import { useState } from "react"
import { Check, ImageIcon, Square, Trash2, Workflow } from "lucide-react"
import { coverPreviewUrl, productName, progressLabel, type Series } from "./data"
import { QuickRemakePromptButton, type GuideView } from "./OnboardingGuide"
import "./planning-queue.css"

interface Props {
  series: Series[]
  stage: "pending" | "planning"
  initialBatchId?: string
  deleting: boolean
  hasAnyActive?: boolean
  hasFilters?: boolean
  onNavigate?: (view: GuideView) => void
  onNotify?: (message: string, tone?: "success" | "warning") => void
  onCopy: (items: Series[]) => void
  onRemove: (items: Series[]) => void
}

export function PlanningQueue({ series, stage, initialBatchId, deleting, hasAnyActive, hasFilters, onNavigate, onNotify, onCopy, onRemove }: Props) {
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set(
    initialBatchId ? series.filter((item) => item.batchId === initialBatchId).map((item) => item.id) : [],
  ))
  const selected = series.filter((item) => selectedIds.has(item.id))
  const forCopy = selected.filter((item) => item.batchId && item.planningInput)
  const allSelected = selected.length === series.length
  const status = progressLabel[stage]

  function toggle(id: string) {
    setSelectedIds((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  if (!series.length) {
    return (
      <div className="empty">
        <Workflow size={32} aria-hidden="true" />
        <h2>{hasAnyActive && hasFilters ? "暂无符合筛选条件的封面" : `暂无${status}的封面`}</h2>
        {!hasAnyActive && (
          <>
            <p className="empty-hint">
              先在「封面策划」生成并勾选喜欢的封面「加入待策划」，再回到这里复制策划指令交给 Agent；也可以直接用 TikTok 链接开始复刻。
            </p>
            <div className="empty-actions">
              {onNavigate && (
                <button type="button" className="onboarding-primary-btn" onClick={() => onNavigate("cover-planning")}>
                  去封面策划挑图
                </button>
              )}
              {onNotify && <QuickRemakePromptButton onNotify={onNotify} />}
            </div>
          </>
        )}
      </div>
    )
  }

  return (
    <section className="planning-queue" aria-label={`${status}封面`}>
      <div className="planning-queue-toolbar">
        <span role="status">已选 {selected.length} 套</span>
        <div className="planning-queue-actions">
          <button type="button" className="outline-btn" disabled={deleting}
            onClick={() => setSelectedIds(new Set(allSelected ? [] : series.map((item) => item.id)))}>
            {allSelected ? "取消全选" : "全选"}
          </button>
          <button type="button" className="outline-btn selection-trash" disabled={deleting || !selected.length}
            aria-haspopup="dialog" onClick={() => onRemove(selected)}>删除</button>
          <button type="button" className="outline-btn progress-primary" disabled={deleting || !forCopy.length}
            onClick={() => onCopy(forCopy)}>复制指令</button>
        </div>
      </div>
      <ul className="progress-list">
        {series.map((item) => {
          const reference = item.planningInput
          const checked = selectedIds.has(item.id)

          return (
            <li key={item.id} className="progress-card planning-queue-card" data-selected={checked}>
              <button type="button" className="progress-card-button" aria-pressed={checked}
                disabled={deleting} onClick={() => toggle(item.id)}>
                <span className="progress-thumb">
                  {reference ? <img loading="lazy" decoding="async"
                    src={coverPreviewUrl(reference.gridId, reference.cell, true)} alt="" />
                    : <ImageIcon size={20} aria-hidden="true" />}
                  <span className="planning-queue-check" aria-hidden="true">{checked ? <Check size={14} /> : <Square size={14} />}</span>
                </span>
                <span className="progress-card-info">
                  <strong>{item.name}</strong>
                  <span className="progress-card-meta">
                    <small>{productName(item.product)}</small>
                    <small>{status}</small>
                  </span>
                </span>
              </button>
              <button type="button" className="outline-btn progress-card-remove" disabled={deleting}
                aria-label={`删除「${item.name}」`} title="删除" aria-haspopup="dialog" onClick={() => onRemove([item])}>
                <Trash2 size={14} aria-hidden="true" />
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
