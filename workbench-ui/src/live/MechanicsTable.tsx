// AD-8/10, ADR-0032. Filtering, citations and lookups use the same immutable version.
import {useId,useMemo,useRef,useState} from 'react'
import {ChevronDown,Copy} from 'lucide-react'
import {citation,columns,dependencyLabel,dependencySuffix,matchesRule,rowName,ruleRows,type MechanicReport,type RuleRow} from './mechanicRows.ts'
import {DownloadRules,type VersionInfo} from './DownloadRules.tsx'
import './mechanics.css'

function GroupFilter({groups,chosen,change}:{groups:MechanicReport['mechanisms'];chosen:Set<string>;change:(ids:Set<string>)=>void}){
  const [search,find]=useState('')
  const shown=groups.filter(m=>(m.title+' '+m.id).toLowerCase().includes(search.trim().toLowerCase()))
  return <details className="rule-groups" onBlur={e=>{
    if(!e.currentTarget.contains(e.relatedTarget)&&e.relatedTarget)e.currentTarget.open=false
  }} onKeyDown={e=>{
    if(e.key==='Escape'){e.preventDefault();e.currentTarget.open=false;e.currentTarget.querySelector('summary')?.focus()}
  }}>
    <summary>选择机制 · {chosen.size}/{groups.length} <ChevronDown size={16}/></summary>
    <div>
      <input type="search" aria-label="搜索机制" placeholder="搜索机制名称或 ID" value={search} onChange={e=>find(e.target.value)}/>
      <div className="rule-tools">
        <button type="button" onClick={()=>change(new Set(groups.map(m=>m.id)))}>全选</button>
        <button type="button" onClick={()=>change(new Set())}>清空</button>
        <button type="button" onClick={e=>{e.currentTarget.closest('details')!.open=false}}>完成</button>
      </div>
      {shown.map(m=><label key={m.id}>
        <input type="checkbox" checked={chosen.has(m.id)} onChange={e=>{
          const next=new Set(chosen)
          if(e.target.checked)next.add(m.id)
          else next.delete(m.id)
          change(next)
        }}/>
        <span>{m.title}</span>
      </label>)}
      {!shown.length&&<p>没有匹配的机制</p>}
    </div>
  </details>
}

function DetailName({row}:{row:RuleRow}){
  const [hint,setHint]=useState('')
  if(!row.id)return <strong>{rowName(row)}</strong>
  return <>{row.id} <button type="button" aria-label={'复制 '+row.id} onClick={async()=>{
    try{await navigator.clipboard.writeText(row.id);setHint('已复制')}
    catch{setHint('请选中文字复制')}
    setTimeout(()=>setHint(''),1800)
  }}><Copy size={14}/></button>{hint&&<small role="status">{hint}</small>}</>
}

export function MechanicsTable({report,source,edit}:{report:MechanicReport;source:VersionInfo;edit?:(row:RuleRow)=>void}){
  const rows=useMemo(()=>ruleRows(report),[report])
  const byId=new Map(rows.filter(r=>r.id).map(r=>[r.id,r]))
  const all=()=>new Set(report.mechanisms.map(m=>m.id))
  const [chosen,choose]=useState(all)
  const [status,setStatus]=useState(''),[query,setQuery]=useState('')
  const visible=rows.filter(r=>chosen.has(r.group)&&(!status||r.status===status)&&matchesRule(r,query))
  const groups=new Set(visible.map(r=>r.group))
  const missing=visible.filter(r=>!r.id).length
  const popup=useRef<HTMLDialogElement>(null), label=useId()
  const [peek,show]=useState<{row:RuleRow;index?:number}>()
  function open(row:RuleRow,index?:number){show({row,index});popup.current?.showModal()}
  return <div className="mechanics-browser">
    <div className="rule-tools">
      <GroupFilter groups={report.mechanisms} chosen={chosen} change={choose}/>
      <select aria-label="筛选明细状态" value={status} onChange={e=>setStatus(e.target.value)}>
        <option value="">全部状态</option>
        {[...new Set(rows.map(r=>r.status))].map(s=><option key={s} value={s}>{s==='缺失'?'未提取到信息':s}</option>)}
      </select>
      <input type="search" value={query} aria-label="搜索明细" placeholder="搜索明细、原文、依赖或备注" onChange={e=>setQuery(e.target.value)}/>
      <button type="button" onClick={()=>{choose(all());setStatus('');setQuery('')}}>重置筛选</button>
      <DownloadRules all={rows} visible={visible} report={report} source={source}/>
    </div>
    <div className="rule-count" role="status">
      <span className="ls-mechanism-count">共 {groups.size} 项机制，包含 {visible.length-missing} 条明细。</span>
      另有 {missing} 项未提取到信息
    </div>
    {!!report.comparison?.affected?.length&&<details className="rule-impact"><summary>上一稿受影响的条目</summary>
      {report.comparison.affected.map(a=>a.id+(a.dependency?' ← '+a.dependency:'')).join('、')}</details>}
    <div className="rules-scroll" tabIndex={0}>
      <table aria-label="玩家操作与规则明细">
        <thead><tr>{columns.map(c=><th scope="col" key={c}>{c}</th>)}</tr></thead>
        <tbody>{visible.map((r,i)=><tr key={r.seq} data-fact={r.id||undefined} data-status={r.status}
          tabIndex={edit?0:undefined} aria-haspopup={edit?'dialog':undefined}
          onKeyDown={e=>{if(e.target===e.currentTarget&&e.key==='Enter')edit?.(r)}}
          onClick={e=>{
            if((e.target as Element).closest('button,a,input,select,label,summary')||window.getSelection()?.toString())return
            edit?.(r)
          }}>
          <td>{r.seq}</td>
          <td data-mechanism={visible[i-1]?.group===r.group?undefined:r.group}><span className="rule-title">{r.title}</span></td>
          <td><DetailName row={r}/></td>
          <td><b>{r.type}</b></td>
          <td>{r.refs.map((_,j)=><div key={j}><button type="button" onClick={()=>open(r,j)}>{citation(r,j)}</button></div>)}</td>
          <td>{r.refs.map((_,j)=><div key={j}>{citation(r,j,true)}</div>)}</td>
          <td>{r.dependencies.map(d=><div key={d}>{byId.has(d)?
            <button type="button" onClick={()=>open(byId.get(d)!)}>{d}</button>:d}{dependencySuffix(r,d)&&<small>{dependencySuffix(r,d)}</small>}</div>)}</td>
          <td>{r.notes}</td>
        </tr>)}</tbody>
      </table>
      {!visible.length&&<p>没有符合条件的明细。请调整筛选或重置筛选。</p>}
    </div>
    <dialog onClose={e=>e.stopPropagation()} ref={popup} className="rule-peek" aria-labelledby={label}>
      <h3 id={label}>{peek?.row.title} · {peek?.row.id}</h3>
      {peek&&<>
        <b>#{peek.row.seq} · {peek.row.type}</b>
        {peek.row.refs.map((ref,i)=>(peek.index===undefined||peek.index===i)&&<p key={i}>
          {citation(peek.row,i)} 行 · {ref.line_text||ref.excerpt}</p>)}
        {peek.row.dependencies.length>0&&<p>依赖 · {peek.row.dependencies.map(d=>dependencyLabel(peek.row,d)).join('、')}</p>}
        <p>{peek.row.notes}</p>
      </>}
      <button type="button" onClick={()=>popup.current?.close()}>返回明细</button>
    </dialog>
  </div>
}
