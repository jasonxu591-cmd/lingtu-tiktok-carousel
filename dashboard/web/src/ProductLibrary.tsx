import { useLayoutEffect, useRef, useState } from "react"
import { ArrowUpRight, ChevronLeft, ChevronRight, ImageOff, LoaderCircle, Trash2 } from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import useSWR from "swr"
import { ProductDetailDialog } from "./ProductDetailDialog"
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
  routes: { page: string; color: string; primary: string[]; optional: string[] }[]
  pending: { title: string; detail: string }[]
  confirmed: { title: string; detail: string }[]
  description: string
  reshoot: string
  issue?: string
}

type ProductInfoTitle = "产品说明" | "待确认" | "后续可补拍"
type ProductFilters = { color: string; use: string }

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

function filterOptions(all: string, values: string[]) {
  return [{ value: "", label: all }, ...Array.from(new Set(values.filter(Boolean)), (value) => ({ value, label: value }))]
}

function findMaterials(product: Product, color: string, use: string) {
  const primary = new Set<string>()
  const optional = new Set<string>()
  const byId = new Map(product.assets.map((asset) => [asset.id, asset]))
  for (const route of product.routes) {
    if (use && route.page !== use) continue
    const accepts = (id: string) => !color || route.color === color || byId.get(id)?.color === color
    route.primary.filter(accepts).forEach((id) => primary.add(id))
    route.optional.filter(accepts).forEach((id) => optional.add(id))
  }
  return product.assets.flatMap((asset) => {
    const rank = primary.has(asset.id) ? 0 : optional.has(asset.id) ? 1 : 2
    if (rank === 2 && ((color && asset.color !== color) || (use && !asset.uses.includes(use)))) return []
    return [{ asset, rank }]
  }).sort((a, b) => use ? a.rank - b.rank : 0)
}

function productHeadingId(product: Product) {
  return `product-materials-${product.id}`
}

export function ProductLibrary() {
  const { data, error, mutate } = useSWR<{ products: Product[] }>(
    "/api/product-library", fetchProducts
  )
  const [filters, setFilters] = useState<Record<string, ProductFilters>>({})
  const [currentHeading, setCurrentHeading] = useState("")
  const [trashMessage, setTrashMessage] = useState("")
  const products = data?.products ?? []
  const hasProducts = products.length > 0
  const controlsRef = useRef<HTMLDivElement>(null)
  const jumpNavRef = useRef<HTMLElement>(null)
  const jumpScroll = useRef<number | null>(null)
  const filterHeading = useRef("")

  function jumpToProduct(product: Product) {
    const heading = document.getElementById(productHeadingId(product))
    if (!heading) return

    setCurrentHeading(heading.id)
    heading.focus({ preventScroll: true })
    heading.scrollIntoView({ behavior: "instant" })
    // At the bottom of the page a short section may not reach the sticky controls.
    jumpScroll.current = window.scrollY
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
    setTrashMessage(`已将 ${asset.id} ${asset.title} 移到废纸篓`)
  }

  useLayoutEffect(() => {
    const controls = controlsRef.current
    const library = controls?.parentElement
    if (!controls || !library) return

    const headings = Array.from(library.querySelectorAll<HTMLHeadingElement>(".product-library-title > h2"))
    let frame: number | null = null
    jumpScroll.current = null

    const syncCurrentHeading = () => {
      const scroll = window.scrollY
      if (jumpScroll.current !== null && Math.abs(scroll - jumpScroll.current) < 1) return
      jumpScroll.current = null

      const boundary = controls.getBoundingClientRect().bottom + 16
      let current = headings[0]
      for (const heading of headings) {
        if (heading.getBoundingClientRect().top > boundary) break
        current = heading
      }
      if (scroll > 1 && scroll + window.innerHeight >= document.documentElement.scrollHeight - 1) {
        current = headings[headings.length - 1]
      }
      setCurrentHeading(current?.id ?? "")
    }
    const schedule = () => {
      if (frame !== null) return
      frame = window.requestAnimationFrame(() => {
        frame = null
        syncCurrentHeading()
      })
    }
    const update = () => {
      library.style.setProperty("--product-controls-height", `${controls.offsetHeight}px`)
      syncCurrentHeading()
    }
    update()
    if (filterHeading.current) {
      const heading = document.getElementById(filterHeading.current)
      filterHeading.current = ""
      if (heading) {
        heading.scrollIntoView({ behavior: "instant" })
        jumpScroll.current = window.scrollY
        setCurrentHeading(heading.id)
      }
    }
    const observer = new ResizeObserver(update)
    observer.observe(controls, { box: "border-box" })
    window.addEventListener("scroll", schedule, { passive: true })
    window.addEventListener("resize", schedule)
    return () => {
      observer.disconnect()
      window.removeEventListener("scroll", schedule)
      window.removeEventListener("resize", schedule)
      if (frame !== null) window.cancelAnimationFrame(frame)
      library.style.removeProperty("--product-controls-height")
    }
  }, [data, filters])
  useLayoutEffect(() => {
    const nav = jumpNavRef.current
    const active = nav?.querySelector('button[aria-current="location"]')
    if (!nav || !active) return

    const strip = nav.getBoundingClientRect()
    const button = active.getBoundingClientRect()
    if (button.left < strip.left) {
      nav.scrollLeft += button.left - strip.left - 4
    } else if (button.right > strip.right) {
      nav.scrollLeft += button.right - strip.right + 4
    }
  }, [currentHeading])
  const groups = products.map((product) => {
    const available = { ...product, assets: product.assets.filter((item) => item.available) }
    const colors = filterOptions("全部色款", [
      ...product.routes.map((route) => route.color), ...available.assets.map((item) => item.color),
    ])
    const uses = filterOptions("全部用途", [
      ...product.routes.map((route) => route.page), ...available.assets.flatMap((item) => item.uses),
    ])
    const saved = filters[product.id]
    const savedColor = saved?.color ?? ""
    const color = savedColor && findMaterials(available, savedColor, "").length ? savedColor : ""
    const useOptions = uses.filter(({ value }) => !value || findMaterials(available, color, value).length > 0)
    const use = useOptions.find(({ value }) => value === saved?.use)?.value ?? ""
    const colorOptions = colors.filter(({ value }) => !value || findMaterials(available, value, use).length > 0)
    return { product, colorOptions, useOptions, color, use, results: findMaterials(product, color, use) }
  })
  const scope = groups.find(({ product }) => productHeadingId(product) === currentHeading) ?? groups[0]

  function applyFilters(next: ProductFilters) {
    if (!scope) return
    filterHeading.current = productHeadingId(scope.product)
    setFilters((current) => ({
      ...current,
      [scope.product.id]: next,
    }))
  }

  return (
    <div className="main-inner product-library">
      <span className="sr-only" role="status">{trashMessage}</span>
      {error && <div className="alert" role="alert">产品库暂时无法读取，请刷新页面重试。</div>}
      {!data && !error && <div className="empty"><LoaderCircle className="animate-spin" size={24} />正在读取产品素材</div>}
      {data && products.length === 0 && <div className="empty">还没有可浏览的产品素材。</div>}
      {hasProducts && (
        <>
          <div className="sticky-controls product-library-controls" ref={controlsRef}>
            {groups.length > 0 && (
              <nav className="product-library-jump" aria-label="跳转到产品" ref={jumpNavRef}>
                {groups.map(({ product }) => (
                  <button key={product.id} type="button"
                    aria-current={currentHeading === productHeadingId(product) ? "location" : undefined}
                    onClick={() => jumpToProduct(product)}>{product.id}</button>
                ))}
              </nav>
            )}
            {scope && (
              <div key={scope.product.id} className="product-library-filters" role="group" aria-label="素材筛选">
                <Select label="色款" value={scope.color} options={scope.colorOptions}
                  onChange={(color) => applyFilters({ color, use: scope.use })} />
                <Select label="用途" value={scope.use} options={scope.useOptions}
                  onChange={(use) => applyFilters({ color: scope.color, use })} />
                <button type="button" className="product-library-clear-filters" disabled={!scope.color && !scope.use}
                  onClick={() => applyFilters({ color: "", use: "" })}>清除筛选</button>
              </div>
            )}
          </div>
          <div className="product-library-groups">
            {groups.map(({ product, results, use }) => (
              <ProductMaterials key={product.id} product={product} results={results} showRank={Boolean(use)}
                onTrash={(item) => sendToTrash(product.id, item)} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function ProductMaterials({ product, results, showRank, onTrash }: {
  product: Product
  results: ReturnType<typeof findMaterials>
  showRank: boolean
  onTrash: (item: Material) => Promise<void>
}) {
  const [selected, setSelected] = useState<{ id: string; position: { left: number; top: number } } | null>(null)
  const [info, setInfo] = useState<{ title: ProductInfoTitle; position: { left: number; top: number } }>()
  const [trash, setTrash] = useState<{ asset: Material; position: { left: number; top: number } }>()
  const [trashBusy, setTrashBusy] = useState(false)
  const [trashError, setTrashError] = useState("")
  const asset = product.assets.find((item) => item.id === selected?.id)
  const assetIndex = results.findIndex((item) => item.asset.id === selected?.id)
  const reshoot = /^(暂无|无)[。.]?$/.test(product.reshoot.trim()) ? "" : product.reshoot
  const specs = product.assets.filter((item) => item.uses.some((purpose) => /尺寸|规格|尺码|测量/.test(purpose)))
  const hasDescription = Boolean(product.confirmed.length || product.description || specs.length)
  const infoEntries: { title: ProductInfoTitle; available: boolean }[] = [
    { title: "产品说明", available: hasDescription },
    { title: "待确认", available: product.pending.length > 0 },
    { title: "后续可补拍", available: Boolean(reshoot) },
  ]
  const visibleInfoEntries = infoEntries.filter((entry) => entry.available)

  function openAsset(id: string) {
    setSelected({ id, position: info?.position ?? { left: window.scrollX, top: window.scrollY } })
  }

  function moveAsset(direction: -1 | 1) {
    setSelected((current) => {
      if (!current) return current
      const index = results.findIndex(({ asset: item }) => item.id === current.id)
      const next = results[index + direction]
      return index >= 0 && next ? { ...current, id: next.asset.id } : current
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
          <span className="product-library-count" role="status">{results.length} 张素材</span>
        </div>
        {visibleInfoEntries.length > 0 && (
          <aside className="product-library-notes" aria-label="产品资料">
            {visibleInfoEntries.map(({ title }) => (
              <button key={title} type="button" aria-haspopup="dialog"
                onClick={() => setInfo({ title, position: { left: window.scrollX, top: window.scrollY } })}>
                {title}
              </button>
            ))}
          </aside>
        )}
      </header>
      <div className="product-library-results">
        {product.issue && <div className="alert" role="alert">{product.issue}。</div>}
        {!product.issue && results.length === 0 && (
          <div className="empty">{product.assets.length ? "没有符合当前筛选的图片。" : "该产品还没有已登记的参考图。"}</div>
        )}
        <ul className="product-material-grid">
          {results.map(({ asset: item, rank }) => (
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
                  <span className="product-material-title" title={item.title}>{item.title}</span>
                  {showRank && rank < 2 && <span className={`product-material-rank rank-${rank}`}>{rank === 0 ? "首选" : "备选"}</span>}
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
        <ProductDetailDialog title="将图片移到废纸篓？" subtitle={product.id} closeLabel="关闭移除确认"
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
        </ProductDetailDialog>
      )}
      {info && !asset && (
        <ProductDetailDialog title={info.title} subtitle={product.id} closeLabel={`关闭${info.title}`}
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
        </ProductDetailDialog>
      )}
      {asset && (
        <ProductDetailDialog title={`${asset.id} · ${asset.title}`} closeLabel="关闭素材详情"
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
                  aria-disabled={assetIndex === results.length - 1} onClick={() => moveAsset(1)}>
                  <ChevronRight size={20} aria-hidden="true" />
                </button>
              )}
            </div>
            <div className="product-image-info">
              <p className="product-image-product">所属产品 · {product.id}</p>
              <p className="product-image-meta">
                <span>{[asset.mode, asset.color, asset.view, asset.dimensions?.join(" × ")].filter(Boolean).join(" · ")}</span>
                {assetIndex >= 0 && <span role="status">{assetIndex + 1} / {results.length}</span>}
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
        </ProductDetailDialog>
      )}
    </section>
  )
}
