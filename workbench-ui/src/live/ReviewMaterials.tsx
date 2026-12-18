// AD-11, ADR-0031/35. The current delivery tree bounds search and selection.
import {useState} from 'react'
import type {DeliveryView} from './Delivery.tsx'
import {Identifier} from './Identifier.tsx'

type Props={
  view:DeliveryView;locked:boolean
  update:(change:{action:'clear'|'select';kind:string;id?:string})=>void
  label:(value:string)=>string;describe:(file:DeliveryView['files'][number])=>string
}

const checks:Record<string,string>={B1:'初始操作不可用',B2:'循环无法退出',B3:'规则冲突',B4:'必要目标不可达',
  mechanic_prerequisite_pending:'前置规则仍待确认',mechanic_evidence_required:'缺少机制原文依据',
  B5:'无后续操作',B6:'必要资源不足',core_action_missing:'核心操作或结果缺失'}
export function ExtractionNotice({view}:{view:DeliveryView}){
  const auto=view.mechanics_auto&&view.pins.mechanics
  if(!auto&&!view.conflicts?.length)return null
  return <div role="status">
    {auto&&<div data-mechanics-auto="">
      <strong>已自动采用本版唯一可用的机制提取结果</strong>
      {auto.ids&&<span> · {auto.ids.length} 个机制</span>}
      <Identifier label="版本" value={auto.id}/>
    </div>}
    {!!view.conflicts?.length&&<details data-extraction-conflict="">
      <summary>已排除 {view.conflicts.length} 份受阻结果，查看原因</summary>
      {view.conflicts.map(row=><div key={row.id}>
        {[...new Set(row.codes.map(c=>checks[c]||'机制依据不足'))].join('、')}
        <Identifier label="版本" value={row.id}/></div>)}
    </details>}
  </div>
}

// ADR-0052. Show the origin separately from the current GDD and its review.
export function InheritedMaterials({view}:{view:DeliveryView}){
  const groups=Object.values(view.pins??{}).filter(pin=>pin.inheritance)
  if(!groups.length)return null
  const reviewed=!!view.owner?.current||view.preflight?.status==='passed'
  return <div data-inherited-materials="" className="delivery-file">
    <strong>沿用同一工作稿的早期成果</strong>
    <p>{reviewed?'以下材料已随本次 GDD 完成预审。':'本次预审将核对以下材料与当前 GDD 是否一致。'}</p>
    {groups.map(pin=>{
      const source=pin.inheritance!
      const original=source.members.find(m=>m.version_id===source.origin)
      return <div key={pin.id} data-inherited-group={pin.id}>
        {pin.files?.map(f=>f.filename).join('、')}
        <small>来源 · {original?.filename} <Identifier label="来源修订" value={source.origin}/></small>
      </div>
    })}
  </div>
}

export function DeliveryScope({view}:{view:DeliveryView}){
  const pairs=view.options?.ux?.length||0
  return <><p className="ls-delivery-scope">已选 {view.members.length} 份材料，签认后仅导出所选原件、引用附件与本次核验资料。
    {view.pins.ux?'已包含视觉设计与交互体验。':pairs?
      '另有 '+pairs+' 组视觉与交互文件未选入，可在「关联材料」中选择。':
      '本次未选入独立的视觉与交互文件。'}</p><InheritedMaterials view={view}/></>
}

export function ReviewMaterials({view,locked,update,label,describe}:Props){
  const [query,search]=useState('')
  const matches=(value:string)=>value.toLowerCase().includes(query.trim().toLowerCase())
  const selected=new Set(view.members.map(f=>f.version_id))
  const files=view.files.filter(f=>matches(f.filename+' '+f.version_id+' '+f.native_name))
  const actions=(kind:string,options:DeliveryView['options'][string])=>{
    const pin=view.pins[kind]
    const confirm=kind==='mechanics'&&view.gaps.some(g=>g.actual==='conflicting_extractions')
    if(!options.length&&!pin)return null
    return <div className="delivery-options" key={kind} data-kind={kind}>
      <b>{label(kind)}</b>
      {kind==='mechanics'&&<ExtractionNotice view={view}/>}
      {pin&&<button type="button" disabled={locked} onClick={()=>void update({action:'clear',kind})}>
        取消选择{label(kind)}</button>}
      {options.filter(item=>matches([label(kind),item.id,...item.ids||[],...item.files?.map(f=>f.version_id+describe(f)+f.native_name)||[]].join(' ')))
        .map(item=><div key={item.id}><button type="button" data-option={item.id} aria-pressed={!confirm&&pin?.id===item.id}
          disabled={locked||(!confirm&&pin?.id===item.id)} onClick={()=>void update({action:'select',kind,id:item.id})}>
          {confirm?'确认采用':pin?.id===item.id?'已选':'选择'} · 候选 {options.indexOf(item)+1} {item.relation_id?'已核实复用':''}
          {item.inheritance&&<small>同一工作稿 · 早期修订</small>}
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
