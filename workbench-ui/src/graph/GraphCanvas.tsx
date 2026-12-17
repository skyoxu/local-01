// ADR-0031/35. Read-only viewer. Domain labels and inspection actions belong to the caller.
import {createContext,useContext,useEffect,useMemo,useRef,useState} from 'react'
import {Background,BaseEdge,Handle,MarkerType,MiniMap,Position,ReactFlow,useReactFlow,useViewport,
  type Edge,type EdgeProps,type Node,type NodeProps,type Viewport} from '@xyflow/react'
import {Maximize,Minus,Plus,Scan} from 'lucide-react'
import {height,layoutGraph,width} from './layout.ts'
import type {Item,Relation,Vertex} from './model.ts'
import '@xyflow/react/dist/style.css'
import './canvas.css'

export type Camera=Viewport
export type Card={heading:string;label:string;caption:string;tone:string;hint?:string}
type DrawNode=Node<Card,'card'>
type DrawEdge=Edge<{route:string},'route'>
type Props<T extends Item>={
  graph:{vertices:Vertex<T>[];relations:Relation[]}
  card:(v:Vertex<T>)=>Card
  center?:string
  selected?:string
  inspect:(id?:string)=>void
  focus:(id:string)=>void
  camera?:Camera
  remember:(camera:Camera)=>void
}
// Keep React Flow's edge objects and pointer hit areas stable while highlighting neighbors.
const Highlight=createContext<{active:Set<string>;related:Set<string>;target?:string}>({active:new Set(),related:new Set()})
function CardNode({id,data}:NodeProps<DrawNode>){
  const {target,related}=useContext(Highlight)
  return <div className={target&&!related.has(id)?"rg-card rg-muted":"rg-card"} data-tone={data.tone} data-hint={data.hint}>
    <Handle type="target" position={Position.Left}/>
    <div>{data.heading}</div><strong>{data.label}</strong><div>{data.caption}</div>
    <Handle type="source" position={Position.Right}/>
  </div>
}
function Route({id,data,markerEnd}:EdgeProps<DrawEdge>){
  const {active,target}=useContext(Highlight)
  return <BaseEdge className={active.has(id)?'rg-active':target?'rg-muted':''} id={id} path={data!.route} interactionWidth={18} markerEnd={markerEnd}/>
}
const nodeTypes={card:CardNode},edgeTypes={route:Route}
const fit={padding:0.12,maxZoom:1.08}
function Navigation({center}:{center?:string}){
  const flow=useReactFlow()
  const zoom=Math.round(useViewport().zoom*100)
  function locate(){
    const n=center&&flow.getNode(center)
    if(n)void flow.setCenter(n.position.x+width/2,n.position.y+height/2,{zoom:1,duration:200})
  }
  return <div className="rg-nav nodrag nopan">
    <button type="button" aria-label="缩小" data-hint="缩小" onClick={()=>void flow.zoomOut()}><Minus/></button>
    <span>{zoom}%</span>
    <button type="button" aria-label="放大" data-hint="放大" onClick={()=>void flow.zoomIn()}><Plus/></button>
    <button type="button" aria-label="适应画布" data-hint="适应画布" onClick={()=>void flow.fitView({...fit,duration:180})}><Maximize/></button>
    {center&&<button type="button" aria-label="定位当前节点" data-hint="定位当前节点" onClick={locate}><Scan/></button>}
  </div>
}

type Geometry=Awaited<ReturnType<typeof layoutGraph>>
// Fitting a wide graph can turn labels into dots. Keep the focal item in view at reading scale.
function readingCamera(layout:Geometry,center:string|undefined,area:HTMLDivElement|null):Camera|undefined{
  const p=center&&layout.positions.get(center)
  if(!p||!area?.clientWidth||!area.clientHeight)return
  const points=[...layout.positions.values()]
  const left=Math.min(...points.map(n=>n.x)),right=Math.max(...points.map(n=>n.x))+width
  const top=Math.min(...points.map(n=>n.y)),bottom=Math.max(...points.map(n=>n.y))+height
  const w=area.clientWidth,h=area.clientHeight
  const fitScale=Math.min(w/(right-left),h/(bottom-top))/1.2
  if(fitScale>=0.82)return
  const zoom=Math.min(1,(w-18)/width,(h-24)/height)
  const horizontal=p.x===left?0.23:p.x+width===right?0.77:0.5
  const margin=width*zoom/2+9
  const x=Math.max(margin,Math.min(w-margin,w*horizontal))
  return {x:x-(p.x+width/2)*zoom,y:h/2-(p.y+height/2)*zoom,zoom}
}
export function GraphCanvas<T extends Item>({graph,card,selected,center,inspect,focus,camera,remember}:Props<T>){
  const [hover,point]=useState<string>()
  const [result,set]=useState<{graph:typeof graph;layout?:Geometry}>()
  const [attempt,retry]=useState(0)
  const initial=useRef(camera)
  const surface=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    let active=true
    const timer=setTimeout(()=>{
      layoutGraph(graph).then(layout=>{
        if(!active)return
        initial.current??=readingCamera(layout,center,surface.current)
        set({graph,layout})
      },()=>{if(active)set({graph})})
    },30)
    return ()=>{active=false;clearTimeout(timer)}
  },[graph,attempt,center])
  const highlight=useMemo(()=>{
    const target=hover||selected,related=new Set<string>(),active=new Set<string>()
    if(target){
      related.add(target)
      for(const e of graph.relations)if(e.source===target||e.target===target||e.id===target){
        active.add(e.id);related.add(e.source);related.add(e.target)
      }
    }
    return {target,related,active}
  },[graph,hover,selected])
  const scene=useMemo(()=>{
    if(result?.graph!==graph||!result.layout)return
    const {positions,paths}=result.layout
    const edges:DrawEdge[]=graph.relations.map((e,i)=>{
      const implicit=e.pairs.every(p=>p.implicit)
      const color=e.cycle?'#bb5426':implicit?'#087f79':'#8596ad'
      return {...e,type:'route',data:{route:paths.get(i)!},zIndex:e.id===selected?4:0,
        className:[implicit?'rg-implicit':'',e.cycle?'rg-cycle':''].join(' '),
        ariaLabel:'依赖关系 '+(i+1)+(implicit?' · 参数依赖':'')+(e.cycle?' · 循环依赖':''),
        markerEnd:{type:MarkerType.ArrowClosed,color,width:16,height:16}}
    })
    const nodes:DrawNode[]=graph.vertices.map(v=>{
      const data=card(v)
      return {id:v.id,type:'card',data,position:positions.get(v.id)!,width,height,
        ariaLabel:data.heading+' '+data.label+' '+data.caption,
        className:[v.id===center?'rg-anchor':'',v.id===selected?'rg-chosen':''].join(' ')}
    })
    return {nodes,edges}
  },[graph,result,selected,center,card])
  if(!scene)return result?.graph===graph?
    <div role="alert">布局生成失败。<button type="button" onClick={()=>{set(undefined);retry(n=>n+1)}}>重试布局</button></div>:
    <div ref={surface} className="rg-loading" role="status">正在排列关系图…</div>
  return <div className="rg-canvas">
    <Highlight.Provider value={highlight}>
    <ReactFlow<DrawNode,DrawEdge> {...scene} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
      fitView={!initial.current} fitViewOptions={fit} defaultViewport={initial.current}
      onMoveEnd={(_,v)=>remember(v)} minZoom={0.025} maxZoom={2.4}
      nodesDraggable={false} nodesConnectable={false} edgesReconnectable={false}
      elementsSelectable={false} deleteKeyCode={null} zoomOnDoubleClick={false}
      onPaneClick={()=>inspect()} onNodeClick={(_,n)=>inspect(n.id)} onEdgeClick={(_,e)=>inspect(e.id)}
      onNodeMouseEnter={(_,n)=>point(n.id)} onNodeMouseLeave={()=>point(undefined)}
      onEdgeMouseEnter={(_,e)=>point(e.id)} onEdgeMouseLeave={()=>point(undefined)}
      onNodeDoubleClick={(_,n)=>{point(undefined);focus(n.id)}}>
      <Background gap={20} size={1} color="#ced8e4"/>
      <MiniMap pannable zoomable position="top-right" nodeColor={n=>n.id===center?'#285ea8':'#a9bdd6'}
        maskColor="rgba(225,234,245,.65)" aria-label="关系图小地图"/>
      <Navigation center={selected&&scene.nodes.some(n=>n.id===selected)?selected:center}/>
    </ReactFlow>
    </Highlight.Provider>
  </div>
}
