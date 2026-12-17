// AD-8/10. Traverse only the displayed report, never other projects or versions.
import {useMemo,useRef,useState} from 'react'
import {CornerUpLeft,Link2,ChevronDown,ChevronRight,RotateCcw} from 'lucide-react'
import {dependencyGraph,expandTree,type Branch,type MechanicReport} from './mechanicRows.ts'
import './dependencyTree.css'

export function DependencyTree({report}:{report:MechanicReport}){
  const graph=useMemo(()=>dependencyGraph(report),[report])
  const [selected,select]=useState('')
  const root=graph.roots.find(r=>r.id===selected)||graph.roots[0]
  const [expanded,setExpanded]=useState(new Set<string>())
  const cards=useRef(new Map<string,HTMLElement>())
  if(!root)return <p>当前版本没有既无上游依赖又有下游明细的源头。</p>
  const {tree,total,paths}=expandTree(graph,root.id,expanded)
  function toggle(path:string){
    setExpanded(prev=>{
      const next=new Set(prev)
      if(next.has(path))next.delete(path)
      else next.add(path)
      return next
    })
  }
  function jump(id:string){
    const node=cards.current.get(id)
    node?.focus({preventScroll:true})
    node?.scrollIntoView({block:'center',inline:'nearest'})
  }
  function render(list:Branch[]){
    return <ul>{list.map(({row,path,shared,cycle,children})=>{
      const count=graph.children.get(row.id)?.length||0
      const alternatives=cycle?[]:(paths.get(row.id)||[]).filter(p=>p!==path)
      const format=(p:string)=>'#'+p.replaceAll('/',' → #')
      const hint=['共享明细 · 其他路径',...alternatives.slice(0,3).map(format),
        alternatives.length>3?'展开查看全部 '+alternatives.length+' 条路径':''].filter(Boolean).join('\n')
      return <li key={row.id}>
        <div className="branch-node" data-path={path} tabIndex={-1} ref={node=>{
          if(shared||cycle)return
          if(node)cards.current.set(row.id,node)
          else cards.current.delete(row.id)
        }}>
          <div className="branch-heading">
            <span>#{row.seq} · {row.title} · {row.type}</span>
            {(shared||cycle)&&<button type="button" className="branch-jump" aria-label={'定位首次出现的 '+row.id}
              data-hint={'定位到首次出现的 #'+row.seq} onClick={()=>jump(row.id)}><CornerUpLeft size={16}/></button>}
          </div>
          <strong>{row.id}</strong>
          {alternatives.length>0&&<details className="branch-paths">
            <summary data-hint={hint}><Link2 size={16}/>共享明细</summary>
            <div>其他依赖路径</div>
            {alternatives.map(p=><div key={p}>{format(p)}</div>)}
          </details>}
          {(row.refs.length>0||row.notes)&&<details><summary>查看内容</summary>
            {row.refs.map((ref,i)=><div key={i}>第 {ref.line} 行 · {ref.excerpt}</div>)}
            {row.notes&&<div>{row.notes}</div>}
          </details>}
          {cycle?<div className="branch-cycle"><RotateCcw size={15}/>循环依赖，已停止向下展开</div>:
            shared&&count>0&&<button className="branch-toggle" type="button" aria-expanded={!!children.length}
              onClick={()=>toggle(path)}>
              {children.length?<ChevronDown size={16}/>:<ChevronRight size={16}/>}
              {children.length?'收起':'展开'}下游依赖（{count}）
            </button>}
        </div>
        {children.length>0&&render(children)}
      </li>
    })}</ul>
  }
  return <div className="dependency-view">
    <div className="rule-tools">
      <label>源头明细
        <select value={root.id} onChange={e=>{select(e.target.value);setExpanded(new Set())}}>
          {graph.roots.map(r=><option key={r.id} value={r.id}>#{r.seq} · {r.title} · {r.id}</option>)}
        </select>
      </label>
      <span>共 {graph.roots.length} 个源头 · 当前下游 {total-1} 条明细</span>
    </div>
    <div className="branch-scroll" key={root.id} tabIndex={0} aria-label="从源头到下游的依赖关系">{render(tree)}</div>
  </div>
}
