import { useEffect, useState, useRef } from "react"
import useSWR from "swr"
import type { LayerDetail, Panel, Scene, Sketch, SketchLayer } from "./data"
import { Select } from "./Select"

export type Check = { errors: string[]; warnings: string[] }
type Rendered = Check & {
  image: string
  labels: number[]
  order: number[]
  keys: Record<string, string>
  sha256: string
}
type Catalog = {
  props: Record<string, [string, string, number]>
  hands: Record<string, string>
  poses: Record<string, string>
  cameras: string[]
  depths: string[]
  actions: string[]
}
export async function post<T>(url: string, body: string): Promise<T> {
  const res = await fetch("/api/storyboard/" + url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
  })
  if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail || "请检查分镜服务")
  return res.json()
}
// A long editing session can produce hundreds of distinct PNGs. Bound both
// cached frames and requests while a slider or a pointer is moving.
const frames = new Map<string, Promise<Rendered>>()
function render(url: string, json: string) {
  const key = url + json
  const found = frames.get(key)
  if (found) return found
  if (frames.size >= 48) frames.delete(frames.keys().next().value!)
  const request = post<Rendered>(url, json).catch((error) => {
    frames.delete(key)
    throw error
  })
  frames.set(key, request)
  return request
}
export function useSketch(sketch: Sketch, copy: string, clean: boolean, thumb: boolean) {
  const json = sketch.layers.length && sketch.layers.every((l) => l[1].trim()) ? JSON.stringify({ sketch, copy }) : ""
  const url = "preview?clean=" + clean + "&thumb=" + thumb
  const [frame, setFrame] = useState<{ url: string; json: string; data?: Rendered; error?: Error }>()
  const latest = useRef(json)
  const [stable, setStable] = useState(json)
  const changing = stable !== json
  useEffect(() => {
    latest.current = json
  }, [json])
  useEffect(() => {
    if (!changing) return
    const timer = window.setTimeout(() => setStable(latest.current), thumb ? 180 : 55)
    return () => window.clearTimeout(timer)
  }, [stable, changing, thumb])
  useEffect(() => {
    if (!stable) {
      setFrame(undefined)
      return
    }
    let alive = true
    render(url, stable).then(
      (data) => {
        if (alive) setFrame({ url, json: stable, data })
      },
      (error) => {
        if (alive) setFrame({ url, json: stable, error })
      },
    )
    return () => {
      alive = false
    }
  }, [stable, url])
  const match = frame?.url === url
  const pending = !!json && (!match || frame?.json !== json)
  return {
    data: match && (!clean || !pending) ? frame.data : undefined,
    error: match ? frame.error : undefined,
    pending,
  }
}

const opts = (a: string[]) => a.map((value) => ({ value, label: value }))
const auto = { value: "", label: "自动" }
const layouts: Record<string, Panel[]> = {
  单幅: [],
  左右: [
    [0, 0, 50, 100, "平视"],
    [50, 0, 50, 100, "平视"],
  ],
  上下: [
    [0, 0, 100, 50, "平视"],
    [0, 50, 100, 50, "平视"],
  ],
  上二下一: [
    [0, 0, 50, 33, "特写"],
    [50, 0, 50, 33, "特写"],
    [0, 33, 100, 67, "平视"],
  ],
  上一下二: [
    [0, 0, 100, 67, "平视"],
    [0, 67, 50, 33, "特写"],
    [50, 67, 50, 33, "特写"],
  ],
  四宫格: [
    [0, 0, 50, 50, "平视"],
    [50, 0, 50, 50, "平视"],
    [0, 50, 50, 50, "平视"],
    [50, 50, 50, 50, "平视"],
  ],
}
const fields = {
  room: "场景",
  light: "光线",
  cast: "出镜角色",
  wardrobe: "衣着",
  product: "商品款式",
  props: "固定道具",
}
export function SceneFields({ scene, change }: { scene: Scene; change: (s: Scene) => void }) {
  return (
    <details>
      <summary>系列共享设定</summary>
      <p>仅在相应人物或商品出镜时带入选角和款式。</p>
      {Object.entries(fields).map(([key, label]) => (
        <label key={key}>
          {label}
          <input
            maxLength={500}
            value={scene[key as keyof Scene] ?? ""}
            onChange={(e) => change({ ...scene, [key]: e.target.value })}
          />
        </label>
      ))}
    </details>
  )
}

export function detailsOf(s: Sketch): LayerDetail[] {
  return s.layers.map((_, i) => s.details?.[i] ?? {})
}
export function withLayer(s: Sketch, item: SketchLayer, back = false, meta: LayerDetail = {}): Sketch {
  const ds = detailsOf(s)
  return {
    ...s,
    layers: back ? [item, ...s.layers] : [...s.layers, item],
    details: back ? [meta, ...ds.map((d) => (d.target ? { ...d, target: d.target + 1 } : d))] : [...ds, meta],
  }
}
export function removeLayer(s: Sketch, i: number): Sketch {
  return {
    ...s,
    layers: s.layers.filter((_, j) => j !== i),
    details: detailsOf(s)
      .filter((_, j) => j !== i)
      .map((d) =>
        !d.target
          ? d
          : d.target === i + 1
            ? { ...d, target: undefined, action: undefined }
            : d.target > i + 1
              ? { ...d, target: d.target - 1 }
              : d,
      ),
  }
}

type Props = { sketch: Sketch; active: number; paint: (s: Sketch) => void; select: (n: number) => void }
export function ArtTools({ sketch: s, active: i, paint, select }: Props) {
  const { data: c } = useSWR<Catalog>("/api/storyboard/catalog", async (url) => (await fetch(url)).json(), {
    revalidateOnFocus: false,
  })
  const [prop, setProp] = useState("fan")
  const [panel, setPanel] = useState(0)
  if (!c) return null
  const layer = s.layers[i],
    kind = layer?.[0],
    ds = detailsOf(s),
    d = ds[i]
  const update = (patch: LayerDetail) =>
    paint({ ...s, details: ds.map((v, j) => (i === j ? { ...v, ...patch } : v)) })
  function chooseArt(art: string) {
    const name = c?.props[art]?.[0]
    const layers = s.layers.map((l, j): SketchLayer => (i === j && name ? [l[0], name, l[2], l[3], l[4], l[5]] : l))
    paint({
      ...s,
      layers,
      details: ds.map((v, j) => (i === j ? { ...v, art: art || undefined, custom: undefined } : v)),
    })
  }
  const panels = s.panels ?? [],
    idx = Math.min(panel, panels.length - 1),
    p = panels[idx]
  const layout = Object.entries(layouts).find(
    ([, items]) =>
      JSON.stringify(items.map((a) => a.slice(0, 4))) === JSON.stringify(panels.map((a) => a.slice(0, 4))),
  )?.[0]
  const props = Object.entries(c.props).map(([value, [label]]) => ({ value, label }))
  const variants =
    kind === "prop" || kind === "surface"
      ? props
      : Object.entries(kind === "hand" ? c.hands : kind === "person" ? c.poses : {}).map(([value, label]) => ({
          value,
          label,
        }))
  function adjust(n: number, v: number | string) {
    const next: Panel = [...p]
    next[n] = v
    // Move assigned contents with their panel, retaining local scale and offset.
    const layers = s.layers.map((l, j) => {
      const assigned =
        ds[j].panel ??
        panels.findIndex(([x, y, w, h]) => l[2] >= x && l[2] <= x + w && l[3] >= y && l[3] <= y + h) + 1
      if (n === 4 || assigned !== idx + 1 || ds[j].locked) return l
      const a: SketchLayer = [...l]
      for (const k of [0, 1] as const) {
        const ratio = next[(k + 2) as 2 | 3] / p[(k + 2) as 2 | 3]
        a[(k + 2) as 2 | 3] = Math.min(100, Math.max(0, Math.round(next[k] + (l[(k + 2) as 2 | 3] - p[k]) * ratio)))
        a[(k + 4) as 4 | 5] = Math.min(100, Math.max(2, Math.round(l[(k + 4) as 4 | 5] * ratio)))
      }
      return a
    })
    paint({ ...s, layers, panels: panels.map((b, j) => (j === idx ? next : b)) })
  }
  return (
    <>
      <details className="sk-shot">
        <summary>
          镜头与分格 · {s.camera ?? "自动"} / {layout ?? "自定义"}
        </summary>
        <div className="sk-pair">
          <Select
            label="整页机位"
            value={s.camera ?? ""}
            options={[auto, ...opts(c.cameras)]}
            onChange={(v) => paint({ ...s, camera: v || undefined })}
          />
          <Select
            label="分格布局"
            value={layout ?? ""}
            options={opts(Object.keys(layouts))}
            onChange={(v) => {
              setPanel(0)
              paint({ ...s, panels: layouts[v], details: ds.map((a) => ({ ...a, panel: undefined })) })
            }}
          />
        </div>
        {p && (
          <>
            <div className="sk-pair">
              <Select
                label="选择分格"
                value={String(idx)}
                options={panels.map((_, j) => ({ label: "第 " + (j + 1) + " 格", value: String(j) }))}
                onChange={(v) => setPanel(+v)}
              />
              <Select label="分格机位" value={p[4]} options={opts(c.cameras)} onChange={(v) => adjust(4, v)} />
            </div>
            <div className="sk-sliders">
              {["左距", "顶距", "宽度", "高度"].map((name, n) => {
                const k = (n % 2) as 0 | 1,
                  others = panels.filter(
                    (b, j) =>
                      j !== idx &&
                      b[(1 - k) as 0 | 1] < p[(1 - k) as 0 | 1] + p[(3 - k) as 2 | 3] &&
                      p[(1 - k) as 0 | 1] < b[(1 - k) as 0 | 1] + b[(3 - k) as 2 | 3],
                  )
                const min = Math.max(0, ...others.filter((b) => b[k] < p[k]).map((b) => b[k] + b[(k + 2) as 2 | 3]))
                const max = Math.min(100, ...others.filter((b) => b[k] > p[k]).map((b) => b[k]))
                return (
                  <label key={name}>
                    {name} {p[n]}%
                    <input
                      type="range"
                      min={n < 2 ? min : 2}
                      max={max - p[((n + 2) % 4) as 0 | 1 | 2 | 3]}
                      value={p[n]}
                      onChange={(e) => adjust(n, +e.target.value)}
                    />
                  </label>
                )
              })}
            </div>
          </>
        )}
      </details>
      <div className="sk-tools">
        <Select label="道具库" value={prop} options={props} onChange={setProp} />
        <button
          className="outline-btn"
          disabled={s.layers.length >= 24}
          onClick={() => {
            const [name, , aspect] = c.props[prop],
              [a, b] = s.ratio.split(":").map(Number)
            const back = ["wall", "floor", "grass", "sky"].includes(prop)
            const [x, y, w, h] = p ?? [0, 0, 100, 100]
            const width = back ? w : Math.min(w * 0.58, (h * 0.75 * aspect * b) / a)
            const item: SketchLayer = [
              back ? "surface" : "prop",
              name,
              x + w / 2,
              y + h / 2,
              Math.max(2, Math.round(width)),
              back ? h : Math.max(2, Math.round((width * a) / b / aspect)),
            ]
            paint(
              withLayer(s, item, back, { art: prop, panel: p ? idx + 1 : undefined, depth: back ? "背景" : "中景" }),
            )
            select(back ? 0 : s.layers.length)
          }}
        >
          添加道具
        </button>
      </div>
      {d && (
        <details key={i} open className="sk-detail">
          <summary>{layer[1]} · 图形与动作</summary>
          <div className="sk-row">
            <button className="outline-btn" aria-pressed={!!d.locked} onClick={() => update({ locked: !d.locked })}>
              {d.locked ? "解除锁定" : "锁定位置"}
            </button>
            <button
              className="outline-btn"
              disabled={d.locked}
              onClick={() => update({ flip: !(d.flip ?? layer[1].includes("向左")) })}
            >
              水平翻转
            </button>
            {variants.length > 0 && !d.custom && (
              <input
                type="color"
                aria-label="图层主色"
                disabled={d.locked}
                value={d.color ?? "#7fb4d9"}
                onChange={(e) => update({ color: e.target.value })}
              />
            )}
          </div>
          {!d.locked && (
            <div className="sk-pair">
              {variants.length > 0 && (
                <Select
                  label="图形或姿态"
                  value={d.art ?? ""}
                  options={[{ value: "", label: "按名称匹配" }, ...variants]}
                  onChange={chooseArt}
                />
              )}
              <Select
                label="景深"
                value={d.depth ?? "中景"}
                options={opts(c.depths)}
                onChange={(depth) => update({ depth })}
              />
              <Select
                label="道具视角"
                value={d.view ?? ""}
                options={[{ value: "", label: "跟随机位" }, ...opts(["正面", "侧面", "俯视"])]}
                onChange={(view) => update({ view: view || undefined })}
              />
              {!!panels.length && (
                <Select
                  label="所属分格"
                  value={String(d.panel ?? "")}
                  options={[
                    auto,
                    ...panels.map((_, j) => ({ label: "第 " + (j + 1) + " 格", value: String(j + 1) })),
                  ]}
                  onChange={(v) => update({ panel: +v || undefined })}
                />
              )}
              <Select
                label="交互动作"
                value={d.action ?? ""}
                options={[{ value: "", label: "无动作" }, ...opts(c.actions)]}
                onChange={(v) => update({ action: v || undefined, target: v ? d.target : undefined })}
              />
              {d.action && (
                <Select
                  label="交互对象"
                  value={String(d.target ?? "")}
                  options={[
                    { value: "", label: "选择对象" },
                    ...s.layers.flatMap((l, j) =>
                      j === i ? [] : [{ label: j + 1 + " " + l[1], value: String(j + 1) }],
                    ),
                  ]}
                  onChange={(v) => update({ target: +v || undefined })}
                />
              )}
            </div>
          )}
        </details>
      )}
    </>
  )
}

type Library = {
  props: { name: string; aspect: number; kind: "surface" | "prop"; detail: LayerDetail }[]
  patterns: {
    name: string
    source: string
    pattern: string
    product: string
    pages: { role: string; sketch: Sketch }[]
  }[]
}

export function Favorite({ product, draft }: { product: string; draft: import("./data").PlanningDraft }) {
  const [saved, setSaved] = useState("")
  const [error, setError] = useState(false)
  const body = JSON.stringify({ product, draft })
  return (
    <button
      className="outline-btn"
      disabled={saved === body}
      onClick={async () => {
        try {
          await post("favorite", body)
          setSaved(body)
          setError(false)
        } catch {
          setError(true)
        }
      }}
    >
      {saved === body ? "已收藏" : error ? "收藏失败，重试" : "收藏构图"}
    </button>
  )
}

export function SavedArt({
  product,
  sketch,
  paint,
  select,
}: {
  product: string
  sketch: Sketch
  paint: (s: Sketch) => void
  select: (i: number) => void
}) {
  const [opened, setOpened] = useState(false)
  const { data, error } = useSWR<Library>(
    opened ? "/api/storyboard/library?product=" + encodeURIComponent(product) : null,
    async (url) => (await fetch(url)).json(),
    { dedupingInterval: 0 },
  )
  const [prop, setProp] = useState("0"),
    [pattern, setPattern] = useState("0"),
    [page, setPage] = useState("0")
  const item = data?.props[+prop],
    entry = data?.patterns[+pattern],
    template = entry?.pages[+page]
  return (
    <details onToggle={(e) => setOpened(e.currentTarget.open)}>
      <summary>复用道具与构图范式</summary>
      {error && <p>暂时无法加载分镜库</p>}
      {data && !entry && !item && <p>保存新道具或收藏整套构图后，可在这里复用。</p>}
      {data && item && (
        <div className="sk-tools">
          <Select
            label="已保存道具"
            value={prop}
            options={data.props.map((v, j) => ({ label: v.name, value: String(j) }))}
            onChange={setProp}
          />
          <button
            className="outline-btn"
            disabled={sketch.layers.length >= 24}
            onClick={() => {
              const [a, b] = sketch.ratio.split(":").map(Number)
              const w = Math.max(2, Math.min(48, ((65 * b) / a) * item.aspect))
              paint(
                withLayer(
                  sketch,
                  [item.kind, item.name, 50, 50, w, Math.min(100, Math.max(2, (w * a) / b / item.aspect))],
                  false,
                  item.detail,
                ),
              )
              select(sketch.layers.length)
            }}
          >
            加入本页
          </button>
        </div>
      )}
      {data && entry && template && (
        <>
          <Select
            label="分镜范式"
            value={pattern}
            options={data.patterns.map((v, j) => ({
              label: v.product + " · " + v.name,
              value: String(j),
              detail: v.source,
            }))}
            onChange={(v) => {
              setPattern(v)
              setPage("0")
            }}
          />
          <div className="sk-tools">
            <Select
              label="复用页"
              value={page}
              options={entry.pages.map((v, j) => ({ label: j + 1 + " · " + v.role, value: String(j) }))}
              onChange={setPage}
            />
            <button
              className="outline-btn"
              onClick={() => {
                const origin = template.sketch
                const layers = origin.layers.map((l) =>
                  entry.product !== product &&
                  ["cup", "vest", "bag", "cross", "hood", "case", "product"].includes(l[0])
                    ? (["product", "待替换商品", l[2], l[3], l[4], l[5]] as SketchLayer)
                    : l,
                )
                paint({ ...origin, layers })
                select(0)
              }}
            >
              套用构图
            </button>
          </div>
          <p>替换本页图层及文案框，保留文案。跨商品复用后请重新选择商品视图。</p>
        </>
      )}
    </details>
  )
}
