export type PageStatus = "blocked" | "waiting" | "rate_limited" | "unconfirmed" | "planned" | "generating" | "compose" | "review" | "rework" | "passed" | "failed" | "delivered"
export type SeriesStatus = "planning" | "generating" | "compose" | "review" | "rework" | "delivered" | "trashed"
export type ProgressStage = "pending" | "planning" | "planned" | "generating" | "review" | "delivered"
export interface Page {
  number: number
  status: PageStatus
  submissionError?: string
  image: boolean
  imageModel?: string
  imageEdited?: boolean
  feedback?: string
}
export type DraftPage = string | { purpose: string; visual: string; copy: string; references: string; patternRole?: string }
export interface PlanningDraft {
  theme: string
  cover: string
  pages: DraftPage[]
  pattern?: { id: string; name: string; type: string; reason: string; sequence: string[] }
}

export interface Series {
  id: string
  batchId: string | null
  product: string
  name: string
  date: string
  status: SeriesStatus
  stage?: ProgressStage | "trashed"
  canDeliver?: boolean
  deliveryBlocker?: string
  reviewToken?: string
  updatedAt: string
  archivedAt?: string
  pages: Page[]
  attention?: string
  summary?: string
  label?: string
  draft?: PlanningDraft & { seriesId: string }
  draftVersion?: string
  planningInput?: { started?: boolean; seriesId: string; gridId: string; cell: number; idea: string; reference: string; caption?: string }
  publication: boolean
  folder: boolean
  trashable: boolean
  progressHidden?: boolean
}
export interface Batch {
  id: string
  product: string
  source: string
  target: number
  createdAt?: string
  updatedAt: string
  seriesIds: string[]
}
export interface Board {
  products: string[]
  batches: Batch[]
  series: Series[]
  syncedAt: string
}
export const pageLabel: Record<PageStatus, string> = {
  blocked: "提交失败",
  waiting: "等待提交",
  rate_limited: "限流暂停",
  unconfirmed: "提交待确认",
  planned: "待生成",
  generating: "生成中",
  compose: "待叠字",
  review: "待验收",
  rework: "返工中",
  passed: "已验收",
  failed: "生成失败",
  delivered: "已交付",
}
export const seriesLabel: Record<SeriesStatus, string> = {
  planning: "策划中",
  generating: "生成中",
  compose: "待叠字",
  review: "待验收",
  rework: "返工中",
  delivered: "已交付",
  trashed: "已移到废纸篓",
}

export const progressLabel: Record<ProgressStage, string> = {
  pending: "待策划",
  planned: "待生成",
  planning: "策划中",
  generating: "生成中",
  review: "待确认",
  delivered: "已交付",
}

export function progressStage(series: Series): ProgressStage {
  if (series.stage && series.stage !== "trashed") return series.stage
  if (series.status === "planning" || series.status === "delivered") return series.status
  return series.pages.length && series.pages.every((page) => page.image) ? "review" : "generating"
}
export function seriesProgressLabel(series: Series) {
  const stage = progressStage(series)
  if (stage === "generating" && !series.pages.some(page => page.status === "generating")) {
    for (const status of ["blocked", "unconfirmed", "rate_limited", "waiting"] as const) {
      if (series.pages.some(page => page.status === status)) return pageLabel[status]
    }
  }
  return progressLabel[stage]
}
export const seriesUrl = (id: string) => "/api/series/" + encodeURIComponent(id)
export const coverGridUrl = (id: string) => "/api/cover-planning/" + encodeURIComponent(id)
export const coverCellUrl = (id: string, cell: number, thumbnail = false) =>
  coverGridUrl(id) + "/cells/" + cell + (thumbnail ? "?thumb=1" : "")
export const coverPreviewUrl = (id: string, cell: number, thumbnail = false) =>
  coverCellUrl(id, cell, thumbnail) + (thumbnail ? "&" : "?") + "preview=1"
export const imageUrl = (series: Series, page: Page, thumbnail = false) =>
  seriesUrl(series.id) +
  "/pages/" +
  page.number +
  "/image?" +
  new URLSearchParams({ ...(thumbnail ? { thumb: "1" } : {}), v: series.updatedAt }).toString()

export const productName = (name: string) => name.replace(/^\d{4}[-_ ]+/, "") || name
export function displayTime(value?: string, includeDate = false) {
  if (!value) return ""
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? ""
    : new Intl.DateTimeFormat("zh-CN", {
        ...(includeDate ? ({ year: "numeric", month: "2-digit", day: "2-digit" } as const) : {}),
        timeZone: "Asia/Shanghai",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(date)
}
