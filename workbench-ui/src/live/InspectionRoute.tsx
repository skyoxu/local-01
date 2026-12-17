// ADR-0046. Reading a blocked draft must not select delivery materials or start preflight.
import {useEffect,useState} from 'react'
import {Identifier} from './Identifier.tsx'
import {current} from './navigation.ts'
import type {useDelivery} from './Delivery.tsx'
import {ReviewRepair,repairing} from './ReviewRepair.tsx'

type Target={project:string;source:string;version:string}
type Controller=ReturnType<typeof useDelivery>

export function useInspectionRoute(evidence:unknown,note:(s:string)=>void){
  const [target,select]=useState<Target>()
  useEffect(()=>{
    if(!target)return
    const timer=setTimeout(()=>{
      select(undefined)
      note('尚未载入对应版本，请刷新核验记录后再试。')
    },10000)
    return ()=>clearTimeout(timer)
  },[target,note])
  useEffect(()=>{
    if(!target||current().active!==target.project)return
    if(!document.dispatchEvent(new CustomEvent('local01-inspect-version',{cancelable:true,detail:target}))){
      select(undefined)
      note('')
    }
  },[target,evidence,note])
  return (project:string,version:string,source?:string)=>{
    const panel=document.getElementById('rule-checks') as (HTMLElement & {selectSource?:(id:string)=>boolean})|null
    if(current().active!==project||!source)return
    const detail={project,version,source}
    if(!document.dispatchEvent(new CustomEvent('local01-inspect-version',{cancelable:true,detail}))){
      select(undefined)
      note('')
    }else if(panel?.selectSource?.(source)){
      select(detail)
      note('正在读取本版核验…')
    }else note('当前稿的核验记录暂不可用，请刷新选材后再试。')
  }
}

export function InspectionRepair({delivery,version}:{delivery:Controller;version:string}){
  const {view,busy,error,update}=delivery
  if(!view||view.snapshot_id||view.project_id!==current().active)return null
  const locked=busy||!!error||repairing(view)
  if(view.repair?.phase==='reviewed'&&view.repair.root_id===version&&view.root_id!==version)
    return <p role="status">已另存新版并完成预审。请关闭本版核验，在摘要查看新版结果。</p>
  const candidate=!view.root_id&&view.roots.find(f=>f.version_id===version&&f.pending_stage===null&&f.prototype?.state==='blocked')
  return <>
    {error&&<p role="alert">{error}</p>}
    {candidate&&<button type="button" disabled={locked} onClick={()=>void update({action:'prepare',version_id:version})}>
      匹配本版修订材料</button>}
    {view.root_id===version&&view.prototype?.state==='blocked'&&
      <ReviewRepair key={version} view={view} disabled={locked} submit={()=>void update(undefined,
        {route:'preflight',body:{action:'revise',root_id:version,budget:true,interview:'skip'}})}/>}
  </>
}

export function InspectionReselect({delivery,version,dismiss}:{delivery:Controller;version:string;dismiss:()=>void}){
  const [expanded,toggle]=useState(false)
  const {view,busy,error,update}=delivery
  if(!view?.can_reselect_mechanics||view.snapshot_id||view.project_id!==current().active||
     view.root_id!==version||!view.options.mechanics?.length)return null
  async function choose(id:string){
    const next=await update({action:'select',kind:'mechanics',id})
    if(next?.root_id===version&&next.pins.mechanics?.id===id)dismiss()
  }
  return <section className="ls-prototype" data-gate="blocked">
    <div className="ls-rule-issue">
      <strong>原机制依据已失效</strong>
      <button type="button" aria-expanded={expanded} onClick={()=>toggle(!expanded)}>重新选择机制依据</button>
    </div>
    {expanded&&<>
      <p>这里只列出本版可用的提取结果。确认后将改用新依据对应的支柱评审，若尚无评审，仍需补齐。不会自动派工或提交预审。</p>
      {view.options.mechanics.map((item,i)=><div key={item.id}>
        <button type="button" data-replacement={item.id} disabled={busy||!!error||repairing(view)}
          onClick={()=>void choose(item.id)}>确认采用 · 候选 {i+1}</button>
        <Identifier label="版本" value={item.id}/><Identifier label="任务" value={item.task_id}/>
        <p>{item.ids?.join('、')}</p>
      </div>)}
      {error&&<div role="alert">{error} <button type="button" disabled={busy} onClick={()=>void update()}>刷新选材</button></div>}
    </>}
  </section>
}
