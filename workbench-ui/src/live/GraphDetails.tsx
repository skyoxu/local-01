// AD-8/10, ADR-0032. Show stored evidence only, including on a cross-group link.
import {useId,useState} from 'react'
import {Search,X} from 'lucide-react'
import type {Index,Link,Relation,Vertex} from '../graph/model.ts'
import {matchesRule,type RuleRow} from './mechanicRows.ts'

type Source=Index<RuleRow>
export function DetailPicker({index,value,choose,label}:{index:Source;value:string;choose:(id:string)=>void;label:string}){
  const [text,set]=useState(''),[open,show]=useState(false),[cursor,point]=useState(0)
  const list=useId()
  const selected=index.items.get(value)
  const options=[...index.items.values()].filter(r=>matchesRule(r,text)||('#'+r.seq)===text)
  function pick(id:string){choose(id);set('');point(0);show(false)}
  return <div className="mg-picker" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget)){show(false);set('');point(0)}}}>
    <Search aria-hidden="true"/>
    <input aria-label={label} role="combobox" autoComplete="off" aria-expanded={open} aria-controls={list}
      aria-activedescendant={open&&options[cursor]?list+'-'+cursor:undefined}
      placeholder={selected?label+' · #'+selected.seq+' '+selected.id:label}
      value={text} onFocus={()=>show(true)} onClick={()=>show(true)} onChange={e=>{set(e.target.value);show(true);point(0)}}
      onKeyDown={e=>{
        if(e.nativeEvent.isComposing)return
        if(e.key==='Escape'&&open){e.preventDefault();show(false);set('');point(0)}
        if(e.key==='Enter'&&open&&options[cursor]){e.preventDefault();pick(options[cursor].id)}
        if(e.key==='ArrowUp'||e.key==='ArrowDown'){
          e.preventDefault();show(true)
          const i=Math.max(0,Math.min(options.length-1,cursor+(e.key==='ArrowUp'?-1:1)))
          point(i);document.getElementById(list+'-'+i)?.scrollIntoView({block:'nearest'})
        }
      }}/>
    {open&&<div id={list} role="listbox" aria-label={label+'结果'}>
      {!options.length&&<div>没有匹配的明细</div>}
      {options.map((r,i)=><button key={r.id} id={list+'-'+i} type="button" role="option" aria-selected={i===cursor}
        onMouseDown={e=>e.preventDefault()} onClick={()=>pick(r.id)}>
        <strong>#{r.seq} · {r.title} · {r.type}</strong>{r.id}
      </button>)}
    </div>}
  </div>
}

function Sources({row}:{row:RuleRow}){
  return <>
    <b>#{row.seq} · {row.title} · {row.type}</b>
    <div className="mg-id">{row.id}</div>
    {row.refs.map((ref,i)=><p key={i}><span>{ref.name&&ref.name!=='gdd.md'?ref.name+' · ':''}第 {ref.line} 行</span>
      {ref.excerpt}</p>)}
    {row.notes&&<p>{row.notes}</p>}
  </>
}

type Props={index:Source;node?:Vertex<RuleRow>;link?:Relation;grouped:boolean;gaps:RuleRow[]
  focus:(id:string)=>void;openGroup:(group:string)=>void;trace:(id:string,end:boolean)=>void;close:()=>void}
export function GraphDetails({index,node,link,grouped,focus,openGroup,trace,gaps,close}:Props){
  const row=node?.members[0]
  function button(r:RuleRow){
    return <button type="button" key={r.id} className="mg-related" onClick={()=>focus(r.id)}>#{r.seq} · {r.id}</button>
  }
  function evidence(pair:Link,i:number){
    const a=index.items.get(pair.from)!,b=index.items.get(pair.to)!
    return <details key={i} open={i===0}>
      <summary>#{a.seq} → #{b.seq}{pair.implicit?' · 参数依赖':''}{pair.cycle?' · 循环依赖':''}</summary>
      {pair.implicit&&<p>参数依赖 · {a.quantity&&b.quantity?a.quantity:"参数待复核"}。修改上游定义会影响下游明细。</p>}
      <Sources row={a}/><button type="button" onClick={()=>focus(a.id)}>聚焦上游</button>
      <hr/><Sources row={b}/><button type="button" onClick={()=>focus(b.id)}>聚焦下游</button>
    </details>
  }
  return <div className="mg-detail" role="region" aria-label="关系详情">
    <div className="mg-tools"><strong>{link?'依赖依据':grouped?'机制详情':'明细详情'}</strong>
      <button type="button" aria-label="关闭详情" onClick={close}><X/></button></div>
    {link&&<>
      <p>连线从上游指向下游。以下列出各条依赖及两端的依据。</p>
      {link.pairs.map(evidence)}
    </>}
    {node&&row&&(grouped?<><b>{row.title}</b>
      <p>{node.members.length} 条明细 · {node.internal.length} 条内部依赖</p>
      <button type="button" onClick={()=>openGroup(row.group)}>查看机制内明细</button>
      {node.members.map(button)}
      {gaps.length>0&&<div className="mg-gaps">未提取到信息 · {gaps.map(g=>g.type.split(' · ')[0]).join('、')}</div>}
      {node.internal.length>0&&<><h4>内部依赖</h4>{node.internal.map(evidence)}</>}
    </>:<>
      <Sources row={row}/>
      <div className="mg-tools">
        <button type="button" onClick={()=>focus(row.id)}>聚焦</button>
        <button type="button" onClick={()=>trace(row.id,false)}>设为起点</button>
        <button type="button" onClick={()=>trace(row.id,true)}>设为终点</button>
      </div>
      {(['up','down'] as const).map(key=>{
        const ids=index[key].get(row.id)!
        return <div key={key}><h4>{key==='up'?'直接上游':'直接下游'} · {ids.length}</h4>
          {ids.map(id=>button(index.items.get(id)!))}</div>
      })}
      {row.dependencies.filter(id=>!index.items.has(id)).map(id=><p key={id}>本版未找到上游 · {id}</p>)}
    </>)}
  </div>
}
