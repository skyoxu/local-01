// AD-11, ADR-0031/35. The current delivery tree bounds search and selection.
import {useState} from 'react'
import type {DeliveryView} from './Delivery.tsx'
import {Identifier} from './Identifier.tsx'

type Props={
  view:DeliveryView;locked:boolean
  update:(change:{action:'clear'|'select';kind:string;id?:string})=>void
  label:(value:string)=>string;describe:(file:DeliveryView['files'][number])=>string
}

export function ReviewMaterials({view,locked,update,label,describe}:Props){
  const [query,search]=useState('')
  const matches=(value:string)=>value.toLowerCase().includes(query.trim().toLowerCase())
  const selected=new Set(view.members.map(f=>f.version_id))
  const files=view.files.filter(f=>matches(f.filename+' '+f.version_id+' '+f.native_name))
  const actions=(kind:string,options:DeliveryView['options'][string])=>{
    const pin=view.pins[kind]
    if(!options.length&&!pin)return null
    return <div className="delivery-options" key={kind} data-kind={kind}>
      <b>{label(kind)}</b>
      {pin&&<button type="button" disabled={locked} onClick={()=>void update({action:'clear',kind})}>
        取消选择{label(kind)}</button>}
      {options.filter(item=>matches([label(kind),item.id,...item.ids||[],...item.files?.map(f=>f.version_id+describe(f)+f.native_name)||[]].join(' ')))
        .map(item=><div key={item.id}><button type="button" data-option={item.id} aria-pressed={pin?.id===item.id}
          disabled={locked||pin?.id===item.id} onClick={()=>void update({action:'select',kind,id:item.id})}>
          {pin?.id===item.id?'已选':'选择'} · 候选 {options.indexOf(item)+1} {item.relation_id?'已核实复用':''}
          {item.files?.map(file=><small key={file.version_id}>{file.filename}</small>)}
          {item.ids&&<small>{item.ids.join('、')}</small>}
        </button>
        <Identifier label="版本" value={item.id}/><Identifier label="任务" value={item.task_id}/>
        </div>)}
    </div>
  }
  if(!view.root_id)return null
  return <>
    <div className="ls-review-search">
      <h3>{view.root?.filename||'原稿已失效'} <Identifier label="版本" value={view.root_id}/></h3>
      <label>搜索本树<input type="search" value={query} onChange={e=>search(e.target.value)} placeholder="文件名、类型或版本"/></label>
    </div>
    <div className="ls-review-columns">
      <div>
        <h3>本版关联文件</h3>
        {files.map(f=>
          <div key={f.version_id} data-file={f.version_id} className="delivery-file">
            {selected.has(f.version_id)?'已采用':'候选'} · {f.filename}
            <small>{f.native_name} · 修订 {f.revision} <Identifier label="版本" value={f.version_id}/><Identifier label="组号" value={f.group_id}/></small>
          </div>)}
        {!files.length&&
          <p role="status">{query?'没有匹配的文件。':'暂无关联文件。'}</p>}
      </div>
      <div>
        <h3>调整选材</h3>
        <p>选择后立即更新本次组合。回到「交付预审」核对结果。</p>
        {Object.entries(view.options).map(([k,v])=>actions(k,v))}
      </div>
    </div>
  </>
}
