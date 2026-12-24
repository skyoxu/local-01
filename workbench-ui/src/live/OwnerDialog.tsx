// ADR-0032/35. Keep the dialog independent of the summary and child panel.
import {SummaryTips} from './SummaryTips.tsx'
import {useContext,useId,useLayoutEffect,useRef,useState} from 'react'
import type {useDelivery,DeliveryView} from './Delivery.tsx'
import {DeliveryOwner} from './DeliveryOwner.tsx'
import {InspectionHeader} from './InspectionTabs.tsx'
import {repairing} from './ReviewRepair.tsx'

type Mode='sign'|'records'
export function OwnerDialog({controller:c}:{controller:ReturnType<typeof useDelivery>}){
  const {view,busy,error,update,recovery}=c
  const signal=useContext(SummaryTips)
  const [mode,set]=useState<Mode>()
  // A signed snapshot never becomes the active edition or a source for new approvals.
  const [snapshot,show]=useState<DeliveryView>()
  const [issue,fail]=useState('')
  const token=useRef(0)
  async function open(snapshot_id:string){
    const read=++token.current
    fail('')
    try{
      const data=await c.catalog()('tree',{snapshot_id})
      if(data.snapshot_id!==snapshot_id||data.owner?.current?.snapshot_id!==snapshot_id)throw new Error()
      if(token.current===read)show(data)
    }catch{if(token.current===read)fail('无法核实此快照，请重新读取签认记录。')}
  }
  const ref=useRef<HTMLDialogElement>(null)
  const id=useId()
  useLayoutEffect(()=>{
    const flow=document.getElementById('project-flow') as HTMLElement&{openOwner?:(kind:Mode|'export',generation:number)=>void}
    flow.openOwner=(kind,generation)=>{
      if(!view||view.generation!==generation)return signal('action','交付版本已变更，请重新核对。')
      if(kind==='export'){
        void c.download(text=>signal('action',text))
        return
      }
      set(kind)
    }
    return ()=>{delete flow.openOwner}
  },[view,c.download,signal])
  useLayoutEffect(()=>{
    if(mode&&!ref.current?.open)ref.current?.showModal()
  },[mode])
  if(!mode)return null
  const name=mode==='records'?'签认与导出记录':'创作者签认（H1）'
  return <dialog ref={ref} className="ls-inspection ls-review-dialog" aria-label={name} onClose={()=>{token.current++;show(undefined);fail('');set(undefined)}}>
    <InspectionHeader id={id} name="交付操作" labels={[name]} active={0} select={()=>{}} close="关闭交付操作"/>
    <div className="ls-inspection-body ls-delivery" role="tabpanel" id={id+'-panel-0'} aria-labelledby={id+'-tab-0'}>
      <button type="button" disabled={busy} onClick={()=>{token.current++;show(undefined);fail('');void update()}}>重新读取交付记录</button>
      {issue&&<p role="alert">{issue}</p>}
      {error&&<p role="alert">{error}</p>}
      {recovery&&<p role="status">{recovery}</p>}
      {view&&!error&&<DeliveryOwner catalog={c.catalog} key={snapshot?.snapshot_id||view.owner?.seen||view.generation}
        records={mode==='records'} view={snapshot??view} locked={busy||repairing(view)}
        feedback={c.feedback.inline} download={()=>void c.download(fail,snapshot)} confirm={command=>void update(command)}
        open={open}/>}
    </div>
  </dialog>
}
