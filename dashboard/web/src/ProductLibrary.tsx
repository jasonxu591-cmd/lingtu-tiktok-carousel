import { useState } from "react"
import { ArrowUpRight, Camera, ChevronLeft, ChevronRight, CircleAlert, FileText, ImageOff, LoaderCircle, Search, Trash2, X } from "lucide-react"
import type { LucideIcon } from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import useSWR from "swr"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { OnboardingCard, type GuideView } from "./OnboardingGuide"
import type { Board } from "./data"
import { Select } from "./Select"
import "./product-library.css"

interface Material {
  id: string
  title: string
  color: string
  view: string
  mode: string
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
  assets: Material[]
  pending: { title: string; detail: string }[]
  confirmed: { title: string; detail: string }[]
  description: string
  reshoot: string
  issue?: string
}

type ProductInfoTitle = "产品说明" | "待确认" | "后续可补拍"

const infoIcons: Record<ProductInfoTitle, LucideIcon> = { 产品说明: FileText, 待确认: CircleAlert, 后续可补拍: Camera }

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

function productHeadingId(product: Product) {
  return `product-materials-${product.id}`
}

const SELECTED_PRODUCT_STORAGE_KEY = "lingtu.productLibrary.selectedId"

function readStoredProductId(): string {
  try {
    return window.sessionStorage.getItem(SELECTED_PRODUCT_STORAGE_KEY) ?? ""
  } catch {
    return ""
  }
}

export function ProductLibrary({ board, onNotify, onNavigate }: {
  board?: Board
  onNotify: (message: string, tone?: "success" | "warning") => void
  onNavigate: (view: GuideView) => void
}) {
  const { data, error, mutate } = useSWR<{ products: Product[] }>(
    "/api/product-library", fetchProducts
  )
  const [searchQuery, setSearchQuery] = useState("")
  const [selectedId, setSelectedId] = useState(readStoredProductId)
  const products = data?.products ?? []

  const query = searchQuery.trim().toLowerCase()
  const visibleProducts = products.filter(product => product.id.toLowerCase().includes(query))
  const activeProduct = visibleProducts.find(product => product.id === selectedId) ?? visibleProducts[0]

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

  const mobileSelectOptions = visibleProducts.map((product) => ({
    value: product.id,
    label: `${product.id} · ${product.assets.length} 张素材`,
  }))

  const searchField = (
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
  )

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
            {searchField}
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
                {searchField}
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
                      const thumb = product.assets.find(item => item.available)
                      const active = activeProduct?.id === product.id
                      return (
                        <li key={product.id}>
                          <button
                            type="button"
                            className="product-sidebar-item"
                            aria-current={active ? "true" : undefined}
                            onClick={() => selectProduct(product.id)}
                          >
                            <span className="product-sidebar-thumb">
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
                              <span className="product-sidebar-meta">{product.assets.length} 张素材</span>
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
                  onTrash={(item) => sendToTrash(activeProduct.id, item)}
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

function ProductMaterials({ product, onTrash }: {
  product: Product
  onTrash: (item: Material) => Promise<void>
}) {
  const { assets } = product
  const [selected, setSelected] = useState<{ id: string; position: { left: number; top: number } } | null>(null)
  const [info, setInfo] = useState<{ title: ProductInfoTitle; position: { left: number; top: number } }>()
  const [trash, setTrash] = useState<{ asset: Material; position: { left: number; top: number } }>()
  const [trashBusy, setTrashBusy] = useState(false)
  const [trashError, setTrashError] = useState("")
  const assetIndex = assets.findIndex((item) => item.id === selected?.id)
  const asset = assets[assetIndex]
  const reshoot = /^(暂无|无)[。.]?$/.test(product.reshoot.trim()) ? "" : product.reshoot
  const specs = assets.filter((item) => item.uses.some((purpose) => /尺寸|规格|尺码|测量/.test(purpose)))
  const hasDescription = Boolean(product.confirmed.length || product.description || specs.length)
  const infoEntries: { title: ProductInfoTitle; available: boolean; count?: number }[] = [
    { title: "产品说明", available: hasDescription },
    { title: "待确认", available: product.pending.length > 0, count: product.pending.length },
    { title: "后续可补拍", available: Boolean(reshoot) },
  ]
  const visibleInfoEntries = infoEntries.filter((entry) => entry.available)

  function openAsset(id: string) {
    setSelected({ id, position: info?.position ?? { left: window.scrollX, top: window.scrollY } })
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

  return (
    <section className="product-library-group" aria-labelledby={productHeadingId(product)}>
      <header className="product-library-group-header">
        <div className="product-library-title">
          <h2 id={productHeadingId(product)} tabIndex={-1}>{product.id}</h2>
          <span className="product-library-count" role="status">{assets.length} 张素材</span>
        </div>
        {visibleInfoEntries.length > 0 && (
          <aside className="product-library-notes" aria-label="产品资料">
            {visibleInfoEntries.map(({ title, count }) => {
              const Icon = infoIcons[title]
              return (
                <button key={title} type="button" aria-haspopup="dialog" data-kind={title === "待确认" ? "warning" : undefined}
                  onClick={() => setInfo({ title, position: { left: window.scrollX, top: window.scrollY } })}>
                  <Icon size={14} aria-hidden="true" />
                  {title}
                  {count ? <span className="product-library-note-count">{count}</span> : null}
                </button>
              )
            })}
          </aside>
        )}
      </header>
      <div className="product-library-results">
        {product.issue && <div className="alert" role="alert">{product.issue}。</div>}
        {!product.issue && assets.length === 0 && (
          <div className="empty">该产品还没有已登记的参考图。</div>
        )}
        <ul className="product-material-grid">
          {assets.map((item) => (
            <li key={item.id}>
              <button className="product-material" type="button" onClick={() => openAsset(item.id)}
                aria-label={`查看 ${item.id} ${item.title}`}>
                <div className="product-material-picture">
                  {item.available
                    ? <img src={imageUrl(product.id, item.id, { thumb: true })} alt="" loading="lazy" />
                    : <ImageOff size={25} aria-label="图片暂缺" />}
                </div>
                <div className="product-material-label">
                  <span className="product-material-id">{item.id}</span>
                  <span className="product-material-title" title={item.title}>{materialTitle(item.title)}</span>
                </div>
                {(item.color || item.view) && <p>{[item.color, item.view].filter(Boolean).join(" · ")}</p>}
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
          ))}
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
      {info && !asset && (
        <CoverDetailDialog title={info.title} subtitle={product.id} closeLabel={`关闭${info.title}`}
          pagePosition={info.position} onClose={() => setInfo(undefined)}>
          <div className="product-library-description">
            {info.title === "待确认" && (
              <dl>
                {product.pending.map((item) => (
                  <div key={item.title}><dt>{item.title}</dt>{item.detail && <dd>{item.detail}</dd>}</div>
                ))}
              </dl>
            )}
            {info.title === "后续可补拍" && (
              <div className="markdown">
                <Markdown components={{ a: ({ children }) => <span>{children}</span>, img: ({ alt }) => <span>{alt}</span> }}>
                  {reshoot}
                </Markdown>
              </div>
            )}
            {info.title === "产品说明" && <>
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
            </>}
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
              <p className="product-image-product">所属产品 · {product.id}</p>
              <p className="product-image-meta">
                <span>{[asset.mode, asset.color, asset.view, asset.dimensions?.join(" × ")].filter(Boolean).join(" · ")}</span>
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
