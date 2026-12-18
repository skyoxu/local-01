// ADR-0032/36/45. Follow the receipt, then the exact focus task and its dependent review.
import {createContext,useCallback,useLayoutEffect,useRef,useState} from 'react'
import type {Snapshot} from './Evidence.tsx'
import type {SummaryTips} from './SummaryTips.tsx'
import {current} from './navigation.ts'

type Kind='focus'|'check'|'mechanics'|'pillars'
type Result={direct?:boolean;error?:string;receipt_id?:string;task_id?:string;readOnly?:boolean}
type Request={kind:Kind;project_id:string;source_id:string;review?:string;result?:Result}
type Begin=(kind:Kind,source:Pick<Request,'project_id'|'source_id'>)=>false|((result:Result,observed?:Snapshot,before?:Snapshot)=>void)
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

type LockPanel=HTMLElement & {beginRefresh?:Begin;evidence?:Snapshot;assessmentBusy?:()=>boolean}
const active=(state?:string)=>state==='pending'||state==='running'
function extracting(view?:Snapshot){
  return view?.active_evidence?.includes('mechanics')||view?.save_evidence?.jobs?.some(j=>j.kind==='mechanics'&&active(j.state))
}
export function refreshing(view?:Snapshot){
  return !!(view?.active_evidence?.length||view?.prototype_focus?.state==='running'||view?.save_evidence?.jobs?.some(j=>active(j.state)))
}
function matches(item:Request,view?:Snapshot){
  return item.project_id===current().active&&item.project_id===view?.project_id&&item.source_id===view.source?.id
}
const extractionText=(view?:Snapshot)=>{
  const jobs=view?.save_evidence?.jobs
  const job=jobs?.find(j=>j.kind==='mechanics')
  if(job?.state==='pending'){
    if(view?.prototype_focus?.state==='running'||view?.active_evidence?.includes('focus'))
      return '正在自动刷新原型三问，随后提取机制…'
    if(jobs?.some(j=>j.kind==='layers'&&active(j.state)))return '正在核验 GDD，随后将处理三问与机制提取…'
  }
  return job?.correction&&active(job.state)?'正在修正机制提取结果 · '+job.correction+' / '+job.correction_limit+'…':'正在提取并核对机制…'
}

export function useEvidenceRefresh(view:Snapshot|undefined,signal:React.ContextType<typeof SummaryTips>){
  const [request,track]=useState<Request>()
  const lock=useRef<Request|undefined>(undefined)
  const [last,record]=useState<LocalRun>()
  const lastSignal=useRef<{text:string;signal:typeof signal}|undefined>(undefined)
  const show=useCallback((text:string,tone:'running'|'success'|'error'='running')=>{
    if(tone==='running'&&lastSignal.current?.signal===signal&&lastSignal.current.text===text)return
    lastSignal.current=tone==='running'?{text,signal}:undefined
    signal('evidence',text||undefined,tone)
  },[signal])
  useLayoutEffect(()=>{
    const panel=document.getElementById('rule-checks') as LockPanel
    panel.assessmentBusy=()=>!!(lock.current&&matches(lock.current,panel.evidence))||refreshing(panel.evidence)
    panel.beginRefresh=(kind,{project_id,source_id})=>{
      const item={kind,project_id,source_id}
      if(!matches(item,panel.evidence)||panel.assessmentBusy?.())return false
      lock.current=item
      track(item)
      if(kind==='check')record(undefined)
      show(kind==='mechanics'?extractionText() :kind==='focus'?'正在刷新原型三问与支柱评审…':'正在刷新 GDD 核验，复算 G1–G4…')
      return (result,observed,before)=>{
        if(lock.current!==item)return
        if(kind==='check')record(checked(item,observed,before))
        track(old=>old===item?{...item,result}:old)
      }
    }
    return ()=>{delete panel.beginRefresh;delete panel.assessmentBusy}
  },[show])
  useLayoutEffect(()=>{
    const review=view?.save_evidence?.jobs?.find(j=>j.kind==='pillars'&&active(j.state))
    const focus=view?.prototype_focus
    const reviewing='正在评审六类设计支柱…'
    if(!request){
      if(view?.source_status!=='current'||!view.source||view.project_id!==current().active)return
      // Reconnect to running jobs after navigation without submitting any work.
      const kind=extracting(view)?'mechanics':focus?.state==='running'?'focus':review?'pillars':undefined
      if(!kind)return
      const item:Request={kind,project_id:view.project_id,source_id:view.source.id,review:review?.event_id,
        result:kind==='focus'?{receipt_id:focus?.receipt_id,task_id:focus?.task_id}:{}}
      lock.current=item
      track(item)
      show(kind==='mechanics'?extractionText(view):kind==='focus'?'正在分析原型三问…':reviewing)
      return
    }
    const end=()=>{lock.current=undefined;track(undefined)}
    if(request.project_id!==current().active||view&&!matches(request,view)){
      show('')
      end()
      return
    }
    if(request.kind==='pillars'){
      if(!view)return
      const job=view.save_evidence?.jobs?.find(j=>j.kind==='pillars'&&j.event_id===request.review)
      if(active(job?.state))return
      const ok=job?.state==='completed'&&job.review
      show(ok?'六类支柱评审已完成，请查看支柱建议。':'支柱评审未完成，请查看摘要中的原因。',ok?'success':'error')
      end()
      return
    }
    if(request.kind==='mechanics'){
      if(!request.result||extracting(view)){
        show(extractionText(view))
        return
      }
      if(!view?.source&&!request.result.error)return
      const job=view?.save_evidence?.jobs?.find(j=>j.kind==='mechanics')
      // A direct full extraction has a task receipt, not a save-event row.
      if(request.result.direct){
        // The task activity and child card report the outcome. Never credit an old job.
        show('')
        end()
        return
      }
      const success=!request.result.error&&(job?.state==='completed'||request.result.readOnly)
      if(success&&review){
        track({...request,kind:'pillars',review:review.event_id})
        show('机制提取已完成，正在自动评审六类设计支柱…')
        return
      }
      show(success?'机制提取已完成，请查看机制与出处。':request.result.error||
        (job?.state==='unknown'?'机制提取结果待核对，请查看原任务。':'机制提取未完成，请查看摘要中的原因。'),success?'success':'error')
      end()
      return
    }
    if(!request.result)return
    const result=view?.source?completion(request.kind,request.result,view):
      {text:request.result.error||'暂时无法读取刷新结果，请稍后核对。',tone:'error' as const}
    if(!result){
      if(review&&focus?.state==='completed'&&review.focus_task_id===focus.task_id)
        show((request.kind==='check'?'正在刷新 GDD 核验 · ':'正在刷新原型三问 · ')+reviewing)
      return
    }
    show(result.text,result.tone)
    end()
  },[request,view,show])
  // The child task controls also live outside the React tree.
  const busy=!!request||refreshing(view)
  useLayoutEffect(()=>{
    document.querySelectorAll<HTMLButtonElement>('[data-mechanics-submit="true"]').forEach(button=>{button.disabled=busy})
  },[busy,view])
  const visible=last&&view?.project_id===last.project&&view.source?.id===last.source&&
    view.history?.[0]?.result_id===last.receipt&&view.source_status==='current'
  return {kind:request?.kind,last:visible?last:undefined}
}
