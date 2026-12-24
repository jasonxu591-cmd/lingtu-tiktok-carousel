import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import type { Hall } from "./CreatorHall"
import { ProductModel } from "./ProductModel"
import { Images, ArrowUpRight, Camera, Check, ChevronLeft, ChevronRight, CircleAlert, Copy, FileText, ImageOff, LoaderCircle, Search, Trash2, X } from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import useSWR from "swr"
import { ManualCopyDialog } from "./AgentTask"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { OnboardingCard, type GuideView } from "./OnboardingGuide"
import { Select } from "./Select"
import type { Board } from "./data"
import "./product-library.css"

type ProductType = "physical" | "digital"

interface BrandProfile {
  display_name_en: string
  display_name_zh: string
  website: string
  category: string
  brand_colors: string[]
}

interface Material {
  id: string
  title: string
  color: string
  view: string
  mode: string
  render_policy?: string
  feature?: string
  platform?: string
  asset_kind?: string
  note: string
  features: string[]
  limitations: string[]
  uses: string[]
  dimensions: [number, number] | null
  available: boolean
  sha256: string
  sources: { index: number; name: string; format: string }[]
}

interface Product {
  id: string
  product_type?: ProductType
  brand_profile?: BrandProfile | null
  assets: Material[]
  pending: { title: string; detail: string }[]
  confirmed: { title: string; detail: string }[]
  description: string
  reshoot: string
  issue?: string
}

const TYPE_FILTER_STORAGE_KEY = "lingtu.productLibrary.typeFilter"
const SELECTED_PRODUCT_STORAGE_KEY = "lingtu.productLibrary.selectedId"

function normalizedProductType(product: Product): ProductType {
  return product.product_type === "digital" ? "digital" : "physical"
}

const linkedModel = new URLSearchParams(window.location.search).get("productModel")
function readStoredTypeFilter(): ProductType {
  if (linkedModel) return "physical"
  try {
    const saved = window.sessionStorage.getItem(TYPE_FILTER_STORAGE_KEY)
    if (saved === "physical" || saved === "digital") return saved
  } catch {
    // Ignore storage access errors in restricted environments.
  }
  return "physical"
}

function readStoredProductId(): string {
  if (linkedModel) return linkedModel
  try {
    return window.sessionStorage.getItem(SELECTED_PRODUCT_STORAGE_KEY) ?? ""
  } catch {
    return ""
  }
}

function renderPolicyLabel(policy?: string) {
  if (policy === "composite_only") return "原图合成 · 禁重绘"
  if (policy === "ai_reference") return "AI 生图参考"
  if (policy === "fact_only") return "仅事实核对"
  return ""
}

/** 哈希串或原始文件名不适合作为卡片标题，界面上兜底为「未命名素材」。 */
function materialTitle(title: string) {
  const raw = title.trim()
  if (!raw || /^[0-9a-f]{12,}/i.test(raw) || /\.(jpe?g|png|webp|heic|gif)$/i.test(raw)) return "未命名素材"
  return raw
}

async function fetchProducts(url: string): Promise<{ products: Product[] }> {
  const response = await fetch(url, { cache: "no-store" })
  if (!response.ok) throw new Error("产品库读取失败")
  return response.json()
}

function imageUrl(product: string, asset: string, options: { thumb?: boolean; source?: number } = {}) {
  const params = new URLSearchParams({ product, asset })
  if (options.thumb) params.set("thumb", "true")
  if (options.source !== undefined) params.set("source", String(options.source))
  return "/api/product-library/image?" + params
}

function coverAsset(product: Product): Material | undefined {
  return product.assets.find((item) => item.available)
}

export function ProductLibrary({ board, onNotify, onNavigate, onOpenTask, initialProduct }: {
  board?: Board
  onNotify: (message: string, tone?: "success" | "warning") => void
  onNavigate: (view: GuideView) => void
  onOpenTask: (product: string) => void
  initialProduct?: string
}) {
  const { data, error, mutate } = useSWR<{ products: Product[] }>(
    "/api/product-library", fetchProducts
  )
  const [typeFilter, setTypeFilter] = useState<ProductType>(readStoredTypeFilter)
  const [searchQuery, setSearchQuery] = useState("")
  const [selectedId, setSelectedId] = useState(() => initialProduct || readStoredProductId())
  const products = data?.products ?? []

  const { data: hall, error: hallError } = useSWR<Hall>(
    products.length ? "/api/creator-hall?page=1" : null,
    async (url: string) => {
      const response = await fetch(url, { cache: "no-store" })
      if (!response.ok) throw new Error()
      return response.json()
    }, { shouldRetryOnError: false },
  )
  const linkedProducts = new Set(!hallError && hall?.state === "enabled"
    ? hall.tasks.filter(task => task.localExists).map(task => task.product) : [])

  const opened = useRef<string | undefined>(undefined)
  useLayoutEffect(() => {
    if (!initialProduct || opened.current === initialProduct || !data) return
    const matched = data.products.find(product => product.id === initialProduct)
    if (!matched) return
    opened.current = initialProduct
    setSelectedId(initialProduct)
    setSearchQuery("")
    updateTypeFilter(normalizedProductType(matched))
    try {
      window.sessionStorage.setItem(SELECTED_PRODUCT_STORAGE_KEY, initialProduct)
    } catch {
      // Ignore storage write errors.
    }
  }, [initialProduct, data])

  const physicalCount = useMemo(
    () => products.filter((product) => normalizedProductType(product) === "physical").length,
    [products],
  )
  const digitalCount = products.length - physicalCount
  const showTypeFilter = physicalCount > 0 && digitalCount > 0
  const effectiveType: ProductType = showTypeFilter
    ? typeFilter
    : digitalCount > 0 ? "digital" : "physical"

  const visibleProducts = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return products.filter((product) => {
      if (normalizedProductType(product) !== effectiveType) return false
      if (!query) return true
      const brandName = product.brand_profile?.display_name_zh ?? ""
      const brandEn = product.brand_profile?.display_name_en ?? ""
      return (
        product.id.toLowerCase().includes(query)
        || brandName.toLowerCase().includes(query)
        || brandEn.toLowerCase().includes(query)
      )
    })
  }, [products, effectiveType, searchQuery])

  const activeProduct = useMemo(
    () => visibleProducts.find((product) => product.id === selectedId) ?? visibleProducts[0] ?? null,
    [visibleProducts, selectedId],
  )

  const activeButton = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => {
    if (initialProduct && activeProduct?.id === initialProduct) {
      activeButton.current?.scrollIntoView({ block: "nearest" })
    }
  }, [initialProduct, activeProduct?.id])

  function selectProduct(id: string) {
    setSelectedId(id)
    try {
      window.sessionStorage.setItem(SELECTED_PRODUCT_STORAGE_KEY, id)
    } catch {
      // Ignore storage write errors.
    }
    if (window.scrollY > 120) {
      window.scrollTo({ top: 0, behavior: "instant" })
    }
  }

  function updateTypeFilter(next: ProductType) {
    setTypeFilter(next)
    try {
      window.sessionStorage.setItem(TYPE_FILTER_STORAGE_KEY, next)
    } catch {
      // Ignore storage write errors.
    }
  }

  async function sendToTrash(productId: string, asset: Material) {
    const response = await fetch("/api/product-library/trash", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ product: productId, asset: asset.id, sha256: asset.sha256 }),
    })
    if (!response.ok) {
      const problem = await response.json().catch(() => null)
      throw new Error(typeof problem?.detail === "string" ? problem.detail : "图片暂时无法移到废纸篓")
    }
    await mutate((current) => current && {
      products: current.products.map((product) => product.id === productId
        ? { ...product, assets: product.assets.filter((item) => item.id !== asset.id) }
        : product),
    })
    onNotify(`已将 ${asset.id} ${asset.title} 移到废纸篓`)
  }

  const filterOptions: { value: ProductType; label: string; count: number }[] = [
    { value: "physical", label: "实体", count: physicalCount },
    { value: "digital", label: "虚拟", count: digitalCount },
  ]

  const mobileSelectOptions = visibleProducts.map((product) => ({
    value: product.id,
    label: `${product.id} · ${product.assets.length} 张素材${linkedProducts.has(product.id) ? " · 广场已接单" : ""}`,
  }))

  return (
    <div className="main-inner product-library">
      {error && <div className="alert" role="alert">产品库暂时无法读取，请刷新页面重试。</div>}
      {!data && !error && <div className="empty"><LoaderCircle className="animate-spin" size={24} />正在读取产品素材</div>}
      {data && products.length === 0 && (
        <OnboardingCard board={board} onNavigate={onNavigate} onNotify={onNotify} />
      )}
      {products.length > 0 && (
        <>
          <div className="product-mobile-bar">
            {showTypeFilter && (
              <div className="product-type-filter" role="group" aria-label="按产品类型筛选">
                {filterOptions.map((option) => (
                  <button key={option.value} type="button"
                    aria-pressed={effectiveType === option.value}
                    onClick={() => updateTypeFilter(option.value)}>
                    <span>{option.label}</span>
                    <span className="product-type-filter-count">{option.count}</span>
                  </button>
                ))}
              </div>
            )}
            {visibleProducts.length > 0 && activeProduct && (
              <Select
                label="选择产品"
                value={activeProduct.id}
                options={mobileSelectOptions}
                onChange={selectProduct}
              />
            )}
          </div>

          <div className="product-library-layout">
            <aside className="product-sidebar" aria-label="产品目录">
              <div className="product-sidebar-head">
                <div className="product-sidebar-search">
                  <Search size={14} aria-hidden="true" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(event) => setSearchQuery(event.target.value)}
                    placeholder="搜索产品名称…"
                    aria-label="搜索产品名称"
                  />
                  {searchQuery && (
                    <button type="button" className="product-sidebar-clear" aria-label="清空搜索"
                      onClick={() => setSearchQuery("")}>
                      <X size={13} aria-hidden="true" />
                    </button>
                  )}
                </div>
                {showTypeFilter && (
                  <div className="product-type-filter" role="group" aria-label="按产品类型筛选">
                    {filterOptions.map((option) => (
                      <button key={option.value} type="button"
                        aria-pressed={effectiveType === option.value}
                        onClick={() => updateTypeFilter(option.value)}>
                        <span>{option.label}</span>
                        <span className="product-type-filter-count">{option.count}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className="product-sidebar-list">
                {visibleProducts.length === 0 ? (
                  <div className="product-sidebar-empty">
                    <p>没有匹配的产品</p>
                    <button type="button" className="outline-btn" onClick={() => setSearchQuery("")}>清空搜索</button>
                  </div>
                ) : (
                  <ul className="product-sidebar-items">
                    {visibleProducts.map((product) => {
                      const kind = normalizedProductType(product)
                      const isDigital = kind === "digital"
                      const thumb = coverAsset(product)
                      const active = activeProduct?.id === product.id
                      return (
                        <li key={product.id}>
                          <button
                            type="button"
                            ref={active ? activeButton : undefined}
                            className="product-sidebar-item"
                            aria-current={active ? "true" : undefined}
                            onClick={() => selectProduct(product.id)}
                          >
                            <span className="product-sidebar-thumb" data-fit={isDigital ? "contain" : "cover"}>
                              {thumb
                                ? <img src={imageUrl(product.id, thumb.id, { thumb: true })} alt="" loading="lazy" />
                                : <ImageOff size={14} aria-hidden="true" />}
                            </span>
                            <span className="product-sidebar-info">
                              <span className="product-sidebar-name">
                                <span title={product.id}>{product.id}</span>
                                {product.pending.length > 0 && (
                                  <span className="product-sidebar-pending" role="img" aria-label="有待确认事项" title="有待确认事项" />
                                )}
                              </span>
                              <span className="product-sidebar-meta">{product.assets.length} 张素材{linkedProducts.has(product.id) && " · 广场已接单"}</span>
                            </span>
                          </button>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </div>
            </aside>

            <div className="product-detail-canvas">
              {activeProduct ? (
                <ProductMaterials
                  key={activeProduct.id}
                  product={activeProduct}
                  onOpenTask={linkedProducts.has(activeProduct.id) ? () => onOpenTask(activeProduct.id) : undefined}
                  onTrash={(item) => sendToTrash(activeProduct.id, item)}
                  onNotify={onNotify}
                />
              ) : (
                <div className="empty product-library-filtered-empty">
                  <p>找不到包含「{searchQuery}」的产品</p>
                  <button type="button" className="outline-btn" onClick={() => setSearchQuery("")}>清空搜索</button>
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  )
}

function ProductMaterials({ product, onTrash, onNotify, onOpenTask }: {
  onOpenTask?: () => void
  product: Product
  onTrash: (item: Material) => Promise<void>
  onNotify: (message: string, tone?: "success" | "warning") => void
}) {
  const { assets } = product
  const kind = normalizedProductType(product)
  const isDigital = kind === "digital"
  const [selected, setSelected] = useState<{ id: string; position: { left: number; top: number } } | null>(null)
  const [note, setNote] = useState<"待确认" | "后续可补拍" | null>(null)
  const [copiedLocation, setCopiedLocation] = useState(false)
  const [manualCopy, setManualCopy] = useState("")
  const [expanded, setExpanded] = useState(false)
  const [longDescription, setLongDescription] = useState(false)
  const description = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!copiedLocation) return
    const timer = window.setTimeout(() => setCopiedLocation(false), 1800)
    return () => window.clearTimeout(timer)
  }, [copiedLocation])
  useLayoutEffect(() => {
    const element = description.current
    if (!element) return
    const observer = new ResizeObserver(() => setLongDescription(element.scrollHeight > 400))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])
  const [trash, setTrash] = useState<{ asset: Material; position: { left: number; top: number } }>()
  const [trashBusy, setTrashBusy] = useState(false)
  const [trashError, setTrashError] = useState("")
  const assetIndex = assets.findIndex((item) => item.id === selected?.id)
  const asset = assets[assetIndex]
  const reshoot = isDigital || /^(暂无|无)[。.]?$/.test(product.reshoot.trim()) ? "" : product.reshoot
  const specs = assets.filter((item) => item.uses.some((purpose) => /尺寸|规格|尺码|测量/.test(purpose)))
  const hasDescription = Boolean(product.confirmed.length || product.description || specs.length || product.brand_profile)
  const preview = isDigital
    ? assets.find(item => item.available && item.asset_kind === "ui_screenshot") ?? assets.find(item => item.available)
    : undefined

  function openAsset(id: string) {
    setSelected({ id, position: { left: window.scrollX, top: window.scrollY } })
  }

  function moveAsset(direction: -1 | 1) {
    setSelected((current) => {
      if (!current) return current
      const index = assets.findIndex((item) => item.id === current.id)
      const next = assets[index + direction]
      return index >= 0 && next ? { ...current, id: next.id } : current
    })
  }

  async function confirmTrash() {
    if (!trash || trashBusy) return
    setTrashBusy(true)
    setTrashError("")
    try {
      await onTrash(trash.asset)
      setTrash(undefined)
    } catch (error) {
      setTrashError(error instanceof Error ? error.message : "图片暂时无法移到废纸篓")
    } finally {
      setTrashBusy(false)
    }
  }

  async function copyProductLocation() {
    const text = `产品素材：产品素材/${product.id}/`
    try {
      await navigator.clipboard.writeText(text)
      setCopiedLocation(true)
      onNotify("已复制产品定位信息")
    } catch {
      setManualCopy(text)
    }
  }

  return (
    <section className="product-library-group" aria-labelledby={`product-materials-${product.id}`}>
      <header className="product-library-group-header">
        <h2 className="product-library-title" id={`product-materials-${product.id}`} tabIndex={-1}>{product.id}</h2>
        <div className="product-note-actions">
          {onOpenTask && (
            <button type="button" onClick={onOpenTask}>
              <ArrowUpRight size={15} aria-hidden="true" />查看广场任务
            </button>
          )}
          {product.pending.length > 0 && (
            <button type="button" aria-haspopup="dialog" onClick={() => setNote("待确认")}>
              <CircleAlert size={15}/>待确认 <span>{product.pending.length}</span>
            </button>
          )}
          {reshoot && (
            <button type="button" aria-haspopup="dialog" onClick={() => setNote("后续可补拍")}>
              <Camera size={15}/>后续可补拍
            </button>
          )}
          <button
            type="button"
            className="product-copy-btn"
            aria-label={`复制产品 ${product.id} 的定位信息`}
            title={copiedLocation ? "已复制产品定位" : "复制产品定位"}
            onClick={() => void copyProductLocation()}
          >
            {copiedLocation ? <Check size={15} aria-hidden="true" /> : <Copy size={15} aria-hidden="true" />}
          </button>
        </div>
      </header>
      {manualCopy && (
        <ManualCopyDialog title="手动复制产品定位信息" text={manualCopy} onClose={() => setManualCopy("")} />
      )}
      {note && (
        <CoverDetailDialog title={note} subtitle={product.id} closeLabel={`关闭${note}`}
          className="product-note-dialog" onClose={() => setNote(null)}>
          <div className="product-library-description">
            {note === "待确认" ? (
              <dl>
                {product.pending.map(item => <div key={item.title}><dt>{item.title}</dt>{item.detail && <dd>{item.detail}</dd>}</div>)}
              </dl>
            ) : (
              <div className="markdown">
                <Markdown components={{ a: ({ children }) => <span>{children}</span>, img: ({ alt }) => <span>{alt}</span> }}>
                  {reshoot}
                </Markdown>
              </div>
            )}
          </div>
        </CoverDetailDialog>
      )}
      <div className="product-overview">
        <section>
          {isDigital && <h3><Images size={17}/>产品预览</h3>}
          {!isDigital ? <ProductModel product={product.id}/> : preview ? (
            <button type="button" className="product-preview" aria-label={`查看产品预览 ${preview.title}`}
              onClick={() => openAsset(preview.id)}>
              <img src={imageUrl(product.id, preview.id)} alt={preview.title} />
            </button>
          ) : <div className="empty">暂无可用截图</div>}
        </section>
        <section>
          <h3><FileText size={17}/>产品说明</h3>
          <div className="product-overview-copy" data-collapsed={!expanded && longDescription}
            tabIndex={!expanded && longDescription ? 0 : undefined} aria-label="产品说明正文">
            <div ref={description} className="product-library-description">
              {!hasDescription && <p>暂无产品说明</p>}
              {product.brand_profile && (
                <div className="product-brand-card">
                  <div className="product-brand-meta">
                    {product.brand_profile.category && <span>{product.brand_profile.category}</span>}
                    {product.brand_profile.website && (
                      <a href={product.brand_profile.website} target="_blank" rel="noreferrer">
                        {product.brand_profile.website.replace(/^https?:\/\//, "")} <ArrowUpRight size={13} />
                      </a>
                    )}
                  </div>
                  {product.brand_profile.brand_colors.length > 0 && (
                    <div className="product-brand-colors" aria-label="品牌色">
                      {product.brand_profile.brand_colors.map((hex) => (
                        <span key={hex} className="product-brand-swatch">
                          <i style={{ background: hex }} aria-hidden="true" />
                          {hex}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
              {product.confirmed.length > 0 && (
                <dl>
                  {product.confirmed.map((item) => (
                    <div key={item.title}><dt>{item.title}</dt><dd>{item.detail}</dd></div>
                  ))}
                </dl>
              )}
              {specs.length > 0 && (
                <ul className="product-library-specs" aria-label="规格参考图">
                  {specs.map((item) => (
                    <li key={item.id}>
                      <button type="button" onClick={() => openAsset(item.id)}>{item.id} {item.title}</button>
                      {item.note && <p>{item.note}</p>}
                    </li>
                  ))}
                </ul>
              )}
              {product.description && (
                <div className="markdown">
                  <Markdown remarkPlugins={[remarkGfm]}
                    components={{ a: ({ children }) => <span>{children}</span>, img: ({ alt }) => <span>{alt}</span> }}>
                    {product.description}
                  </Markdown>
                </div>
              )}
            </div>
          </div>
          {longDescription && <button type="button" className="product-expand" aria-expanded={expanded}
            onClick={() => setExpanded(!expanded)}>{expanded ? "收起说明" : "展开全文"}</button>}
        </section>
      </div>
      <div className="product-library-results">
        <h3><Images size={17}/>参考图库 <span>{assets.length} 张</span></h3>
        {product.issue && <div className="alert" role="alert">{product.issue}。</div>}
        {!product.issue && assets.length === 0 && (
          <div className="empty">该产品还没有已登记的参考图。</div>
        )}
        <ul className="product-material-grid">
          {assets.map((item) => {
            const subtitle = isDigital
              ? [item.feature || item.view, item.render_policy === "composite_only" ? "原图合成" : ""].filter(Boolean).join(" · ")
              : [item.color, item.view].filter(Boolean).join(" · ")
            return (
              <li key={item.id}>
                <button className="product-material" type="button" onClick={() => openAsset(item.id)}
                  aria-label={`查看 ${item.id} ${item.title}`}>
                  <div className="product-material-picture" data-fit={isDigital ? "contain" : "cover"}>
                    {item.available
                      ? <img src={imageUrl(product.id, item.id, { thumb: true })} alt="" loading="lazy" />
                      : <ImageOff size={25} aria-label="图片暂缺" />}
                  </div>
                  <div className="product-material-label">
                    <span className="product-material-id">{item.id}</span>
                    <span className="product-material-title" title={item.title}>{materialTitle(item.title)}</span>
                  </div>
                  {subtitle && <p title={subtitle}>{subtitle}</p>}
                </button>
                {item.available && item.sha256 && (
                  <button type="button" className="card-trash" title="移到废纸篓" aria-label={`将 ${item.id} 移到废纸篓`}
                    onClick={() => {
                      setTrashError("")
                      setTrash({ asset: item, position: { left: window.scrollX, top: window.scrollY } })
                    }}>
                    <Trash2 size={16} aria-hidden="true" />
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      </div>
      {trash && (
        <CoverDetailDialog title="将图片移到废纸篓？" subtitle={product.id} closeLabel="关闭移除确认"
          pagePosition={trash.position} busy={trashBusy} onClose={() => setTrash(undefined)}>
          <div className="product-library-description">
            <p>{trash.asset.id} · {trash.asset.title}</p>
            {trashError && <p className="alert" role="alert">{trashError}</p>}
            <div className="trash-actions">
              <button type="button" className="outline-btn" disabled={trashBusy} onClick={() => setTrash(undefined)}>取消</button>
              <button type="button" className="outline-btn trash-confirm" disabled={trashBusy}
                onClick={() => void confirmTrash()}>{trashBusy ? "正在移除…" : "移到废纸篓"}</button>
            </div>
          </div>
        </CoverDetailDialog>
      )}
      {asset && (
        <CoverDetailDialog title={`${asset.id} · ${asset.title}`} closeLabel="关闭素材详情"
          pagePosition={selected?.position}
          onKeyDown={(event) => {
            if (event.altKey || event.ctrlKey || event.metaKey || assetIndex < 0) return
            if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
              event.preventDefault()
              moveAsset(event.key === "ArrowLeft" ? -1 : 1)
            }
          }}
          onClose={() => setSelected(null)}>
          <div className="product-image-detail">
            <div className="product-image-viewer" data-pager={assetIndex >= 0}>
              {assetIndex >= 0 && (
                <button type="button" className="outline-btn product-image-arrow" title="上一张" aria-label="上一张"
                  aria-disabled={assetIndex === 0} onClick={() => moveAsset(-1)}>
                  <ChevronLeft size={20} aria-hidden="true" />
                </button>
              )}
              {asset.available
                ? <img className="product-image-original" src={imageUrl(product.id, asset.id)} alt={asset.title} />
                : <div className="empty">素材文件暂缺</div>}
              {assetIndex >= 0 && (
                <button type="button" className="outline-btn product-image-arrow" title="下一张" aria-label="下一张"
                  aria-disabled={assetIndex === assets.length - 1} onClick={() => moveAsset(1)}>
                  <ChevronRight size={20} aria-hidden="true" />
                </button>
              )}
            </div>
            <div className="product-image-info">
              <p className="product-image-product">
                所属产品 · {product.id}
                <span className="product-type-badge" data-type={kind}>{isDigital ? "虚拟" : "实体"}</span>
                {renderPolicyLabel(asset.render_policy) && (
                  <span className="product-policy-badge" data-policy={asset.render_policy}>
                    {renderPolicyLabel(asset.render_policy)}
                  </span>
                )}
              </p>
              <p className="product-image-meta">
                <span>{[
                  asset.mode,
                  isDigital ? asset.platform : asset.color,
                  isDigital ? asset.feature : "",
                  asset.view,
                  asset.dimensions?.join(" × "),
                ].filter(Boolean).join(" · ")}</span>
                {assetIndex >= 0 && <span role="status">{assetIndex + 1} / {assets.length}</span>}
              </p>
              {asset.uses.length > 0 && <p>用途　{asset.uses.join("、")}</p>}
              {[asset.note, ...asset.features, ...asset.limitations].filter(Boolean).map((note, i) => <p key={i}>{note}</p>)}
              <div className="product-image-links">
                {asset.available && (
                  <a href={imageUrl(product.id, asset.id)} target="_blank" rel="noreferrer">
                    打开原尺寸图 <ArrowUpRight size={14} />
                  </a>
                )}
                {asset.sources.map((source) => (
                  <a key={source.index} title={source.name} target="_blank" rel="noreferrer"
                    href={imageUrl(product.id, asset.id, { source: source.index })}
                    download={["HEIC", "HEIF"].includes(source.format) ? source.name : undefined}>
                    来源原图{asset.sources.length > 1 ? ` ${source.index + 1}` : ""} · {source.format} <ArrowUpRight size={14} />
                  </a>
                ))}
              </div>
            </div>
          </div>
        </CoverDetailDialog>
      )}
    </section>
  )
}
