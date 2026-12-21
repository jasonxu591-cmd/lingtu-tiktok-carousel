import { ProductModel, snap } from "./ProductModel"
import { useEffect, useRef, useState } from "react"
import type { Board, DraftPage, PlanningDraft, Series, Sketch, SketchLayer } from "./data"
import {
  ArtTools,
  Favorite,
  SavedArt,
  SceneFields,
  useSketch,
  post,
  withLayer,
  removeLayer,
  type Check,
} from "./SketchArt"
import { Select } from "./Select"
import { CoverDetailDialog } from "./CoverDetailDialog"
import "./storyboard.css"

type Page = Exclude<DraftPage, string>
type Kind = SketchLayer[0]
const kinds: Record<Kind, string> = {
  person: "全身人物",
  portrait: "半身人物",
  hand: "手部",
  cup: "随行杯",
  cross: "十字架项链",
  hood: "头套",
  dog: "狗",
  vest: "背心",
  bag: "包",
  product: "通用商品",
  case: "工具箱",
  surface: "桌面",
  prop: "道具",
  rope: "绳子",
}
const fields = [
  ["copy", "上图文案"],
  ["visual", "画面与动作"],
  ["purpose", "页面任务"],
  ["references", "参考素材"],
] as const
const bound = (n: number, min = 0, max = 100) => Math.max(min, Math.min(max, Math.round(n)))
const ratios = ["9:16", "3:4", "2:3", "4:5", "1:1"]
function initial(page: Page): Sketch {
  return { ratio: ratios.find((r) => page.visual.includes(r)) ?? "9:16", layers: [], textBox: [8, 8, 80, 17] }
}
export function Frame({
  page,
  active,
  select,
  change,
  editText,
  clean = false,
  large = false,
  onCheck,
}: {
  page: Page
  clean?: boolean
  large?: boolean
  onCheck?: (v: Check) => void
  active?: number
  select?: (n: number) => void
  change?: (s: Sketch) => void
  editText?: () => void
}) {
  const drag = useRef<{ x: number; y: number; index: number; start: Sketch } | undefined>(undefined)
  const sketch = page.sketch ?? initial(page)
  const [a, b] = sketch.ratio.split(":").map(Number),
    height = (300 * b) / a
  const [x, y, w, h] = sketch.textBox
  const { data, error, pending } = useSketch(sketch, page.copy, clean, !large && !change)
  useEffect(() => {
    if (onCheck && !pending) onCheck(data ?? { errors: error ? [error.message] : [], warnings: [] })
  }, [data, error, pending, onCheck])
  const order = data?.order?.length === sketch.layers.length ? data.order : sketch.layers.map((_, i) => i)
  function handle(index: number) {
    return {
      onPointerDown: (e: React.PointerEvent<SVGGElement>) => {
        if (!change || e.button !== 0) return
        e.preventDefault()
        select?.(index)
        if (sketch.details?.[index]?.locked) {
          e.stopPropagation()
          return
        }
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current = { index, x: e.clientX, y: e.clientY, start: sketch }
      },
      onLostPointerCapture: () => {
        drag.current = undefined
      },
    }
  }
  return (
    <svg
      className="sk-frame"
      viewBox={`0 0 300 ${height}`}
      aria-label="分镜草图"
      onPointerMove={(e) => {
        const d = drag.current
        if (!d || !change || !(e.buttons & 1)) return
        const matrix = e.currentTarget.getScreenCTM()
        if (!matrix) return
        const dx = (e.clientX - d.x) / matrix.a / 3,
          dy = (((e.clientY - d.y) / matrix.d) * 100) / height
        if (d.index === -1) {
          const [l, t, bw, bh] = d.start.textBox
          change({ ...d.start, textBox: [bound(l + dx, 0, 100 - bw), bound(t + dy, 0, 100 - bh), bw, bh] })
        } else
          change({
            ...d.start,
            layers: d.start.layers.map((v, n) => {
              if (n !== d.index) return v
              const moved: SketchLayer = [...v]
              moved[2] = bound(v[2] + dx)
              moved[3] = bound(v[3] + dy)
              return moved[6] ? snap(moved, d.start.layers) : moved
            }),
          })
      }}
    >
      <rect width="300" height={height} fill="#f7f3e9" />
      {data && <image width={300} height={height} href={data.image} preserveAspectRatio="none" />}
      {!data && (
        <text x="150" y={height / 2} textAnchor="middle" fill="#535665" fontSize={13}>
          {error ? "分镜暂不可用" : sketch.layers.length ? "绘制分镜中…" : "添加图层开始构图"}
        </text>
      )}
      {!clean &&
        order.map((i) => {
          const [, name, cx, cy, bw, bh] = sketch.layers[i]
          const width = bw * 3,
            tall = (bh * height) / 100
          return (
            <g key={i} {...handle(i)} transform={`translate(${(cx - bw / 2) * 3} ${((cy - bh / 2) * height) / 100})`}>
              <title>{name}</title>
              {data?.labels.includes(i) && (
                <text
                  x={width / 2}
                  y={tall / 2}
                  textAnchor="middle"
                  dominantBaseline="central"
                  fill="#263330"
                  fontWeight="600"
                  fontSize={Math.min(13, tall * 0.7, (width * 0.94) / Math.max(1, name.length))}
                >
                  {name}
                </text>
              )}
              <rect
                width={width}
                height={tall}
                fill={pending && active === i ? "#7654ff25" : "transparent"}
                stroke={active === i ? "var(--color-accent)" : "none"}
                strokeWidth="1.5"
                vectorEffect="non-scaling-stroke"
              />
            </g>
          )
        })}
      {!clean && page.copy.trim() !== "无" && (
        <g {...handle(-1)} onDoubleClick={editText} transform={`translate(${x * 3} ${(y * height) / 100})`}>
          <rect
            width={w * 3}
            height={(h * height) / 100}
            fill="transparent"
            stroke={active === -1 ? "var(--color-accent)" : "none"}
            strokeDasharray="5 3"
          />
        </g>
      )}
    </svg>
  )
}

export function Strip({ pages }: { pages: DraftPage[] }) {
  if (!pages.some((p) => typeof p !== "string" && p.sketch)) return null
  return (
    <span className="sk-strip">
      {pages
        .slice(0, 6)
        .map((p, i) =>
          typeof p !== "string" && p.sketch ? <Frame key={i} page={p} /> : <span key={i}>P{i + 1}</span>,
        )}
      {pages.length > 6 && <span>+{pages.length - 6}</span>}
    </span>
  )
}

type Props = {
  series: Series
  onClose: () => void
  onBoardChange: (b: Board) => void
  onCopyGeneration: () => Promise<void>
  update: (id: string, input: object) => Promise<Board>
  reference?: string
}
export function Storyboard({ series, onClose, onBoardChange, onCopyGeneration, update, reference }: Props) {
  const [draft, setDraft] = useState<PlanningDraft>(series.draft!)
  const [index, setIndex] = useState(0),
    [active, setActive] = useState(0)
  const [clean, setClean] = useState(false)
  const [checks, setChecks] = useState<Check>({ errors: [], warnings: [] })
  const [report, setReport] = useState<Check[]>([])
  const [kind, setKind] = useState<Kind>("product")
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState(""),
    [saving, setSaving] = useState(false)
  const saved = useRef(draft),
    version = useRef(series.draftVersion),
    copyRef = useRef<HTMLTextAreaElement>(null)
  const history = useRef<PlanningDraft[]>([])
  const page = draft.pages[index] as Page
  const sketch = page.sketch ?? initial(page),
    layers = sketch.layers
  const layer = layers[active],
    text = active === -1 && page.copy.trim() !== "无"
  const locked = !!sketch.details?.[active]?.locked
  const dirty = draft !== saved.current
  useEffect(() => {
    if (!dirty && !saving && series.draft && series.draftVersion !== version.current) {
      saved.current = series.draft
      version.current = series.draftVersion
      history.current = []
      setDraft(series.draft)
      setActive(0)
    }
  }, [series.draftVersion, series.draft, dirty, saving])
  useEffect(() => {
    if (!dirty && !saving) return
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = true
    }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [dirty, saving])
  function change(next: PlanningDraft) {
    if (history.current.at(-1) !== draft && !dragging) history.current.push(draft)
    if (history.current.length > 50) history.current.shift()
    setDraft(next)
    setError("")
    setReport([])
  }
  function patch(data: Partial<Page>) {
    change({ ...draft, pages: draft.pages.map((p, i) => (index === i ? { ...page, ...data } : p)) })
  }
  function paint(next: Sketch) {
    patch({ sketch: next.layers.length ? next : undefined })
  }
  function editLayer(n: number, value: number | string) {
    if (!layer || locked) return
    const next = [...layer] as SketchLayer
    next[n] = value
    paint({ ...sketch, layers: layers.map((v, i) => (i === active ? next : v)) })
  }
  const valid = !!(
    draft.theme.trim() &&
    draft.cover.trim() &&
    draft.pages.every(
      (p) =>
        typeof p !== "string" &&
        fields.every(([key]) => p[key].trim()) &&
        p.sketch?.layers.every((l) => l[1].trim()) !== false,
    )
  )
  async function save() {
    if (!dirty || saving || !valid) return
    setSaving(true)
    setError("")
    try {
      const board = await update(series.id, { version: version.current, draft })
      const latest = board.series.find((s) => s.id === series.id)
      if (!latest?.draftVersion) throw new Error("任务状态已变化，暂时无法继续编辑")
      if (
        draft.pages.some((p, i) => typeof p !== "string" && p.sketch && !(latest.draft?.pages[i] as Page)?.sketch)
      ) {
        throw new Error("当前服务未保存草图，请重启工作台后重试")
      }
      saved.current = draft
      version.current = latest.draftVersion
      onBoardChange(board)
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败，请重试")
    } finally {
      setSaving(false)
    }
  }
  useEffect(() => {
    if (!dirty || saving || error || !valid || dragging) return
    const timer = setTimeout(() => void save(), 850)
    return () => clearTimeout(timer)
  }, [draft, saving, error, valid, dirty, dragging])
  function selectPage(n: number) {
    setIndex(n)
    setActive(0)
  }
  async function inspect() {
    try {
      setReport(await post<Check[]>("check", JSON.stringify(draft)))
    } catch (e) {
      setError(e instanceof Error ? e.message : "检查失败")
    }
  }
  function copyScene() {
    const previous = draft.pages[index - 1]
    if (!previous || typeof previous === "string" || !previous.sketch) {
      setError("上一页没有分镜")
      return
    }
    const origin = previous.sketch
    const background = (l: SketchLayer) => l[0] === "surface" || l[0] === "prop"
    const selected = origin.layers.flatMap((l, i) => (background(l) || origin.details?.[i]?.locked ? [i] : []))
    if (!selected.length) {
      setError("上一页没有可复制的场景或锁定图层")
      return
    }
    const sources = selected.map((i) => ({ s: origin, i }))
    for (const [i, l] of layers.entries()) {
      if (background(l) || selected.some((j) => origin.details?.[j]?.locked && origin.layers[j][1] === l[1])) continue
      sources.push({ s: sketch, i })
    }
    if (sources.length > 24) {
      setError("复制后超过 24 层，请先精简道具")
      return
    }
    const next: Sketch = {
      ...sketch,
      camera: origin.camera,
      panels: origin.panels,
      ratio: origin.ratio,
      layers: sources.map(({ s, i }) => s.layers[i]),
      details: sources.map(({ s, i }) => {
        const d = { ...s.details?.[i] }
        if (s !== origin) d.panel = undefined
        if (d.target) {
          const old = s.layers[d.target - 1]
          const j = sources.findIndex(({ s: from, i: k }) =>
            s === from ? k === d.target! - 1 : old[0] === from.layers[k][0] && old[1] === from.layers[k][1],
          )
          d.target = j < 0 ? undefined : j + 1
        }
        return d
      }),
    }
    paint(next)
    setActive(0)
  }
  return (
    <CoverDetailDialog
      title={draft.theme}
      subtitle={series.product + " · 待生成"}
      className="progress-draft-dialog"
      busy={saving || dirty}
      closeLabel="关闭策划草案"
      onClose={onClose}
    >
      <div className="progress-draft-content sk-content">
        <div className="sk-toolbar">
          <span role="status">
            {error || (!valid ? "请补全空白字段" : saving ? "保存中…" : dirty ? "待保存" : "已保存")}
          </span>
          <button className="outline-btn" aria-pressed={clean} onClick={() => setClean(!clean)}>
            {clean ? "返回编辑" : "无字参考图"}
          </button>
          <button className="outline-btn" disabled={!valid} onClick={inspect}>
            检查全套
          </button>
          <button
            className="outline-btn"
            disabled={!history.current.some((v) => v !== draft)}
            onClick={() => {
              let prev = history.current.pop()
              if (prev === draft) prev = history.current.pop()
              if (prev) setDraft(prev)
              setActive(0)
              setError("")
              setReport([])
            }}
          >
            撤销
          </button>
          {dirty && (
            <>
              <button
                className="outline-btn"
                disabled={saving}
                onClick={() => {
                  setDraft(saved.current)
                  setError("")
                  history.current = []
                }}
              >
                放弃未保存修改
              </button>
              <button className="outline-btn" disabled={saving || !valid} onClick={() => void save()}>
                保存策划
              </button>
            </>
          )}
          <button
            className="outline-btn progress-primary"
            disabled={saving || dirty}
            onClick={() => void onCopyGeneration()}
          >
            复制生成指令
          </button>
        </div>
        <div className="sk-layout">
          <nav aria-label="策划页">
            {draft.pages.map((p, i) => (
              <button key={i} aria-pressed={index === i} onClick={() => selectPage(i)}>
                {(p as Page).sketch ? <Frame page={p as Page} /> : <span>文字稿</span>}
                {i === 0 ? "01 封面" : String(i + 1).padStart(2, "0")}
              </button>
            ))}
          </nav>
          <section className="sk-stage">
            <div
              onPointerDown={(e) => {
                if (
                  !clean &&
                  layers.length &&
                  e.button === 0 &&
                  e.target instanceof SVGElement &&
                  e.target.closest("g")
                ) {
                  if (history.current.at(-1) !== draft) history.current.push(draft)
                  if (history.current.length > 50) history.current.shift()
                  setDragging(true)
                }
              }}
              onLostPointerCapture={() => setDragging(false)}
              onPointerUp={() => setDragging(false)}
              onPointerCancel={() => setDragging(false)}
            >
              <Frame
                key={index}
                page={page}
                clean={clean}
                onCheck={setChecks}
                active={layers.length ? active : undefined}
                change={layers.length ? paint : undefined}
                select={setActive}
                editText={() => {
                  copyRef.current?.focus()
                  copyRef.current?.select()
                }}
              />
            </div>
            {page.patternRole && <strong className="sk-role">{page.patternRole}</strong>}
            <p>
              {clean
                ? "生图端无字 PNG · 仅预览"
                : layers.length
                  ? "拖动调整位置 · 双击文字编辑"
                  : "旧文字稿 · 添加图层后启用草图"}
            </p>
            {(checks.errors.length > 0 || checks.warnings.length > 0) && (
              <p className="sk-warn">{checks.errors[0] ?? checks.warnings[0]}</p>
            )}
          </section>
          <section className="sk-props">
            <h3>
              第 {index + 1} 页　{page.patternRole || "构图"}
            </h3>
            {!!report.length && (
              <div className="sk-report">
                <strong>全套检查 · {report.length} 页</strong>
                {report.map((r, j) => (
                  <button key={j} onClick={() => selectPage(j)}>
                    第 {j + 1} 页　{[...r.errors, ...r.warnings].join(" · ") || "布局检查通过"}
                  </button>
                ))}
              </div>
            )}
            <SceneFields scene={draft.scene ?? {}} change={(scene) => change({ ...draft, scene })} />
            <SavedArt product={series.product} sketch={sketch} paint={paint} select={setActive} />
            <div className="sk-row sk-sharing">
              <Favorite product={series.product} draft={draft} />
              {index > 0 && (
                <button className="outline-btn" onClick={copyScene} title="替换本页环境与道具，保留本页人物和商品">
                  沿用上一页场景与锁定图层
                </button>
              )}
            </div>
            {page.dependsOn && (
              <p>
                {page.dependsOn.length
                  ? page.dependsOn
                      .map((n) => `等第 ${n} 页通过${page.waitOnly?.includes(n) ? "（仅验收）" : "并引用"}`)
                      .join(" · ")
                  : "独立页，可并行生成"}
              </p>
            )}
            <div className="sk-tools">
              <Select
                label="图层类型"
                options={Object.entries(kinds).map(([value, label]) => ({ value, label }))}
                value={kind}
                onChange={(v) => setKind(v as Kind)}
              />
              <button
                className="outline-btn"
                disabled={layers.length >= 24}
                onClick={() => {
                  const item: SketchLayer = [
                    kind,
                    kinds[kind],
                    50,
                    56,
                    kind === "surface" ? 100 : 36,
                    kind === "person" ? 65 : 32,
                  ]
                  const back = kind === "surface"
                  paint(withLayer(sketch, item, back))
                  setActive(back ? 0 : layers.length)
                }}
              >
                添加图层
              </button>
            </div>
            {(layers.length < 24 || layer?.[0] === "product") && (
              <details>
                <summary>产品模型 · 从产品库添加</summary>
                <ProductModel
                  key={series.product}
                  product={series.product}
                  sketch={sketch}
                  replace={
                    !locked && layer?.[0] === "product"
                      ? ({ snapshot, aspect }) => {
                          const [a, b] = sketch.ratio.split(":").map(Number)
                          const width = Math.min(layer[4], (100 * aspect * b) / a)
                          const next: SketchLayer = [
                            "product",
                            snapshot.label.slice(0, 40),
                            layer[2],
                            layer[3],
                            bound(width, 2),
                            bound((width * a) / b / aspect, 2),
                            snapshot,
                          ]
                          paint({ ...sketch, layers: layers.map((v, i) => (i === active ? next : v)) })
                        }
                      : undefined
                  }
                  insert={(item) => {
                    paint(withLayer(sketch, item))
                    setActive(layers.length)
                  }}
                />
              </details>
            )}
            {layers.length > 0 && (
              <>
                <div className="sk-tools">
                  <Select
                    label="当前图层"
                    options={[
                      ...layers.map((l, i) => ({ label: i + 1 + " · " + l[1], value: String(i) })),
                      ...(page.copy.trim() === "无" ? [] : [{ label: "上图文案", value: "-1" }]),
                    ]}
                    value={String(active)}
                    onChange={(v) => setActive(Number(v))}
                  />
                  <Select
                    label="画幅"
                    value={sketch.ratio}
                    options={ratios.map((value) => ({ value, label: value }))}
                    onChange={(ratio) => paint({ ...sketch, ratio })}
                  />
                </div>
                {layer && (
                  <div className="sk-tools">
                    <input
                      disabled={locked}
                      aria-label="图层名称"
                      maxLength={40}
                      value={layer[1]}
                      onChange={(e) => editLayer(1, e.target.value)}
                    />
                    <button
                      className="outline-btn"
                      disabled={locked}
                      onClick={() => {
                        paint(removeLayer(sketch, active))
                        setActive(0)
                      }}
                    >
                      移除图层
                    </button>
                  </div>
                )}
                {((!locked && layer) || text) && (
                  <div className="sk-sliders">
                    {(text ? ["左距", "顶距", "宽度", "高度"] : ["中心 X", "中心 Y", "宽度", "高度"]).map(
                      (name, i) => (
                        <label key={name}>
                          {name} {text ? sketch.textBox[i] : layer[(i + 2) as 2 | 3 | 4 | 5]}%
                          <input
                            type="range"
                            min={i < 2 ? 0 : 2}
                            max={text ? 100 - sketch.textBox[(i + 2) % 4] : 100}
                            value={text ? sketch.textBox[i] : layer[(i + 2) as 2 | 3 | 4 | 5]}
                            onChange={(e) => {
                              if (text) {
                                const textBox: Sketch["textBox"] = [...sketch.textBox]
                                textBox[i] = +e.target.value
                                paint({ ...sketch, textBox })
                              } else editLayer(i + 2, +e.target.value)
                            }}
                          />
                        </label>
                      ),
                    )}
                  </div>
                )}
              </>
            )}
            <ArtTools sketch={sketch} active={active} paint={paint} select={setActive} />
            {fields.map(([key, label]) => (
              <label key={key}>
                {label}
                <textarea
                  ref={key === "copy" ? copyRef : undefined}
                  rows={key === "visual" ? 5 : 2}
                  value={page[key]}
                  onChange={(e) => patch({ [key]: e.target.value })}
                />
              </label>
            ))}
            <details>
              <summary>主题与封面思路</summary>
              {reference && <img src={reference} width={105} alt="原封面" />}
              {(["theme", "cover"] as const).map((key) => (
                <textarea
                  key={key}
                  aria-label={key === "theme" ? "主题" : "封面思路"}
                  rows={3}
                  value={draft[key]}
                  onChange={(e) => change({ ...draft, [key]: e.target.value })}
                />
              ))}
              {draft.pattern && (
                <p>
                  {draft.pattern.name} · {draft.pattern.type} · {draft.pattern.id}
                  <br />
                  {draft.pattern.reason}
                </p>
              )}
              {series.planningInput?.kind === "remake" && (
                <a href={series.planningInput.url} target="_blank" rel="noreferrer">
                  查看原案例
                </a>
              )}
            </details>
          </section>
        </div>
      </div>
    </CoverDetailDialog>
  )
}
