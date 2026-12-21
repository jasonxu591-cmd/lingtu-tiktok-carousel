import { useEffect, useRef, useState } from "react"
import useSWR from "swr"
import { Copy, RotateCcw } from "lucide-react"
import { copyTask, ManualCopyDialog } from "./AgentTask"
import { ModelViewer } from "./ModelViewer"
import { CoverDetailDialog } from "./CoverDetailDialog"
import { Select } from "./Select"
import type { Sketch, SketchLayer } from "./data"
import "./product-model.css"

export type Snapshot = { shapes:string[]; label:string; anchor:string }
export type Model = {
  views:{id:string; label:string; level:string}[]
  snapshot:Snapshot
  aspect:number
}
type Props = { product:string; sketch?:Sketch; replace?:(model:Model)=>void; insert?:(layer:SketchLayer)=>void }

async function fetchView(url:string):Promise<Model>{
  const res=await fetch(url)
  if(!res.ok) throw new Error("模型读取失败")
  return res.json()
}

export function snap(layer:SketchLayer, layers:SketchLayer[], near=true):SketchLayer {
  const anchor=layer[6]?.anchor
  let best=near?5:Infinity
  let result=layer
  for(const [kind,,cx,cy,w,h] of layers){
    const human=kind==="portrait"||kind==="person"
    let x=cx, y=cy, scale=1
    if(anchor==="颈部"&&human){
      const portrait=kind==="portrait"
      if(!near)scale=Math.min(1,w*(portrait?.30:.33)/layer[4],h*(portrait?.36:.20)/layer[5])
      y=cy+h*(portrait?.025:-.30)+layer[5]*scale/2
    }
    else if(anchor==="上身"&&human)y+=h*(kind==="portrait"?.25:-.17)
    else if(anchor==="头部"&&human)y-=h*(kind==="portrait"?.26:.40)
    else if(anchor==="狗背"&&kind==="dog"){x-=w*.09;y-=h*.02}
    else if(anchor==="平放"&&kind==="surface"){y-=h/2+layer[5]/2;x=layer[2]}
    else if(anchor!=="手持"||kind!=="hand")continue
    const distance=Math.hypot(layer[2]-x,layer[3]-y)
    if(distance<best && x>=0&&x<=100&&y>=0&&y<=100){
      best=distance
      result=[...layer]
      result[2]=Math.round(x);result[3]=Math.round(y)
      result[4]=Math.max(2,Math.round(layer[4]*scale))
      result[5]=Math.max(2,Math.round(layer[5]*scale))
    }
  }
  return result
}

export function ProductModel({product,sketch,insert,replace}:Props){
  const query=new URLSearchParams(window.location.search)
  const linked=!insert&&query.get("productModel")===product?query.get("view"):null
  const [view,setView]=useState(linked||"basic")
  const [angles,setAngles]=useState(linked==="wood"?[30,14,0]:[0,0,0])
  const [yaw,pitch,roll]=angles
  const [request,setRequest]=useState("")
  const [details,setDetails]=useState("")
  const [manual,setManual]=useState("")
  const [copied,setCopied]=useState(false)
  // Flat previews rotate in the browser. Limit 3D projections during continuous drags.
  const [projection,setProjection]=useState({view,yaw,pitch})
  const latest=useRef(projection)
  const timer=useRef<number | undefined>(undefined)
  useEffect(()=>{
    latest.current={view,yaw,pitch}
    if(insert || timer.current!==undefined || (projection.view===view && projection.yaw===yaw && projection.pitch===pitch))return
    timer.current=window.setTimeout(()=>{
      timer.current=undefined
      setProjection(latest.current)
    },50)
  },[view,yaw,pitch,insert,projection])
  useEffect(()=>()=>{window.clearTimeout(timer.current);timer.current=undefined},[])
  const live=insert||projection.view!==view
  const url="/api/product-library/model?"+new URLSearchParams({product,view,yaw:String(live?yaw:projection.yaw),
    pitch:String(live?pitch:projection.pitch),roll:String(insert?roll:0)})
  const {data,error,mutate,isLoading}=useSWR(url,fetchView,{keepPreviousData:true,shouldRetryOnError:false,dedupingInterval:350})
  const current=data?.views.find(v=>v.id===view)
  const mesh=current?.level==="3D"
  function choose(id:string){
    setCopied(false)
    setView(id)
    setAngles(data?.views.find(v=>v.id===id)?.level==="3D"?[30,14,0]:[0,0,0])
  }
  const [initialized,setInitialized]=useState(Boolean(linked||insert))
  useEffect(()=>{
    if(initialized||!data)return
    const preferred=data.views.find(v=>v.level==="3D")??data.views.find(v=>v.level==="精细")
    if(preferred)choose(preferred.id)
    setInitialized(true)
  },[data,initialized])
  function add(){
    if(!data||!sketch||!insert)return
    const [a,b]=sketch.ratio.split(":").map(Number)
    const ratio=data.aspect*b/a
    const width=Math.max(2,Math.round(Math.min(42,42*ratio)))
    const height=Math.max(2,Math.round(Math.min(42,42/ratio)))
    const layer:SketchLayer=["product",data.snapshot.label.slice(0,40),50,55,width,height,data.snapshot]
    insert(snap(layer,sketch.layers,false))
  }
  async function copy(){
    const text=[
      "请按 dashboard/产品模型.md 为指定商品"+request+"，产品目录名为 "+JSON.stringify(product)+"。",
      "从产品清单和有编号的实拍核实结构，保留已有模型与草案。仅在本地工作，不提交付费生成。若需额外算力先报价并等我确认。",
      "当前视图为 "+(data?.snapshot.label??"基础")+"。补充要求为 "+(details.trim()||"优先补齐常用视角和使用状态")+"。完成后校验并展示预览。"
    ].join("\n")
    try{await copyTask(Promise.resolve(text));setCopied(true)}catch{setManual(text)}
  }
  if(error)return <div role="alert">模型读取失败，请核对产品模型文件。<button className="outline-btn" onClick={()=>{choose("basic");void mutate()}}>重试</button></div>
  if(!data)return <p>正在读取产品模型…</p>
  const {snapshot,aspect,views}=data
  if(!insert)return <>
    <ModelViewer data={data} view={view} choose={choose} angles={angles} setAngles={setAngles}
      manage={action=>{setRequest(action);setDetails("");setCopied(false)}}/>
    {request&&<CoverDetailDialog title={request} subtitle={product} className="mv-dialog"
      onClose={()=>setRequest("")}>
      <div className="pm-controls mv-form">
        {request==="查看模型信息"?<>
          <strong>{current?.level}模型 · {current?.label}</strong>
          <p>使用位置　{snapshot.anchor}</p>
          <p>可用视图　{views.map(v=>v.label).join("、")}</p>
          <p>模型用于草图构图，商品外观以实拍为准。预览不消耗积分。</p>
        </>:<>
          <label htmlFor="model-prompt">补充要求（选填）</label>
          <textarea id="model-prompt" rows={4} placeholder="想补充哪些款式、视角或商品细节？" value={details}
            onChange={e=>{setDetails(e.target.value);setCopied(false)}}/>
          <p>复制指令后交给 Agent 执行。{request.includes("3D")?"3D 模型使用 Blender 制作。":""}如需额外付费，将先向你确认。</p>
          <button type="button" className="outline-btn progress-primary" onClick={copy}><Copy size={14}/>{copied?"已复制，粘贴给 Agent":"复制建模指令"}</button>
        </>}
      </div>
    </CoverDetailDialog>}
    {manual&&<ManualCopyDialog title="复制建模指令" text={manual} onClose={()=>setManual("")}/>}
  </>
  return <div className="pm pm-small">
    <div className="pm-stage">
      <span>{current?.level}模型</span>
      <svg role="img" aria-label={snapshot.label} viewBox={'0 0 '+100*aspect+' 100'}>
        <g transform={'scale('+aspect+' 1)'}>
          {snapshot.shapes.map((shape,i)=>{
            const [fill,...points]=shape.split(" ")
            return <polygon key={i} points={points.join(" ")} fill={fill} stroke={mesh?"#583921":"#36464d"} strokeWidth={mesh?.7:1.35} strokeLinejoin="round" vectorEffect="non-scaling-stroke"/>
          })}
        </g>
      </svg>
      <button title="重置角度" aria-label="重置角度" onClick={()=>setAngles([0,0,0])}><RotateCcw size={16}/></button>
    </div>
    <div className="pm-controls">
      <Select label="商品视图" options={views.map(v=>({value:v.id,label:v.level+" · "+v.label}))} value={view} onChange={choose}/>
      {["水平","俯仰","旋转"].map((title,i)=>(mesh||i===2)&&<label key={title}>{title}
        <input aria-label={title} type="range" min={i===1?-90:-180} max={i===1?90:180} value={angles[i]}
          onChange={e=>{setCopied(false);setAngles(angles.map((n,j)=>j===i?+e.target.value:n))}}/><span>{angles[i]}°</span></label>)}
      <p>{snapshot.anchor} · 拖到匹配的图层附近可自动对齐</p>
      <div className="pm-row">
        {replace&&<button className="outline-btn" disabled={isLoading||!current} onClick={()=>replace(data)}>替换当前模型</button>}
        <button className="outline-btn progress-primary" disabled={isLoading||!current||sketch!.layers.length>=24} onClick={add}>添加产品模型</button></div>
    </div>
  </div>
}
