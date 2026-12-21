// ADR-0031/35. Display-only metadata. Keep the original submission and stale-choice checks.
import {useId,useLayoutEffect,useRef,useState} from 'react'
import {Check,ChevronDown,ChevronRight,MessageSquare,History,X} from 'lucide-react'
import {current} from './navigation.ts'
import type {Artifact} from './artifacts.ts'
import type {DeliveryView} from './Delivery.tsx'
import {versionRows,versionStatus,type Choice} from './versionRows.ts'
import './versionDialog.css'

type Props<T extends Choice>={heading:string;note:string;choices:T[];guide?:'brief'|'draft';selected?:string
  tree?:DeliveryView;locked?:(file:T)=>boolean;onPick:(file:T)=>string|void;close:()=>void}
const date=new Intl.DateTimeFormat('zh-CN',{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})
export function VersionDialog<T extends Choice>({heading,note,choices,guide,selected,tree,locked,onPick,close}:Props<T>){
  const id=useId()
  const modal=useRef<HTMLDialogElement>(null)
  const [scope]=useState(current)
  const [catalog,set]=useState<Artifact[]>()
  const [error,fail]=useState('')
  const [unavailable,missing]=useState(false)
  const valid=()=>{
    const n=current()
    return n.generation===scope.generation&&n.workspace===scope.workspace&&n.active===scope.active&&n.thread===scope.thread
  }
  useLayoutEffect(()=>{
    const dialog=modal.current!
    dialog.showModal()
    let live=true
    const fallback=()=>{if(live){live=false;missing(true);set([])}}
    const timer=setTimeout(fallback,6000)
    scope.artifacts('list').then(data=>{
      if(!live)return
      clearTimeout(timer)
      if(valid())set(data.artifacts)
      else close()
    },fallback)
    return ()=>{live=false;clearTimeout(timer);dialog.close()}
  },[scope])
  const rows=versionRows(choices,catalog||[],scope)
  const other=rows.some(row=>row.foreign)
  const info=tree&&tree.project_id===scope.active&&tree.workspace_id===scope.workspace?tree:undefined
  function pick(file:T){
    if(!valid())return close()
    const issue=onPick(file)
    if(issue)fail(issue)
    else close()
  }
  return <dialog ref={modal} aria-labelledby={id} className={'ls-versions '+(guide?'chat-guide-files':'ls-root-dialog')}
    onCancel={e=>{e.preventDefault();close()}}>
    <header><h3 id={id}>{heading}</h3><button type="button" aria-label="关闭版本选择" onClick={close}><X size={19}/></button></header>
    <p role="status" data-error={!!error}>{error||note}</p>
    {unavailable&&<p>暂时无法读取来源会话，请展开版本信息核对稿件。</p>}
    <div className="ls-version-list" aria-busy={!catalog}>
      {!catalog?<p>正在读取稿件信息…</p>:rows.map(({file,name,own,time,revision,foreign})=>{
        const key=file.version_id
        const root=guide==='draft'?info?.roots.find(r=>r.version_id===key):undefined
        const gate=guide==='draft'&&info?.root_id===key?info.prototype:root?.prototype||file.prototype
        const [tone,status]=versionStatus(root?{...file,pending_stage:root.pending_stage}:file,gate)
        const Icon=own||foreign?MessageSquare:History
        const chosen=selected===key
        return <div key={key} className="ls-version-row" data-own={own} data-selected={chosen}>
          <button type="button" data-root-choice={guide?undefined:key} data-version={guide?key:undefined}
            aria-pressed={guide?chosen:undefined} disabled={locked?.(file)} onClick={()=>pick(file)}>
            <Icon aria-hidden="true" size={18}/>
            <span className="ls-version-body">
              <span className="ls-version-title"><strong>{name}</strong>{own&&<b>当前会话</b>}
                {chosen&&<em><Check size={15}/>已选用</em>}</span>
              <span className="ls-version-meta"><span>{file.filename}</span>
                <span>{revision?(revision===1?'初稿 · ':'修订 '+(revision-1)+' 次 · '):file.revision!=null?'项目修订 '+file.revision+' · ':''}
                  {time?date.format(time):'时间未记录'}</span></span>
              {status&&<span className="ls-version-state" data-tone={tone}>{status}</span>}
            </span>
            <ChevronRight size={17} aria-hidden="true"/>
          </button>
          <details><summary>版本信息<ChevronDown size={14} aria-hidden="true"/></summary><div>版本编号 <code>{key}</code></div>
            {file.sha256&&<div>哈希 <code>{file.sha256}</code></div>}</details>
        </div>
      })}
    </div>
    <footer><span>{other&&(guide==='draft'?'选择其他会话的稿件只会切换引用。另存到本会话前需要确认。':
      guide?'引用其他会话的简报会保留原稿。':'预审仅使用所选稿件的材料，不会更改来源会话。')}</span>
      <button type="button" onClick={close}>取消</button></footer>
  </dialog>
}

type Request={slot:'draft'|'brief';choices:Choice[];heading:string;note:string;selected:string;pick:(file:Choice)=>string|void}
type Picker=HTMLElement&{openVersions?:(request:Request)=>void}
export function GuideVersions({tree}:{tree?:DeliveryView}){
  const [request,open]=useState<Request>()
  useLayoutEffect(()=>{
    const pickers=['draft','brief'].map(slot=>document.getElementById('guide-'+slot) as Picker)
    for(const picker of pickers)if(picker)picker.openVersions=open
    return ()=>{for(const picker of pickers)if(picker)delete picker.openVersions}
  },[])
  return request?<VersionDialog heading={request.heading} choices={request.choices} note={request.note}
    selected={request.selected} guide={request.slot} tree={tree}
    onPick={request.pick} close={()=>open(undefined)}/>:null
}
