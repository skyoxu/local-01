// AD-8/10. Traverse only the displayed report, never other projects or versions.
import {useMemo,useRef,useState} from 'react'
import {CornerUpLeft} from 'lucide-react'
import {dependencyGraph,expandTree,type Branch,type MechanicReport} from './mechanicRows.ts'
import './dependencyTree.css'

export function DependencyTree({report}:{report:MechanicReport}){
  const graph=useMemo(()=>dependencyGraph(report),[report])
  const [selected,select]=useState('')
  const root=graph.roots.find(r=>r.id===selected)||graph.roots[0]
  const cards=useRef(new Map<string,HTMLElement>())
  if(!root)return <p>当前版本没有既无上游依赖又有下游明细的源头。</p>
  const {tree,total}=expandTree(graph,root.id)
  function render(list:Branch[]){
    return <ul>{list.map(({row,shared,children})=><li key={row.id}>
      {shared?<button type="button" className="branch-link" onClick={()=>{
        const node=cards.current.get(row.id)
        node?.focus({preventScroll:true})
        node?.scrollIntoView({block:'center',inline:'nearest'})
      }}><CornerUpLeft size={15}/>转到 #{row.seq} · {row.id}</button>:
        <div className="branch-node" tabIndex={-1} ref={node=>{
          if(node)cards.current.set(row.id,node)
          else cards.current.delete(row.id)
        }}>
          <span>#{row.seq} · {row.title} · {row.type}</span>
          <strong>{row.id}</strong>
          {(row.refs.length>0||row.notes)&&<details><summary>查看内容</summary>
            {row.refs.map((ref,i)=><div key={i}>第 {ref.line} 行 · {ref.excerpt}</div>)}
            {row.notes&&<div>{row.notes}</div>}
          </details>}
        </div>}
      {children.length>0&&render(children)}
    </li>)}</ul>
  }
  return <div className="dependency-view">
    <div className="rule-tools">
      <label>源头明细
        <select value={root.id} onChange={e=>select(e.target.value)}>
          {graph.roots.map(r=><option key={r.id} value={r.id}>#{r.seq} · {r.title} · {r.id}</option>)}
        </select>
      </label>
      <span>共 {graph.roots.length} 个源头 · 当前下游 {total-1} 条明细</span>
    </div>
    <div className="branch-scroll" key={root.id} tabIndex={0} aria-label="从源头到下游的依赖关系">{render(tree)}</div>
  </div>
}
