import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import useSWR from "swr"
import {
  ArrowUpToLine,
  CircleAlert,
  CircleCheck,
  LoaderCircle,
} from "lucide-react"
import { AutoPublishing } from "./AutoPublishing"
import { AutoPublishSubmit } from "./AutoPublishSubmit"
import { CliAuthorizations } from "./CliAuthorizations"
import { CliStatus, refreshCliStatus } from "./CliStatus"
import { CoverPlanning } from "./CoverPlanning"
import { ImageModelSelect } from "./ImageModelSelect"
import { Library } from "./Library"
import { GuideButton, OnboardingDialog, type GuideView } from "./OnboardingGuide"
import { ProductLibrary } from "./ProductLibrary"
import { Progress } from "./Progress"
import { SeriesDialog } from "./SeriesDialog"
import { type Board } from "./data"

type View =
  | "library"
  | "progress"
  | "cover-planning"
  | "product-library"
  | "authorizations"
  | "auto-publishing"
  | "auto-publish-submit"

const defaultView: View = "product-library"

function locationView(): View | null {
  const hash = window.location.hash.slice(1)
  return hash === "library" || hash === "progress" ||
    hash === "cover-planning" || hash === "product-library" || hash === "authorizations" ||
    hash === "auto-publishing" || hash === "auto-publish-submit"
    ? hash : null
}

async function fetchBoard(url: string): Promise<Board> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error(`看板读取失败（${response.status}）`)
  return response.json()
}

export function App() {
  const { data: board, error: syncError, mutate } = useSWR<Board, Error>(
    "/api/board",
    fetchBoard,
    {
      refreshInterval: 3000,
      errorRetryInterval: 3000,
      focusThrottleInterval: 0,
      dedupingInterval: 0,
    }
  )
  const [activeView, setView] = useState<View>(() => locationView() ?? defaultView)
  const [publishSelection, setPublishSelection] = useState<string[]>([])
  const [autoPublishingTab, setAutoPublishingTab] = useState<"accounts" | "records">("accounts")
  const [product, setProduct] = useState("")
  const [selected, setSelected] = useState<string | null>(null)
  const [showBackToTop, setShowBackToTop] = useState(false)
  const [guideOpen, setGuideOpen] = useState(false)
  const [notification, setNotification] = useState<{ id: number; message: string; tone: "success" | "warning" } | null>(null)

  const headerRef = useRef<HTMLElement>(null)

  useLayoutEffect(() => {
    const header = headerRef.current
    const workbench = header?.parentElement
    if (!header || !workbench) return

    const update = () => workbench.style.setProperty("--site-header-height", `${header.getBoundingClientRect().height}px`)
    update()
    const observer = new ResizeObserver(update)
    observer.observe(header, { box: "border-box" })
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    const change = () => {
      const next = locationView() ?? defaultView
      setView(next)
      setSelected(null)
    }
    window.addEventListener("hashchange", change)
    return () => window.removeEventListener("hashchange", change)
  }, [])

  useEffect(() => {
    if (!notification) return
    const timeout = window.setTimeout(() => setNotification(null), 4000)
    return () => window.clearTimeout(timeout)
  }, [notification])

  const series = useMemo(() => board?.series.filter((item) => item.status !== "trashed") ?? [], [board])
  const delivered = useMemo(() => series.filter((item) => item.status === "delivered"), [series])
  const progress = useMemo(() => series.filter((item) => !item.progressHidden), [series])
  const activeCount = series.length - delivered.length
  useEffect(() => {
    const threshold = activeView === "progress" || activeView === "library" ? 120 : 320
    const update = () => setShowBackToTop(window.scrollY >= threshold)
    update()
    window.addEventListener("scroll", update, { passive: true })
    return () => window.removeEventListener("scroll", update)
  }, [activeView])

  const selectedSeries = series.find((item) => selected === item.id)
  const selectedSource = selectedSeries && (
    board?.batches.find((batch) => batch.id === selectedSeries.batchId)?.source ||
    board?.batches.find((batch) => batch.seriesIds.includes(selectedSeries.id))?.source
  )
  const coverPlanning = activeView === "cover-planning"
  const productLibrary = activeView === "product-library"
  const library = activeView === "library"
  const authorizations = activeView === "authorizations"
  const autoPublishing = activeView === "auto-publishing"
  const autoPublishSubmit = activeView === "auto-publish-submit"
  const refresh = () => { void mutate() }
  function notify(message: string, tone: "success" | "warning" = "success") {
    setNotification((previous) => ({ id: (previous?.id ?? 0) + 1, message, tone }))
  }
  function go(next: View, filter?: string) {
    setView(next)
    setSelected(null)
    if (filter !== undefined) setProduct(filter)
    if (locationView() !== next) {
      window.location.hash = next
      window.scrollTo(0, 0)
    }
  }
  async function savePlanningBatch(next: Board, count: number) {
    await mutate(next, { revalidate: false })
    notify(count ? `已将 ${count} 张封面加入待策划` : "所选封面已登记")
  }
  const brand = (
    <>
      <img src="/painter.png" alt="" width="42" height="42" />
      <span className="brand-name">灵途图文工作台</span>
    </>
  )

  return (
    <div className="workbench min-h-svh">
      <header className="site-header" ref={headerRef}>
        <div className="header-inner">
          <button
            type="button"
            className="brand"
            aria-label="灵途图文工作台，返回产品库"
            onClick={() => go("product-library")}
          >
            {brand}
          </button>
          <nav className="main-nav" aria-label="工作台导航">
            <button
              className="nav-item"
              aria-current={productLibrary ? "page" : undefined}
              onClick={() => go("product-library")}
            >
              产品库
            </button>
            <button
              className="nav-item"
              aria-current={coverPlanning ? "page" : undefined}
              onClick={() => go("cover-planning")}
            >
              封面策划
            </button>
            <button
              className="nav-item"
              aria-current={activeView === "progress" ? "page" : undefined}
              onClick={() => go("progress")}
            >
              生成进度
              {activeCount > 0 && <span className="nav-count">{activeCount}</span>}
            </button>
            <button
              className="nav-item"
              aria-current={library ? "page" : undefined}
              onClick={() => go("library", "")}
            >
              成品库
            </button>
            <button
              className="nav-item"
              aria-current={autoPublishing || autoPublishSubmit ? "page" : undefined}
              onClick={() => {
                setAutoPublishingTab("accounts")
                go("auto-publishing")
              }}
            >
              自动发布
            </button>
          </nav>
          <div className="header-actions">
            {(library || activeView === "progress") && syncError && (
              <div className="sync" role="status" title="同步中断">
                <span className="signal offline" />
                <span className="sync-label">同步中断</span>
              </div>
            )}
            <ImageModelSelect onError={(message) => notify(message, "warning")} />
            <CliStatus active={authorizations} onOpen={() => go("authorizations")} />
            <GuideButton onOpen={() => setGuideOpen(true)} />
          </div>
        </div>
      </header>
      <main aria-label={
        authorizations ? "授权信息"
          : autoPublishing || autoPublishSubmit ? "自动发布"
          : coverPlanning ? "封面策划"
          : productLibrary ? "产品库"
          : undefined
      }>
        {authorizations ? (
          <CliAuthorizations onRefresh={refreshCliStatus} />
        ) : autoPublishing ? (
          <AutoPublishing
            initialTab={autoPublishingTab}
            onOpenAuthorizations={() => go("authorizations")}
            onOpenLibrary={() => go("library", "")}
            onNotify={notify}
          />
        ) : autoPublishSubmit ? (
          <AutoPublishSubmit
            seriesIds={publishSelection}
            onBack={() => go("library")}
            onOpenSettings={() => {
              setAutoPublishingTab("accounts")
              go("auto-publishing")
            }}
            onOpenRecords={() => {
              setAutoPublishingTab("records")
              go("auto-publishing")
            }}
            onSubmitted={() => setPublishSelection([])}
          />
        ) : coverPlanning ? (
          <CoverPlanning board={board} onSuccess={notify} onEnter={savePlanningBatch}
            onNavigate={(view: GuideView) => go(view)} />
        ) : productLibrary ? (
          <ProductLibrary board={board} onNotify={notify} onNavigate={(view: GuideView) => go(view)} />
        ) : (
          <div className="main-inner">
            {syncError && (
              <div className="alert flex items-center gap-2" role="alert">
                <CircleAlert size={18} />
                <span>
                  {board
                    ? "同步暂时中断，当前显示上次读取的数据。"
                    : "无法读取本地看板，请确认本地服务正在运行。"}
                </span>
                <button onClick={refresh}>重试</button>
              </div>
            )}
            {!board && !syncError && (
              <div className="empty">
                <LoaderCircle className="animate-spin" size={28} />
                <p>正在读取图文记录</p>
              </div>
            )}
            {board &&
              (library ? (
                <Library
                  series={delivered}
                  products={board.products}
                  product={product}
                  onProduct={setProduct}
                  onSelect={setSelected}
                  onPublish={(ids) => {
                    setPublishSelection(ids)
                    go("auto-publish-submit")
                  }}
                  onNotify={notify}
                  onNavigate={(view: GuideView) => go(view)}
                  onBoardChange={(next) => { void mutate(next, { revalidate: false }) }}
                />
              ) : (
                <Progress series={progress} onSelect={setSelected} onSuccess={notify}
                  onNavigate={(view: GuideView) => go(view)}
                  onOpenGuide={() => setGuideOpen(true)}
                  onBoardChange={(next) => { void mutate(next, { revalidate: false }) }} />
              ))}
          </div>
        )}
      </main>
      <div className="workbench-notification" role="status">
        {notification && (
          <p className={`workbench-toast ${notification.tone}`} key={notification.id}>
            {notification.tone === "warning"
              ? <CircleAlert size={18} aria-hidden="true" />
              : <CircleCheck size={18} aria-hidden="true" />}
            {notification.message}
          </p>
        )}
      </div>
      {showBackToTop && (
        <button
          type="button"
          className="back-to-top"
          aria-label="返回顶部"
          title="返回顶部"
          onClick={() => window.scrollTo({
            top: 0,
            behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
          })}
        >
          <ArrowUpToLine size={19} aria-hidden="true" />
        </button>
      )}
      {selectedSeries && (
        <SeriesDialog key={selectedSeries.id} series={selectedSeries} source={selectedSource}
          onClose={() => setSelected(null)} onBoardChange={(next) => { void mutate(next, { revalidate: false }) }} />
      )}
      {guideOpen && (
        <OnboardingDialog
          board={board}
          onNavigate={(view) => go(view)}
          onNotify={notify}
          onClose={() => setGuideOpen(false)}
        />
      )}
    </div>
  )
}
