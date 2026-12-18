import {InheritedMaterials} from './ReviewMaterials.tsx'
import {Identifier} from './Identifier.tsx'
// AD-7/11/12, ADR-0031/32/35. An explicit action is the only writer.
import {useState} from 'react'
import {refused} from './useDeliveryReadback.ts'
import type {DeliveryView} from './Delivery.tsx'
import type {Catalog} from './artifacts.ts'

type Member={version_id:string;filename:string;sha256:string}
type Target={label:string;item_id:string}
type Decision={decision:string;item:Target;target?:Target;reason:string;owner?:string;next_verification?:string}
type Comparison={unknown:string[];differences:{section:string;before:string;after:string;removed?:string[];added?:string[]}[]}
type Receipt={status:string;snapshot_id:string;reason?:string;creator:string;confirmed_utc:string;decision:string
  root_id:string;revision:number;combination_id:string;review_id:string;members:Member[];members_sha256:string
  confirmation_id:string;operation_id:string;evidence_sha256:string}
type Generated={status:string;confirmation_id:string;snapshot_id:string;root_id:string;sha256:string;operation_id:string;generated_utc:string}
export type Owner={exports:Generated[];can_export:boolean;export_reason?:string;history:Receipt[];current?:Receipt;can_confirm:boolean;reason?:string;signer_id?:string;seen?:string
  members?:Member[];decisions?:Decision[];preflight_comparison?:Comparison;signature_comparison?:Comparison
  changes?:string[];since_preflight?:string[];sections?:Record<string,string>}
export type Confirmation={route:'confirm';body:{generation:number;combination_id:string;review_id:string;
  seen:string;confirmed:true}}
const labels:Record<string,string>={root:'设计稿',source:'来源',members:'成员版本',choices:'选材',narrative:'叙事决定',
  decisions:'退回或延期',evidence:'核验与规则'}
const changes=(keys?:string[])=>keys?.map(k=>labels[k]||k).join('、')
const short=(value:string)=>value.slice(0,12)

const confirmationKey=(workspace:string,project:string)=>'local01.h1.'+workspace+'.'+project
export function pendingConfirmation(workspace:string,project?:string){
  return project&&sessionStorage.getItem(confirmationKey(workspace,project))
}

export async function submitConfirmation(api:Catalog, view:DeliveryView, command:Confirmation, operation:string){
  const key=confirmationKey(view.workspace_id,view.project_id)
  if(sessionStorage.getItem(key))throw new Error()
  sessionStorage.setItem(key,operation)
  try{
    const result=await api('confirm',{...command.body,operation_id:operation})
    if(result.status!=='confirmed'||result.combination_id!==command.body.combination_id||
        result.creator!==view.owner?.signer_id||!result.snapshot_id)throw new Error()
    sessionStorage.removeItem(key)
  }catch(error){
    // Only an explicit refusal proves that this operation did not commit.
    if(refused(error)&&sessionStorage.getItem(key)===operation)sessionStorage.removeItem(key)
    throw error
  }
}

export async function recoverConfirmation(api:Catalog, view:DeliveryView){
  const key=confirmationKey(view.workspace_id,view.project_id)
  const operation=sessionStorage.getItem(key)
  if(!operation)return ''
  const result=await api('receipt',{operation_id:operation})
  if(result.operation_id!==operation||sessionStorage.getItem(key)!==operation)throw new Error()
  if(result.status==='not_registered'&&result.receipt==null){
    sessionStorage.removeItem(key)
    return view.owner?.current?'原操作未登记。当前组合已有签认，请核对签认历史。':
      '未查到本次签认记录。请核对当前版本后重新签认，系统不会自动重发。'
  }
  const receipt=result.receipt
  if(result.status!=='confirmed'||receipt?.status!=='confirmed'||receipt.decision!=='H1'||
      !view.owner?.history.some(r=>r.status==='confirmed'&&r.snapshot_id===receipt.snapshot_id&&
        r.confirmation_id===receipt.confirmation_id&&r.members_sha256===receipt.members_sha256))throw new Error()
  sessionStorage.removeItem(key)
  return '已找回原签认回执 · '+short(receipt.snapshot_id)
}

type Reader=(item:Member)=>Promise<string>

function Original({item,read}:{item:Member;read:Reader}){
  const [text,set]=useState(''),[loading,wait]=useState(false),[failed,fail]=useState(false)
  async function load(){
    wait(true)
    fail(false)
    try{set(await read(item))}catch{fail(true)}finally{wait(false)}
  }
  return <details data-original={item.version_id} onToggle={event=>{
    if(event.currentTarget.open&&!loading&&!text)void load()
  }}>
    <summary>查看原文 · {item.filename}</summary>
    {failed?<p role="alert">原文暂时无法核实，请刷新并重新核对所选版本。</p>:
      text?<pre>{text}</pre>:<small>正在读取原文…</small>}
  </details>
}

function Members({items,read}:{items:Member[];read?:Reader}){
  return <details><summary>核对 {items.length} 份原件及 SHA-256</summary>
    {items.map(m=><div key={m.version_id}><p>{m.filename}<small>版本 {m.version_id}</small><small>校验 {m.sha256}</small></p>
      {read&&<Original item={m} read={read}/>}</div>)}
  </details>
}

function Differences({title,data}:{title:string;data?:Comparison}){
  if(!data)return null
  return <>
    {!!data.unknown.length&&<p>{title} · 暂无法比较{changes(data.unknown)}。请补齐证据后重新核对。</p>}
    {data.differences.map(d=><div key={d.section} data-difference={d.section}>
      <b>{title} · {labels[d.section]}</b>
      <small>旧版本 · {d.removed?.join('、')||(!d.added?.length?d.before:'未选入')}</small>
      <small>新版本 · {d.added?.join('、')||(!d.removed?.length?d.after:'已移除')}</small>
      {(!!d.added?.length||!!d.removed?.length)&&<details><summary>核对前后摘要</summary>
        <small>原摘要 · {d.before}</small><small>现摘要 · {d.after}</small>
      </details>}
    </div>)}
  </>
}

function Decisions({items}:{items?:Decision[]}){
  return items?.map(d=><article key={d.item.item_id} className="delivery-file" data-decision={d.decision}>
    <b>{d.decision==='defer'?'延期':'退回'} · {d.item.label}</b>
    {d.target&&<small>适用对象 · {d.target.label} · {d.target.item_id}</small>}
    <small>事项编号 · {d.item.item_id}</small>
    <p>原因 · {d.reason}</p>
    {d.owner&&<p>责任人 · {d.owner}</p>}
    {d.next_verification&&<p>下一步核验 · {d.next_verification}</p>}
  </article>)
}

export function DeliveryOwner({exporting,catalog,view,locked,confirm,open,download,downloadHistory,feedback}:{exporting?:boolean;catalog:()=>Catalog;view:DeliveryView;locked:boolean;
    download:()=>void;feedback:string;
    confirm:(command:Confirmation)=>void;open?:(key:string)=>void;downloadHistory?:(receipt:Receipt)=>void}){
  const [agreed,agree]=useState(false)
  const state=view.owner,review=view.preflight?.review_id
  const [unavailable,mark]=useState<string[]>([])
  if(!state)return null
  const can=state.can_confirm&&!!state.seen&&!!review&&!!view.combination_id&&!state.current
  const read:Reader=async item=>{
    try{return await fetchOriginal(item)}
    catch(error){
      agree(false)
      mark(old=>[...new Set([...old,item.version_id])])
      throw error
    }
  }
  const fetchOriginal=async(item:Member)=>{
    const seen=state.seen!
    const doc=await catalog()('tree',{seen,version_id:item.version_id,sha256:item.sha256})
    if(doc.seen!==seen||doc.version_id!==item.version_id||doc.sha256!==item.sha256||
        doc.filename!==item.filename||!doc.markdown.trim())throw new Error()
    mark(old=>old.filter(id=>id!==item.version_id))
    return doc.markdown
  }
  const before=changes(state.since_preflight),previous=changes(state.changes)
  return <fieldset id="delivery-owner" tabIndex={-1} disabled={locked}>
    <legend>{exporting?"核对签认快照后下载":"创作者签认 H1"}</legend>
    {(!exporting||state.current)&&<InheritedMaterials view={view}/>}
    <Decisions items={state.decisions}/>
    {view.snapshot_id?<p role="status">{state.current?'只读快照 · 输入 @ 仅引用这次冻结的文字原件。':'快照原件无法核实，请返回项目目录。'}</p>:
      !exporting&&view.root_id&&<>
        {before&&<p role="alert">自上次预审变更 · {before}。请核实后手动复审。</p>}
        {previous&&<p>与上次签认不同 · {previous}</p>}
        <Differences title="上次预审对照" data={state.preflight_comparison}/>
        <Differences title="上次签认对照" data={state.signature_comparison}/>
        {state.signer_id?<small>签认将记录当前登录标识 · {state.signer_id}</small>:
          <small>请重新登录或配对，再核对当前版本。</small>}
        {review&&<small><Identifier label="预审依据" value={review}/></small>}
        {!review&&<small>当前组合须先通过交付预审。</small>}
        {state.members&&<Members items={state.members} read={can?read:undefined}/>}
        {state.sections&&<details><summary>所见版本与决定</summary>
          {Object.entries(state.sections).map(([k,v])=><small key={k}>{labels[k]} · {v}</small>)}
        </details>}
        {!state.current&&<>
          {can&&<label><input type="checkbox" disabled={!!unavailable.length} checked={agreed} onChange={e=>agree(e.target.checked)}/>
            我已核对上述原件、决定和预审依据，亲自签认本组合</label>}
          <button type="button" className="primary" disabled={!can||!agreed||!!unavailable.length} onClick={()=>{
            agree(false)
            confirm({route:'confirm',body:{confirmed:true,generation:view.generation,combination_id:view.combination_id!,
              review_id:review!,seen:state.seen!}})
          }}>确认所见版本并签认 H1</button>
        </>}
      </>}
    {state.current&&<p role="status">本组合已签认。导出须另行操作。</p>}
    {state.current&&<div id="delivery-export" tabIndex={-1} className="delivery-file">
      <p>共 {state.current.members.length} 份签认原件。其他修订或未选材料不在此快照中。</p>
      <b>交付包 · 修订 {state.current.revision} <Identifier label="快照" value={state.current.snapshot_id}/></b>
      <button type="button" className="primary" disabled={!state.can_export} onClick={download}>导出此快照并下载</button>
      {!state.can_export&&<small>请重新登录并核对这份签认快照。</small>}
      {feedback&&<p role="status">{feedback}</p>}
    </div>}
    {state.history.map(r=>r.status!=='confirmed'?<p role="alert" key={r.snapshot_id}>快照核验失败 · {r.reason}</p>:
      <article key={r.snapshot_id} data-snapshot={r.snapshot_id} className="delivery-file">
        <b>H1 回执 · 修订 {r.revision} <Identifier label="版本" value={r.root_id}/></b>
        <small>{r.confirmed_utc} · 签认标识 {r.creator}</small>
        <Identifier label="快照" value={r.snapshot_id}/>
        <details><summary>核对回执与原始依据</summary>
          <small>决定 {r.decision} · {r.confirmation_id}</small>
          <small>操作 {r.operation_id}</small>
          <small>组合 {r.combination_id}</small><small>预审 {r.review_id}</small>
          <small>依据 {r.evidence_sha256}</small><small>成员 {r.members_sha256}</small>
          <Members items={r.members}/>
        </details>
        {state.exports?.filter(row=>row.snapshot_id===r.snapshot_id&&row.root_id===r.root_id).map(row=>
          <details key={row.operation_id} data-generated={row.operation_id}>
            <summary>已生成交付包 · {row.generated_utc}</summary>
            <small>操作 {row.operation_id}</small><small>ZIP SHA-256 {row.sha256}</small>
            <small>记录仅表示生成成功，保存结果请查看浏览器下载列表。</small>
          </details>)}
        {downloadHistory&&state.current?.snapshot_id!==r.snapshot_id&&
          <button type="button" onClick={()=>downloadHistory(r)}>导出此历史快照</button>}
        {open&&view.snapshot_id!==r.snapshot_id&&<button type="button" onClick={()=>open(r.snapshot_id)}>打开只读快照</button>}
      </article>)}
  </fieldset>
}
