// AD-7/12, ADR-0035. No editor bindings or writes to the operator's selection.
import {useEffect,useRef,useState} from 'react'
import {useDeliveryReadback} from './useDeliveryReadback.ts'
import {DeliveryOwner,pendingConfirmation,submitConfirmation,recoverConfirmation,type Confirmation,type Owner} from './DeliveryOwner.tsx'
import {FindingCard} from './Preflight.tsx'
import {exportFailure,interruptedExport} from './exportFeedback.ts'
import type {Catalog} from './artifacts.ts'
import type {DeliveryView} from './Delivery.tsx'

declare function api<T>(route:string,body?:object):Promise<T>
declare function bindArtifactCatalog(request:typeof api,project:()=>{name:string;id:string}|undefined,
  epoch:()=>number,workspace:()=>string,controls:{thread?:string}):Catalog
declare function saveHandoffZip(document:Document,blob:Blob,id:string):void

type Receipt=Owner['history'][number]
const labels=new Map([['running','预审进行中'],['incomplete','预审未完成'],['conflict','预审存在矛盾'],['passed','预审通过']])

export function ObserverDelivery({name,initial,thread}:{name:string;initial:DeliveryView;thread?:string}){
  const [tree,show]=useState(initial),[busy,wait]=useState(false),[message,note]=useState('')
  const alive=useRef(false),pending=useRef(false)
  const project={name,id:initial.project_id}
  function catalog(){
    return bindArtifactCatalog(api,()=>alive.current?project:undefined,()=>0,()=>initial.workspace_id,{thread})
  }
  const lostExport=useRef<{snapshot:string;operation:string}|undefined>(undefined)
  const unresolved=()=>pendingConfirmation(initial.workspace_id,initial.project_id)
  const readback=useDeliveryReadback(initial,()=>void checkReceipt())
  async function checkReceipt(){
    const lost=lostExport.current
    if(!alive.current||pending.current||(!unresolved()&&!lost))return
    pending.current=true
    wait(true)
    note(lost?'正在核对导出记录…':'正在核对签认结果…')
    try{
      const client=catalog(),latest=await client('tree')
      const text=lost?interruptedExport(latest.owner,lost.snapshot,lost.operation):await recoverConfirmation(client,latest)
      if(alive.current){show(latest);note(text);readback.clear();lostExport.current=undefined}
    }catch{
      if(alive.current){readback.failed(false);note(lost?exportFailure(null):'签认回执仍待核实，请刷新进度。未自动重发。')}
    }finally{pending.current=false;if(alive.current)wait(false)}
  }
  useEffect(()=>{
    alive.current=true
    void checkReceipt()
    return ()=>{alive.current=false}
  },[initial])
  async function act(request:Confirmation|Receipt){
    if(!alive.current||pending.current)return
    pending.current=true
    wait(true)
    note('')
    lostExport.current=undefined
    readback.clear()
    const client=catalog(),operation_id=crypto.randomUUID()
    try{
      if('route' in request){
        await submitConfirmation(client,tree,request,operation_id)
        const latest=await client('tree')
        if(!latest.owner?.history.some(row=>row.operation_id===operation_id&&row.status==='confirmed'))throw new Error()
        if(alive.current){show(latest);note('H1 已签认。导出需要另行操作。')}
      }else{
        const blob=await client('export',{signed:request,generation:tree.generation,operation_id})
        const latest=await client('tree')
        if(latest.generation!==tree.generation||
            !latest.owner?.exports.some(row=>row.operation_id===operation_id&&row.snapshot_id===request.snapshot_id)||
            !latest.owner.history.some(row=>row.snapshot_id===request.snapshot_id&&row.status==='confirmed'))throw new Error()
        if(!alive.current)return
        saveHandoffZip(document,blob,request.confirmation_id)
        show(latest)
        note('已核验交付包。请在浏览器下载列表核对保存结果。')
      }
    }catch(error){
      if(alive.current&&'route' in request&&unresolved())readback.failed(true)
      if(alive.current&&!('route' in request)&&!(error as {exportDenial?:string}|null)?.exportDenial){
        lostExport.current={snapshot:request.snapshot_id,operation:operation_id}
        readback.failed(true)
      }
      if(alive.current)note('route' in request?'未核实签认回执。请刷新进度，核对版本与签认历史。未自动重发。':exportFailure(error))
    }finally{
      pending.current=false
      if(alive.current)wait(false)
    }
  }
  const selected=tree.owner?.current
  return <section className="ls-delivery">
    <p>{selected?'当前版本已签认':tree.eligible?labels.get(tree.preflight?.status||'')||'材料齐全，尚未预审':
        '待核对 '+tree.gaps.length+' 项'}</p>
    <button disabled title="预审由主操作人发起">预审</button>
    {!tree.root_id&&!selected&&<button disabled>签认 H1</button>}
    {!selected&&!tree.owner?.history.some(item=>item.status==='confirmed')&&<button disabled>导出</button>}
    {tree.owner?.can_confirm&&tree.preflight?.findings?.length?
      <details data-observed-review><summary>核对预审依据 · {tree.preflight.findings.length} 项</summary>
        {tree.preflight.findings.map(item=><FindingCard key={item.id} item={item}/>)}
      </details>:null}
    {message&&<p role="status">{message}</p>}
    {tree.owner&&(tree.root_id||tree.owner.history.length>0||tree.snapshot_id)&&
      <DeliveryOwner catalog={catalog} key={tree.owner.seen||tree.snapshot_id||'history'} view={tree} locked={busy||!!unresolved()}
        feedback="" confirm={act} download={()=>{if(selected)void act(selected)}} downloadHistory={act}/>}
  </section>
}
