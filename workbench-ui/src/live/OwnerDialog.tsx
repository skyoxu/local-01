// ADR-0032/35. Keep the dialog independent of the summary and child panel.
import {useId,useLayoutEffect,useRef,useState} from 'react'
import type {useDelivery} from './Delivery.tsx'
import {DeliveryOwner} from './DeliveryOwner.tsx'
import {InspectionHeader} from './InspectionTabs.tsx'
import {repairing} from './ReviewRepair.tsx'

type Mode='sign'|'export'
export function OwnerDialog({controller:c}:{controller:ReturnType<typeof useDelivery>}){
  const {view,busy,error,update,recovery}=c
  const [mode,set]=useState<Mode>()
  const ref=useRef<HTMLDialogElement>(null)
  const id=useId()
  useLayoutEffect(()=>{
    const flow=document.getElementById('project-flow') as HTMLElement&{openOwner?:(kind:Mode,generation:number)=>void}
    flow.openOwner=(kind,generation)=>{
      if(view&&view.generation===generation)set(kind)
    }
    return ()=>{delete flow.openOwner}
  },[view])
  useLayoutEffect(()=>{
    if(mode&&!ref.current?.open)ref.current?.showModal()
  },[mode])
  if(!mode)return null
  const name=mode==='export'?'导出交付包':'创作者签认（H1）'
  return <dialog ref={ref} className="ls-inspection ls-review-dialog" aria-label={name} onClose={()=>set(undefined)}>
    <InspectionHeader id={id} name="交付操作" labels={[name]} active={0} select={()=>{}} close="关闭交付操作"/>
    <div className="ls-inspection-body ls-delivery" role="tabpanel" id={id+'-panel-0'} aria-labelledby={id+'-tab-0'}>
      <button type="button" disabled={busy} onClick={()=>void update()}>重新读取交付记录</button>
      {error&&<p role="alert">{error}</p>}
      {recovery&&<p role="status">{recovery}</p>}
      {view&&!error&&<DeliveryOwner catalog={c.catalog} key={view.owner?.seen||view.generation}
        exporting={mode==='export'} view={view} locked={busy||repairing(view)}
        feedback={c.feedback.inline} download={()=>void c.download()} confirm={command=>void update(undefined,command)}
        open={snapshot_id=>void update({action:'snapshot',snapshot_id})}/>}
    </div>
  </dialog>
}
