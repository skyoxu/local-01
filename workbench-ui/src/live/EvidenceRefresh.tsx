// ADR-0032/36/45. Follow the receipt, then the exact focus task and its dependent review.
import {createContext,useLayoutEffect,useState} from 'react'
import type {Snapshot} from './Evidence.tsx'
import type {SummaryTips} from './SummaryTips.tsx'
import {current} from './navigation.ts'

type Kind='focus'|'check'
type Result={error?:string;receipt_id?:string;task_id?:string;readOnly?:boolean}
type Request={kind:Kind;project_id:string;source_id:string;result?:Result}
type Begin=(kind:Kind,source:Pick<Request,'project_id'|'source_id'>)=>(result:Result,observed?:Snapshot,before?:Snapshot)=>void
type LocalRun={project:string;source:string;receipt:string;time:string;unchanged:boolean}
export const EvidenceRefresh=createContext<{kind?:Kind;last?:LocalRun}>({})

// ADR-0032. Only an explicit, successful observation of this receipt attests to a local recheck.
function checked(run:Request,observed?:Snapshot,before?:Snapshot):LocalRun|undefined{
  const receipt=observed?.history?.[0]?.result_id
  if(!receipt||observed?.source_status!=='current'||observed.project_id!==run.project_id||
     observed.source?.id!==run.source_id||!['G1','G2','G3','G4'].every(k=>observed.layers?.[k]?.status))return
  return {project:run.project_id,source:run.source_id,receipt,time:new Date().toLocaleTimeString('zh-CN',{hour12:false}),
    unchanged:before?.source?.id===run.source_id&&JSON.stringify(before.layers)===JSON.stringify(observed.layers)}
}

function completion(kind:Kind,result:Result,view:Snapshot){
  const failure=(text:string)=>({text,tone:'error' as const})
  const success=(text:string)=>({text,tone:'success' as const})
  const updated='GDD 核验已刷新，请查看本版核验结果。'
  if(result.error)return failure(result.error)
  if(result.readOnly)return kind==='focus'?failure('三问未更新，请核对本版核验状态。'):success(updated)
  if(!result.receipt_id||view.history?.[0]?.result_id!==result.receipt_id)
    return failure('核验回执已变化，请核对本版结果。')
  if(view.layers?.G1?.status!=='pass'&&!result.task_id)return success(updated)
  const focus=view.prototype_focus
  if(!focus||focus.receipt_id!==result.receipt_id||!focus.task_id||result.task_id&&focus.task_id!==result.task_id)
    return failure('未能核对本次三问任务，请查看摘要。')
  if(focus.state==='running')return
  if(focus.state!=='completed')return failure('原型三问未能更新，请查看摘要中的原因。')
  const jobs=view.save_evidence?.jobs??[]
  const active=(state:string)=>state==='pending'||state==='running'
  const review=jobs.find(j=>j.kind==='pillars'&&j.focus_task_id===focus.task_id&&j.state!=='historical')
  if(review?active(review.state):jobs.some(j=>j.kind==='mechanics'&&active(j.state)))return
  if(review?.state!=='completed'||!review.review)return failure('三问已更新，支柱评审未完成。请查看摘要。')
  return success(kind==='focus'?'原型三问与支柱评审已刷新':'GDD 核验、原型三问与支柱评审已刷新')
}

export function useEvidenceRefresh(view:Snapshot|undefined,signal:React.ContextType<typeof SummaryTips>){
  const [request,track]=useState<Request>()
  const [last,record]=useState<LocalRun>()
  useLayoutEffect(()=>{
    const panel=document.getElementById('rule-checks') as HTMLElement & {beginRefresh?:Begin}
    panel.beginRefresh=(kind,{project_id,source_id})=>{
      const item={kind,project_id,source_id}
      track(item)
      if(kind==='check')record(undefined)
      signal('evidence',kind==='focus'?'正在刷新原型三问与支柱评审…':'正在刷新 GDD 核验，复算 G1–G4…','running')
      return (result,observed,before)=>{
        if(kind==='check')record(checked(item,observed,before))
        track(old=>old===item?{...item,result}:old)
      }
    }
    return ()=>{delete panel.beginRefresh}
  },[signal])
  useLayoutEffect(()=>{
    if(!request)return
    if(request.project_id!==current().active||view?.source&&request.source_id!==view.source.id){
      signal('evidence')
      track(undefined)
      return
    }
    if(!request.result)return
    const result=view?.source?completion(request.kind,request.result,view):
      {text:request.result.error||'暂时无法读取刷新结果，请稍后核对。',tone:'error' as const}
    if(!result)return
    signal('evidence',result.text,result.tone)
    track(undefined)
  },[request,view,signal])
  const visible=last&&view?.project_id===last.project&&view.source?.id===last.source&&
    view.history?.[0]?.result_id===last.receipt&&view.source_status==='current'
  return {kind:request?.kind,last:visible?last:undefined}
}
