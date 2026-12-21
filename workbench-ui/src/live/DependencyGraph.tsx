// AD-8/10, ADR-0031/32/35. Only the current pinned report is projected, never queried or mutated.
import {useMemo,useRef,useState} from 'react'
import {ArrowLeft,ArrowRight,BookOpen,Expand,Minimize,Network,Route,ScanSearch} from 'lucide-react'
import {GraphCanvas,type Camera} from '../graph/GraphCanvas.tsx'
import {indexGraph,projectGraph,type Vertex,type View} from '../graph/model.ts'
import {ruleRows,type MechanicReport,type RuleRow} from './mechanicRows.ts'
import {DetailPicker,GraphDetails} from './GraphDetails.tsx'
import {GraphGuide} from './GraphGuide.tsx'
import './dependencyGraph.css'

type Entry={view:View;camera?:Camera;pick?:string;key:number}
const modes=[['focus','聚焦视图',ScanSearch],['overview','全局视图',Network],['path','路径追踪',Route]] as const
const tones:Record<string,string>={'原文':'explicit','推断':'inferred','未决':'open','待复核':'review'}
function Depth({label,value,change}:{label:string;value:number;change:(v:number)=>void}){
  return <label>{label}<select aria-label={label+'层数'} value={value} onChange={e=>change(Number(e.target.value))}>
    {[0,1,2,3,4,5,Infinity].map(n=><option key={n} value={n}>{n===Infinity?'全部':n+' 层'}</option>)}
  </select></label>
}

export function DependencyGraph({report,active,start,related}:{report:MechanicReport;active:boolean;start?:string;related?:(id:string)=>void}){
  const rows=useMemo(()=>ruleRows(report),[report])
  const index=useMemo(()=>indexGraph(rows),[rows])
  const initial=(start&&index.items.get(start))||index.roots[0]||[...index.items.values()].find(r=>index.down.get(r.id)?.length)||index.items.values().next().value
  const history=useRef<Entry[]>([{key:0,view:{mode:'focus',focus:initial?.id||'',end:'',grouped:false,up:2,down:2}}])
  const serial=useRef(0)
  const [cursor,setCursor]=useState(0),[full,maximize]=useState(false)
  const [guide,showGuide]=useState(false)
  const guideButton=useRef<HTMLButtonElement>(null)
  const entry=history.current[cursor],view=entry.view
  const [picked,select]=useState<string|undefined>(start?'n:'+start:undefined)
  const graph=useMemo(()=>projectGraph(index,view),[index,view])
  const focusRow=index.items.get(view.focus)
  const focusId=view.mode==='overview'||!focusRow?undefined:view.grouped?'g:'+focusRow.group:'n:'+focusRow.id
  function resume(){
    showGuide(false)
    guideButton.current?.focus()
  }
  function inspect(id?:string){entry.pick=id;select(id)}
  function move(n:number){setCursor(n);select(history.current[n].pick)}
  function change(patch:Partial<View>){
    const next={...view,...patch}
    if(JSON.stringify(next)===JSON.stringify(view))return
    history.current.splice(cursor+1,Infinity,{key:++serial.current,view:next})
    move(cursor+1)
  }
  function focus(id:string){change({mode:'focus',focus:id,grouped:false,group:undefined})}
  function openGroup(id:string){change({mode:'overview',group:id,grouped:false})}
  function drill(id:string){
    const row=graph.vertices.find(v=>v.id===id)?.members[0]
    if(row)view.grouped?openGroup(row.group):focus(row.id)
  }
  function trace(id:string,end:boolean){
    change({mode:'path',group:undefined,grouped:false,...(end?{end:id}:{focus:id,end:''})})
  }
  function missing(group:string){return rows.filter(r=>!r.id&&r.group===group)}
  function card(v:Vertex<RuleRow>){
    const row=v.members[0]
    if(view.grouped){
      const gaps=missing(row.group).length
      return {heading:v.members.length+' 条明细 · '+v.internal.length+' 条内部依赖',label:row.title,
        tone:'group',hint:row.title+' · 双击查看机制内明细',
        caption:'↑ '+v.incoming+'  ↓ '+v.outgoing+(gaps?'   ·   '+gaps+' 项未提取':'')}
    }
    const label=report.quantities?.find(q=>q.id===row.quantity)?.label||row.refs[0]?.excerpt||row.notes||row.id
    return {heading:'#'+row.seq+' · '+row.title,label,tone:tones[row.status]||'inactive',
      caption:row.type+'   ·   ↑ '+index.up.get(row.id)!.length+'  ↓ '+index.down.get(row.id)!.length,
      hint:row.id+'\n'+label.slice(0,100)}
  }
  if(!initial)return <p>本版还没有提取到可查看的明细。</p>
  const path=view.mode==='path',overview=view.mode==='overview'
  const groupTitle=view.group&&report.mechanisms.find(m=>m.id===view.group)?.title
  const msg=!view.end?'选择终点后查看两条明细之间的依赖路径。':view.end===view.focus?
    '请选取不同的起点和终点。':'从起点到终点没有有向依赖路径。可交换起点和终点。'
  const node=graph.vertices.find(n=>n.id===picked),link=graph.relations.find(e=>e.id===picked)
  return <div className="mg" data-full={full} onKeyDown={e=>{
    if(e.key==='Escape'&&guide&&!e.defaultPrevented){e.preventDefault();resume();return}
    if(e.key==='Escape'&&full&&!e.defaultPrevented){e.preventDefault();maximize(false)}
  }}>
    <div className="mg-tools">
      <div className="mg-modes">{modes.map(([id,label,Icon])=>
        <button type="button" key={id} aria-pressed={!guide&&view.mode===id}
          onClick={()=>{
            showGuide(false)
            if(!guide||id!==view.mode)change({mode:id,grouped:id==='overview',group:undefined})
          }}><Icon/>{label}</button>)}
        <button type="button" ref={guideButton} aria-pressed={guide} onClick={()=>showGuide(!guide)}>
          <BookOpen/>使用说明和实例</button>
      </div>
      <div className="mg-actions">
        {related&&!guide&&!overview&&focusRow&&<button type="button" onClick={()=>{
          maximize(false);related(focusRow.group)
        }}>聚焦机制的 Capability</button>}
        {guide?<button type="button" onClick={resume}><ArrowLeft/>返回{modes.find(([id])=>id===view.mode)?.[1]}</button>:<>
          <button type="button" aria-label="后退" data-hint="后退" disabled={!cursor} onClick={()=>move(cursor-1)}><ArrowLeft/></button>
          <button type="button" aria-label="前进" data-hint="前进" disabled={cursor===history.current.length-1} onClick={()=>move(cursor+1)}><ArrowRight/></button>
        </>}
        <button type="button" aria-label={full?'退出全屏':'全屏查看'} data-hint={full?'退出全屏':'全屏查看'}
          onClick={()=>maximize(!full)}>{full?<Minimize/>:<Expand/>}</button>
      </div>
    </div>
    <div className="mg-pages">
      <div className="mg-visual" inert={guide} aria-hidden={guide}>
        <div className="mg-tools mg-filters">
          {!overview&&!path&&index.roots.length>0&&<label>源头明细
            <select aria-label="源头明细" value={index.roots.some(n=>n.id===view.focus)?view.focus:''}
              onChange={e=>focus(e.target.value)}>
              {!index.roots.some(n=>n.id===view.focus)&&<option value="" disabled>选择源头</option>}
              {index.roots.map(r=><option key={r.id} value={r.id}>#{r.seq} · {r.title} · {r.id}</option>)}
            </select>
          </label>}
          <DetailPicker index={index} value={overview?'':view.focus} label={path?'起点':'搜索明细'}
            choose={id=>path?change({focus:id}):focus(id)}/>
          {path&&<>
            <button type="button" disabled={!view.end} aria-label="交换起点和终点" data-hint="交换起点和终点"
              onClick={()=>change({focus:view.end,end:view.focus})}>⇄</button>
            <DetailPicker index={index} value={view.end} label="终点" choose={id=>change({end:id})}/>
            {index.links.some(e=>e.cycle)&&<label><input type="checkbox" checked={!!view.feedback}
              onChange={e=>change({feedback:e.target.checked})}/>包含反馈循环</label>}
          </>}
          {!path&&!overview&&<>
            <Depth label="上游" value={view.up} change={up=>change({up})}/>
            <Depth label="下游" value={view.down} change={down=>change({down})}/>
          </>}
          {groupTitle?<button type="button" onClick={()=>change({group:undefined,grouped:true})}>{groupTitle} · 返回全部机制</button>:
            !path&&<label className="mg-group"><input type="checkbox" checked={view.grouped}
              onChange={e=>change({grouped:e.target.checked})}/>按机制分组</label>}
        </div>
        {graph.limited&&<div role="status" className="mg-cycle">循环分支过多，当前只展示最短路径。勾选「包含反馈循环」可查看完整关联。</div>}
        <div className="mg-stage">
          {active&&(graph.count?<GraphCanvas key={entry.key} graph={graph} center={focusId} selected={picked}
            card={card} camera={entry.camera} remember={v=>{entry.camera=v}} inspect={inspect} focus={drill}/>:
            <div className="mg-empty">{path?msg:'当前范围没有明细。'}</div>)}
          {(node||link)&&<GraphDetails key={picked} {...{node,link,index,focus,openGroup,trace}} grouped={view.grouped}
            gaps={node?missing(node.members[0].group):[]} close={()=>inspect()}/>}
        </div>
        <div className="mg-caption">
          <span>{view.grouped&&graph.vertices.length+' 个机制 · '}{graph.count} 条明细 · {graph.relations.length} 条连线</span>
          <span>上游 → 下游 · 滚轮缩放 · 双击节点{view.grouped?'查看机制':'聚焦'} · 点击连线查看依据</span>
          {graph.relations.some(e=>!e.cycle&&e.pairs.every(p=>p.implicit))&&<span>青色点线表示参数依赖</span>}
          {graph.relations.some(e=>e.cycle)&&<span className="mg-cycle">橙色虚线表示循环依赖</span>}
        </div>
      </div>
      {guide&&<GraphGuide/>}
    </div>
  </div>
}
