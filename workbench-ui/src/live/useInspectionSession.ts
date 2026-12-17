// ADR-0046. Follow only the verified child revision, never an unrelated new source.
import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {current} from './navigation.ts'
import type {Artifact} from './artifacts.ts'
import type {Snapshot} from './Evidence.tsx'

export type RevisionEvents={saving:(busy:boolean)=>void;saved:(draft:Artifact)=>void}
type Selection={project:string;version:string;sha:string;source?:string;stage?:string;filename?:string}

export function useInspectionSession(live?:Snapshot){
  const dialog=useRef<HTMLDialogElement>(null)
  const [chosen,select]=useState<Selection>()
  const [pending,pin]=useState<Snapshot>()
  const [delayed,delay]=useState(false)
  const active=current().active
  const view=pending??live
  const matches=chosen&&view?.source&&active===chosen.project&&view.project_id===chosen.project&&
    view.save_evidence?.version_id===chosen.version&&view.source.sha256===chosen.sha&&
    (!chosen.source||chosen.source===view.source.id)
  const visible=!!chosen&&chosen.project===active&&(!!matches||!!chosen.filename)
  const waiting=visible&&!matches
  function close(){select(undefined);pin(undefined)}
  useLayoutEffect(()=>{
    function open(event:Event){
      const {project,source,version,layer}=(event as CustomEvent).detail
      if(!live?.source||!live.save_evidence||project!==current().active||project!==live.project_id||
          source!==live.source.id||version!==live.save_evidence.version_id||pending)return
      event.preventDefault()
      select({project,source,version,stage:layer,sha:live.source.sha256})
    }
    document.addEventListener('local01-inspect-version',open)
    return ()=>document.removeEventListener('local01-inspect-version',open)
  },[live,pending])
  useLayoutEffect(()=>{
    if(!visible){if(chosen)close();return}
    const el=dialog.current!
    el.showModal()
    return ()=>el.close()
  },[visible])
  useEffect(()=>{
    delay(false)
    if(!waiting)return
    const timer=setTimeout(()=>delay(true),20000)
    return ()=>clearTimeout(timer)
  },[waiting,chosen])
  const revision:RevisionEvents={
    // A background poll may observe the new version before the save response arrives.
    saving:busy=>pin(busy?live:undefined),
    saved:draft=>{
      if(!chosen||chosen.project!==current().active||draft.parent?.version_id!==chosen.version)return
      select({project:chosen.project,version:draft.version_id,sha:draft.sha256,filename:draft.filename})
      document.dispatchEvent(new CustomEvent('local01-artifacts'))
    },
  }
  const message=chosen?.filename?'已保存新版本 · '+chosen.filename+
    (waiting?(delayed?'。暂未读取到本版核验，请稍后在摘要查看，无需再次保存。':'。正在读取新版核验…'):''):''
  return {dialog,close,revision,message,selected:visible?chosen:undefined,view:matches?view:undefined}
}
