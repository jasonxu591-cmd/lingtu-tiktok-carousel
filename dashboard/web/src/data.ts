export type PageStatus = "planned" | "generating" | "compose" | "review" | "rework" | "passed" | "failed" | "delivered"
export type SeriesStatus = "planning" | "generating" | "compose" | "review" | "rework" | "delivered" | "trashed"
export type ProgressStage = "planning" | "generating" | "review" | "delivered"
export interface Page {
  number: number
  status: PageStatus
  image: boolean
  feedback?: string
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
  pages: Page[]
  attention?: string
  summary?: string
  draft?: { seriesId: string; theme: string; cover: string; pages: string[] }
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
export const seriesUrl = (id: string) => "/api/series/" + encodeURIComponent(id)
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
