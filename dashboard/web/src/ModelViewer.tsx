import { useEffect, useRef, useState } from "react"
import { Box, ChevronDown, Copy, Maximize2, Minimize2, Minus, Plus, RotateCcw, RotateCw } from "lucide-react"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { Select } from "./Select"
import type { Model } from "./ProductModel"

const clamp = (n: number, min: number, max: number) => Math.max(min, Math.min(max, n))
const wrap = (n: number) => Math.round(n - 360 * Math.floor((n + 180) / 360))
const presets = [["正面",0,0],["侧面",90,0],["背面",180,0],["俯视",0,90]] as const
type Props = {
  data: Model
  view: string
  choose: (id: string) => void
  angles: number[]
  setAngles: (value: number[]) => void
  manage: (action: string) => void
}

export function ModelViewer({data, view, choose, angles, setAngles, manage}: Props) {
  const {views, snapshot, aspect} = data
  const current = views.find(v => v.id === view)
  const mesh = current?.level === "3D"
  const [yaw,pitch,roll] = angles
  const [scale,setScale] = useState(1)
  const [offset,setOffset] = useState([0,0])
  const [full,setFull] = useState(false)
  const [used,setUsed] = useState(false)
  const [menu,setMenu] = useState(false)
  const toolbar = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const surface = useRef<HTMLDivElement>(null)
  const drag = useRef<{id:number; x:number; y:number; mode:string; start:number[]; angle:number} | null>(null)

  useEffect(() => {
    if (!menu) return
    function outside(e:Event) {
      if (!toolbar.current?.contains(e.target as Node)) setMenu(false)
    }
    function escape(e:KeyboardEvent) {
      if (e.key === "Escape") { setMenu(false); trigger.current?.focus() }
    }
    document.addEventListener("pointerdown",outside)
    document.addEventListener("focusin",outside)
    document.addEventListener("keydown",escape)
    return () => {
      document.removeEventListener("pointerdown",outside)
      document.removeEventListener("focusin",outside)
      document.removeEventListener("keydown",escape)
    }
  },[menu])

  function zoom(factor:number) {
    setUsed(true)
    setScale(s => clamp(s*factor, .4, 4))
  }
  useEffect(() => {
    const el = surface.current!
    function wheel(e:WheelEvent) {
      if (e.ctrlKey || e.metaKey) return
      e.preventDefault()
      zoom(Math.exp(-clamp(e.deltaY * (e.deltaMode ? 16 : 1),-150,150)*.002))
    }
    el.addEventListener("wheel",wheel,{passive:false})
    return () => el.removeEventListener("wheel",wheel)
  },[full])

  function reset() {
    setOffset([0,0]); setScale(1); setAngles(mesh ? [30,14,0] : [0,0,0])
  }
  function pan(x:number,y:number) {
    const el = surface.current!
    setOffset([clamp(x,-el.clientWidth*.46,el.clientWidth*.46),clamp(y,-el.clientHeight*.46,el.clientHeight*.46)])
  }
  function direction(e:React.PointerEvent) {
    const r=surface.current!.getBoundingClientRect()
    return Math.atan2(e.clientY-r.top-r.height/2-offset[1],e.clientX-r.left-r.width/2-offset[0])*180/Math.PI
  }
  function start(e:React.PointerEvent<HTMLDivElement>) {
    if (!e.isPrimary || (e.button!==0 && e.button!==2)) return
    const mode=(e.target as Element).closest(".mv-handle")?"roll":mesh && e.button===0 && !e.shiftKey?"orbit":"move"
    e.currentTarget.focus({preventScroll:true})
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current={id:e.pointerId,x:e.clientX,y:e.clientY,mode,start:mode==="move"?offset:angles,angle:direction(e)}
    setUsed(true)
  }
  function move(e:React.PointerEvent<HTMLDivElement>) {
    const d=drag.current
    if (!d || e.pointerId!==d.id) return
    const dx=e.clientX-d.x,dy=e.clientY-d.y
    const [a,b,c]=d.start
    if (d.mode==="move") pan(a+dx,b+dy)
    else if (d.mode==="roll") setAngles([a,b,wrap(c+direction(e)-d.angle)])
    else setAngles([wrap(a+dx*.75),clamp(Math.round(b-dy*.6),-90,90),c])
  }
  const hint = mesh ? "拖动旋转 · 右键平移 · 滚轮缩放" : "拖动平移 · 拖动圆形手柄旋转"
  const canvas = <div className="mv-canvas" data-full={full}>
    <div className="mv-surface" ref={surface} tabIndex={0} aria-label={hint+"，方向键调整，双击缩放"}
      onPointerDown={start} onPointerMove={move} onLostPointerCapture={()=>{drag.current=null}}
      onContextMenu={e=>e.preventDefault()}
      onDoubleClick={e=>{if(!(e.target as Element).closest(".mv-handle")) setScale(scale>1?1:2)}}
      onKeyDown={e=>{
        const x=Number(e.key==="ArrowRight")-Number(e.key==="ArrowLeft")
        const y=Number(e.key==="ArrowDown")-Number(e.key==="ArrowUp")
        if(!x&&!y)return
        e.preventDefault();setUsed(true)
        if(mesh&&!e.shiftKey)setAngles([wrap(yaw+x*5),clamp(pitch-y*5,-90,90),roll])
        else pan(offset[0]+x*10,offset[1]+y*10)
      }}>
      <div className="mv-object" style={{transform:`translate(${offset[0]}px,${offset[1]}px)`}}>
        <svg role="img" aria-label={snapshot.label} viewBox={`0 0 ${100*aspect} 100`}
          style={{transform:`rotate(${roll}deg) scale(${scale})`}}>
          <g transform={`scale(${aspect} 1)`}>
            {snapshot.shapes.map((shape,i)=>{
              const [fill,...points]=shape.split(" ")
              return <polygon key={i} points={points.join(" ")} fill={fill} stroke={mesh?"#583921":"#36464d"}
                strokeWidth={mesh?.7:1.35} strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
            })}
          </g>
        </svg>
        {!mesh&&<span className="mv-handle" title="拖动旋转"><RotateCw size={16}/></span>}
      </div>
    </div>
    <div className="mv-top">
      {views.length===1 ? <span className="mv-badge">{current?.level}模型</span> :
        views.length<=3 ? <div className="mv-bar">{views.map(v=><button type="button" key={v.id}
          title={v.label} aria-pressed={v.id===view} onClick={()=>{choose(v.id);setOffset([0,0]);setScale(1);setUsed(false)}}>
          {views.filter(o=>o.level===v.level).length===1?v.level+"模型":v.label}</button>)}</div> :
        <Select label="商品视图" options={views.map(v=>({value:v.id,label:v.level+" · "+v.label}))} value={view}
          onChange={id=>{choose(id);setOffset([0,0]);setScale(1);setUsed(false)}}/>}
      <div className="mv-bar">
        <button type="button" aria-label="重置视图" title="重置视图" onClick={reset}><RotateCcw size={16}/></button>
        <button type="button" aria-label={full?"退出全屏":"全屏预览"} title={full?"退出全屏":"全屏预览"}
          onClick={()=>{setOffset([0,0]);setFull(!full)}}>{full?<Minimize2 size={16}/>:<Maximize2 size={16}/>}</button>
      </div>
    </div>
    <div className="mv-bottom">
      {!used&&<span className="mv-hint">{hint}</span>}
      <div className="mv-actions">
        {mesh?<div className="mv-bar">{presets.map(([label,a,b])=><button type="button" key={label}
          aria-pressed={wrap(yaw)===wrap(a)&&pitch===b&&roll===0}
          onClick={()=>{setUsed(true);setOffset([0,0]);setAngles([a,b,0])}}>{label}</button>)}</div>:
          <div className="mv-bar">
            {[-1,1].map(i=><button type="button" key={i} aria-label={i<0?"左转 15 度":"右转 15 度"}
              title={i<0?"左转 15°":"右转 15°"} onClick={()=>{setUsed(true);setAngles([yaw,pitch,wrap(roll+i*15)])}}>
              {i<0?<RotateCcw size={15}/>:<RotateCw size={15}/>}</button>)}
            <span>{roll}°</span>
          </div>}
        <div className="mv-bar">
          <button type="button" aria-label="缩小" disabled={scale<=.4} onClick={()=>zoom(.8)}><Minus size={15}/></button>
          <button type="button" title="恢复原始大小" onClick={()=>{setOffset([0,0]);setScale(1)}}>{Math.round(scale*100)}%</button>
          <button type="button" aria-label="放大" disabled={scale>=4} onClick={()=>zoom(1.25)}><Plus size={15}/></button>
        </div>
      </div>
    </div>
  </div>
  return <div className="mv">
    <div className="mv-header">
      <h3><Box size={17}/>产品模型</h3>
      <div ref={toolbar}>
        <button type="button" ref={trigger} className="mv-manage" aria-expanded={menu} onClick={()=>setMenu(!menu)}>
          模型管理 <ChevronDown size={14}/></button>
        {menu&&<div className="mv-menu">
          {["完善模型","创建 3D 模型","重新生成模型","查看模型信息"].map(action=><button key={action} type="button"
            onClick={()=>{setMenu(false);trigger.current?.focus();manage(action)}}>{action}</button>)}
        </div>}
      </div>
    </div>
    {full?<CoverDetailDialog title={current?.label??"产品模型"} className="mv-full" closeLabel="关闭预览"
      onClose={()=>{setFull(false);setOffset([0,0])}}>{canvas}</CoverDetailDialog>:canvas}
  </div>
}
