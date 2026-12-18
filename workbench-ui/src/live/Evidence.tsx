import {Landmark} from 'lucide-react'
import {useInspectionSession} from './useInspectionSession.ts'
import {PrototypeCheck,type Gate} from './PrototypeCheck.tsx'
import {Identifier} from './Identifier.tsx'
// AD-8/10, ADR-0031/35. Only scoped readback and explicit retries reach the paired controller.
import { useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import {EvidenceRefresh,refreshing} from './EvidenceRefresh.tsx'
import {ConfirmRefresh} from './ConfirmRefresh.tsx'
import { current } from './navigation.ts'
import { chat, id } from './native.ts'
import {InspectionRepair,InspectionReselect} from './InspectionRoute.tsx'
import type { useDelivery, DeliveryView } from './Delivery.tsx'
import './evidence.css'
type Job = {kind:'layers'|'mechanics'|'pillars'; mechanics_result_id?:string; focus_task_id?:string
  review?:{result_id:string;dispositions:unknown[]}; state:string; dispatches:number; retry?:boolean; can_recheck?:boolean
  preview?:{isolated:number;verified:{sources:{line:number;excerpt:string}[]}[]}
  can_correct?:boolean; correction?:number; correction_limit?:number
  event_id:string; diagnostic?:string; task_id?:string; rule_hash:string; input_hash:string}
import type {MechanicReport} from './mechanicRows.ts'
type Evidence = {version_id:string; prototype?:Gate; jobs:Job[]
  comparison?:{changed?:string[];reused?:Record<string,{inputs:string;rule:string}>;parent_version?:string}
  mechanics?:MechanicReport}
type Answers = Record<'experience'|'decision'|'minimum',string>
type Focus = {receipt_id:string;task_id?:string;state:'idle'|'running'|'completed'|'failed'
  questions:Answers;answers?:Answers;diagnostic?:string}
export type Snapshot = {active_evidence?:string[];source_status?:'current'|'historical';prototype_focus?:Focus;project_id:string; source?:{id:string;filename:string;sha256:string}; counts:{passed:number;applicable:number;unknown:number}
  history?:{result_id:string;operation_id:string;project_revision:number;layers:Snapshot['layers']}[]
  layers?:Record<string,{status:string}>;save_evidence?:Evidence}
type Panel = HTMLDetailsElement & {selectSource:(id:string)=>boolean; evidence?:Snapshot; pillarReview:(job:Job, list:HTMLOListElement)=>void
   renderLayers?:(container:HTMLElement,reports:Snapshot['layers'])=>void
   refreshPrototype?:(receipt:string)=>void;retryEvidence?:(job:Job)=>Promise<void>}
const panel=()=>id('rule-checks') as Panel
const read=()=>panel()?.evidence
const states:Record<string,string>={pending:'待检查',running:'进行中',completed:'已完成',unsent:'确认未派工',
  cancelled:'已取消',cancelled_unknown:'已停止，结果待核对',unknown:'结果待核对',failed:'失败',
  blocked:'原授权无效',historical:'历史记录',stale:'规约变化，待复查'}
const reasons:Record<string,string>={invalid_prototype_focus:'回答内容或原文依据未通过核对',invalid_pillar_result:'评审内容或出处无法核实',evidence_changed:'原机制或依据已变化',
  pillar_source_too_large:'原稿和机制超出评审输入上限',invalid_executor:'原执行器不可用',
  executor_unavailable:'执行器不可用',assessment_failed:'核验未完成',invalid_mechanics_result:'提取结果无法按原文核实',
  provider_free_limit:'免费额度已达上限',model_call_failed:'模型调用失败',outcome_unknown:'请先核对原任务回执',
  rules_changed:'核验规则已更新',save_interrupted:'保存后检查中断',access_expired:'原操作授权已失效'}


// AD-10/11. Pin visible details to the same project, source and version as the delivery tree.
function matches(tree:DeliveryView|undefined, view?:Snapshot){
  if(!tree||tree.snapshot_id)return false
  if(!tree.root_id)return true
  return !!tree.root&&tree.root.version_id===tree.root_id&&tree.project_id===view?.project_id&&
    !!tree.source&&tree.source.id===view?.source?.id&&
    (!view.save_evidence||view.save_evidence.version_id===tree.root_id)
}

// ADR-0045. Only the review pinned to this exact answer can complete the refresh.
function linkedReview(view:Snapshot,focus:Focus){
  if(focus.state!=='completed'||!focus.task_id)return ''
  const jobs=view.save_evidence?.jobs??[]
  const review=jobs.find(j=>j.kind==='pillars'&&j.focus_task_id===focus.task_id&&j.state!=='historical')
  if(!review)return jobs.some(j=>j.kind==='mechanics'&&['pending','running'].includes(j.state))?
    '三问已更新，等待本版机制提取完成。':'三问已更新，支柱评审未同步。请检查本版机制与评审任务。'
  if(review.state==='completed'&&review.review)return '原型三问和支柱评审已同步更新。'
  if(['running','pending'].includes(review.state))return '三问已更新，正在评审本版设计支柱…'
  return '三问已更新，支柱评审未完成。'+(review.retry?'可在「GDD 核验与机制」中仅重试支柱评审。':'请核对支柱评审任务。')
}

// ADR-0036. Keep each disclosure stable across updates to this receipt only.
export function PrototypeQuestions({tree,view}:{tree?:DeliveryView;view?:Snapshot}){
  const focus=view?.prototype_focus
  if(!focus||view?.project_id!==current().active||!matches(tree,view))return null
  const {state,answers,questions,receipt_id}=focus
  const refresh=panel()?.refreshPrototype
  const note=state==='idle'?'刷新核验回执后，AI 会根据这版 GDD 回答。':
    state==='running'?(answers?'正在更新，暂时显示上次回答。':'正在分析这版 GDD…'):
    state==='failed'?(reasons[focus.diagnostic??'']??'本次分析未完成')+(answers?'，保留上次回答。':'。')+'本次未同步更新支柱评审。':linkedReview(view,focus)
  return <section className="ls-prototype" aria-label="原型三问" data-prototype-focus="" data-state={state}>
    <div><h3>原型三问</h3><span data-hint={view.source?.filename}>{view.source?.filename}</span>
      {refresh&&<ConfirmRefresh key={receipt_id} kind="focus" label="刷新原型三问" file={view.source?.filename} disabled={refreshing(view)}
        hint={refreshing(view)?'正在提取机制、核验或更新三问与支柱评审':'刷新原型三问\n同步更新支柱评审，会使用模型额度。'}
        description="AI 将重新回答原型三问，并用本版已有机制更新支柱评审。两项都会使用模型额度。不会重新提取机制，原稿不会被修改。" onConfirm={()=>refresh(receipt_id)}/>}
    </div>
    {note&&<p role="status">{note}</p>}
    {(['experience','decision','minimum'] as const).map(key=>
      <details key={receipt_id+key} open>
        <summary>{questions[key]}</summary>
        <p>{answers?.[key]??(state==='running'?'分析中…':'暂无回答')}</p>
      </details>)}
  </section>
}

export function ScopedEvidence({tree,view,children}:{tree?:DeliveryView;view?:Snapshot;children:React.ReactNode}){
  const [failure,report]=useState('')
  useEffect(()=>report(''),[tree?.root_id,view?.source?.id])
  const visible=matches(tree,view)
  const selected=visible&&view?.source?view:undefined
  // ADR-0032. Keep the original picker, receipt controller and source checks mounted.
  useLayoutEffect(()=>{if(selected)panel().open=true},[selected?.project_id,selected?.source?.id])
  function inspect(){
    if(!tree?.source||!panel()?.selectSource(tree.source.id))report('当前稿的核验记录暂不可用，请刷新选材或返回项目目录查看。')
  }
  return <>
    {tree?.root_id&&tree.root&&tree.source&&!tree.snapshot_id&&!visible&&<>
      <button type="button" onClick={inspect}>查看本稿核验</button>
      {failure&&<p role="status">{failure}</p>}
    </>}
    <div hidden={!visible} data-bound-evidence={tree?.root_id||undefined}>
      <section hidden={!!view&&!view.source} className={selected?'ls-evidence':undefined} data-version={selected?.save_evidence?.version_id}
        aria-label={selected?'GDD 核验与机制':undefined}>
        {selected&&<CheckHeading view={selected}/>}
        {children}
        {selected&&tree?.root_id&&<strong>{selected.source?.filename}</strong>}
        {selected&&<EvidenceSummary view={selected}/>}
      </section>
    </div>
  </>
}

export function useEvidence(tree?:DeliveryView){
  const [view,update]=useState(read)
  const [notice,notify]=useState<string>()
  const [target,locate]=useState<string>()
  const scope=useRef(tree)
  function reveal(){
    current().setRight(true)
    locate(read()?.save_evidence?.version_id)
  }
  useLayoutEffect(()=>{
    scope.current=tree
    if(!target||target!==view?.save_evidence?.version_id||!matches(tree,view))return
    const section=document.querySelector<HTMLElement>('.ls-summary .ls-evidence')
    if(!section||section.dataset.version!==target||section.closest('[hidden]')||chat('').dataset.right!=='summary')return
    panel().open=true
    section.scrollIntoView({block:'start'})
    locate(undefined)
    notify(undefined)
  })
  useEffect(()=>{
    function change(event:Event){
      const next=read()
      update(next)
      const focus=next?.prototype_focus
      if(next&&focus?.task_id&&next.project_id===current().active)
        document.dispatchEvent(new CustomEvent('local01-activity',{detail:{
          label:'原型三问',project:next.project_id,key:'task:'+focus.task_id,status:focus.state,baseline:true,
        }}))
      const data=next?.save_evidence
      if(!next || next.project_id!==current().active || !data?.version_id){notify(undefined);locate(undefined);return}
      const fresh=(event as CustomEvent).detail?.newResult
      for(const job of data.jobs){
        const label={layers:'GDD各阶段核验',mechanics:'机制提取',pillars:'支柱评审'}[job.kind]
        if(label)document.dispatchEvent(new CustomEvent('local01-activity',{detail:{
          label,project:next.project_id,key:job.task_id?'task:'+job.task_id:'job:'+job.event_id,
          status:job.state,baseline:!fresh,
        }}))
      }
      if(!fresh)return
      const busy=document.activeElement?.matches('textarea,input,select,[contenteditable=true]') ||
        document.querySelector('dialog[open],.ls-artifact-edit,.ls-pop,.ls-prompt')
      notify(data.version_id)
      if(!busy&&chat('').dataset.right!=='closed'&&(!scope.current?.root_id||matches(scope.current,next)))reveal()
    }
    update(read())
    document.addEventListener('local01-evidence',change)
    return ()=>document.removeEventListener('local01-evidence',change)
  },[])
  return {view:view?.project_id===current().active?view:undefined,notice,reveal}
}

// ADR-0031/35. Native modal dialogs live in the browser top layer, above the split panes.
function DialogHeader({title}:{title:string}){
  return <header><strong>{title}</strong>
    <button type="button" aria-label="关闭" onClick={e=>e.currentTarget.closest('dialog')?.close()}>×</button>
  </header>
}

// ADR-0044. The summary opens the exact version's existing dialog, preserving draft decisions.
export function PillarShortcut({tree,view}:{tree?:DeliveryView;view?:Snapshot}){
  if(!view?.source||view.project_id!==current().active||!matches(tree,view))return null
  const job=view.save_evidence?.jobs.slice().reverse().find(item=>item.kind==='pillars'&&item.state==='completed'&&item.review)
  if(!job)return null
  const target='pillar-review-'+job.event_id
  function open(){
    const dialog=document.getElementById(target)
    if(dialog instanceof HTMLDialogElement&&!dialog.open&&!dialog.closest('[hidden]'))dialog.showModal()
  }
  return <button type="button" className="ls-inspect ls-pillar-open" aria-controls={target}
    aria-haspopup="dialog" data-hint={view.source.filename} onClick={open}><Landmark aria-hidden="true"/>查看六类支柱建议</button>
}

function Advice({job}:{job:Job}){
  const list=useRef<HTMLOListElement>(null)
  useLayoutEffect(()=>{
    if(list.current)panel().pillarReview(job,list.current)
  },[job.event_id,job.review?.result_id,job.review?.dispositions.length])
  return <dialog id={'pillar-review-'+job.event_id} className="ls-inspection" aria-label="六类支柱建议" data-advice="">
      <DialogHeader title="六类支柱建议"/>
      <div className="ls-inspection-body">
        <p>已记录 {job.review?.dispositions.length} 次决定。记录决定不会修改原稿，也不会重新评审。</p>
        <ol ref={list}/>
      </div>
    </dialog>
}

function JobCard({job,children}:{job:Job;children?:React.ReactNode}){
  const [busy,wait]=useState(false),[error,fail]=useState('')
  const {kind}=useContext(EvidenceRefresh)
  const locked=busy||!!kind||refreshing(read())
  const title={layers:'阶段核验',mechanics:'机制提取',pillars:'支柱评审'}[job.kind]
  async function retry(){
    wait(true);fail('')
    try{await panel().retryEvidence!(job)}
    catch{fail('重试未确认，请核对当前版本、操作权与原任务。')}
    finally{wait(false)}
  }
  return <div data-job={job.kind} data-state={job.state}>
    <b>{title}</b> · {job.kind==='layers'&&job.state==='completed'?'检查结束':states[job.state]??job.state}
    {job.kind==='layers'?children:<span> · 已派工 {job.dispatches} 次</span>}
    {!!job.correction&&<div data-correction={job.correction}>自动修正 · {job.correction} / {job.correction_limit}
      {job.state==='failed'&&job.correction===job.correction_limit&&' · 已达到上限，未继续派工'}</div>}
    {job.kind==='pillars'&&<>
      {job.mechanics_result_id&&<Identifier label="对应机制" value={job.mechanics_result_id}/>}
      {!job.review&&job.state!=='historical'&&<div>本次评审未完成</div>}
      {job.review&&<Advice job={job}/>}
    </>}
    {job.diagnostic&&<div>{reasons[job.diagnostic]??job.diagnostic}</div>}
    {job.state==='failed'&&job.preview&&<details data-mechanics-preview="">
      <summary>只读预览 · 已核实原文 {job.preview.verified.length} 条 · 隔离 {job.preview.isolated} 条</summary>
      <p>提取未通过。以下仅供核对，不能用于选材、签认或导出。</p>
      <ol>{job.preview.verified.map((row,i)=><li key={i}>{row.sources.map((ref,j)=>
        <div key={j}>第 {ref.line} 行 · {ref.excerpt}</div>)}</li>)}</ol>
    </details>}
    {job.can_recheck&&<button type="button" disabled={locked} onClick={retry}>重新核验已保存的回包</button>}
    {job.retry&&!job.can_recheck&&<button type="button" disabled={locked} onClick={retry}>仅重试{title}</button>}
    {error&&<p role="alert">{error}</p>}
    <details><summary>任务依据</summary>
      {job.kind==='layers'&&<div>已派工 {job.dispatches} 次</div>}
      <div>检查 {job.event_id}</div>{job.task_id&&<div>任务 {job.task_id}</div>}
      {job.mechanics_result_id&&<div>机制结果 {job.mechanics_result_id}</div>}
      <div>输入 {job.input_hash}</div><div>规约 {job.rule_hash}</div>
    </details>
  </div>
}

// ADR-0032. Render the current receipt with the same source guards as the original check panel.
function StageDetails({view,stage,layers=view.layers}:{view:Snapshot;stage?:string;layers?:Snapshot['layers']}){
  const root=useRef<HTMLDivElement>(null)
  const render=panel()?.renderLayers
  useLayoutEffect(()=>{
    const el=root.current
    if(!el||!render||!layers||read()!==view)return
    const expanded=new Set(Array.from(el.querySelectorAll<HTMLDetailsElement>('details[data-layer][open]'),n=>n.dataset.layer))
    if(!el.childElementCount&&stage)expanded.add(stage)
    el.replaceChildren()
    render(el,layers)
    for(const item of el.querySelectorAll<HTMLDetailsElement>('details[data-layer]'))item.open=expanded.has(item.dataset.layer)
  },[render,stage])
  return <div ref={root} data-stage-details=""/>
}

function RuleHelp(){
  const ref=useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>{
    const guide=panel().querySelector<HTMLDetailsElement>(':scope > details')
    if(guide)ref.current?.replaceChildren(Object.assign(guide.cloneNode(true),{open:false}))
  },[])
  return <div ref={ref} data-rule-help=""/>
}

function ReceiptHistory({view}:{view:Snapshot}){
  const [expanded,setExpanded]=useState(false)
  if(!view.history?.length)return null
  return <details data-receipt-history="" onToggle={e=>setExpanded(e.currentTarget.open)}>
    <summary>历史核验回执 · {view.history.length}</summary>
    {expanded&&view.history.map((receipt,i)=><details key={receipt.result_id} data-check-receipt={receipt.result_id}>
      <summary>核验回执 {i+1} · 编辑 v{receipt.project_revision}</summary>
      <Identifier label="操作编号" value={receipt.operation_id}/>
      <StageDetails view={view} layers={receipt.layers}/>
    </details>)}
  </details>
}
export function VersionInspection({view:live,delivery}:{view?:Snapshot;delivery:ReturnType<typeof useDelivery>}){
  const {dialog,selected,close,revision,message,view}=useInspectionSession(live)
  if(!selected)return null
  const {project,version,sha,stage}=selected
  const data=view?.save_evidence
  return <dialog ref={dialog} className="ls-inspection" aria-label="本版核验" data-mechanisms=""
    onClose={e=>{if(e.target===e.currentTarget&&!e.currentTarget.open)close()}}>
    <PrototypeCheck {...{project,version,sha,revision,message}} report={data?.mechanics} gate={data?.prototype}
      filename={view?.source?.filename??selected.filename??''} current={view?.source_status==='current'} layers={view?.layers}
      heading={title=>view?<CheckHeading view={view} inspection={title} dismiss={()=>dialog.current?.close()}/>:title}
      recovery={data&&<InspectionReselect key={version} delivery={delivery} version={version} dismiss={()=>dialog.current?.close()}/>}
      checks={view&&<div key={version}><InspectionRepair delivery={delivery} version={version}/><StageDetails view={view} stage={stage}/><RuleHelp/></div>}
      empty={data&&<p>机制提取 · {states[data.jobs.find(j=>j.kind==='mechanics')?.state||'pending']}</p>}
      footer={data&&<EvidenceMeta key={version} version={version} hash={sha}/>}/>
  </dialog>
}

const stages:Record<string,string>={G1:'文档结构与引用',G2:'数值与单位一致性',G3:'规则分支与场景',G4:'数值叠加与复算'}

function EvidenceMeta({version,hash}:{version:string;hash:string}){
  const [showVersion,setVersion]=useState(false),[showHash,setHash]=useState(false)
  return <div className="ls-identifier ls-check-meta">
    <div>
      <button type="button" aria-expanded={showVersion} onClick={()=>setVersion(!showVersion)}>版本</button>
      <button type="button" aria-expanded={showHash} onClick={()=>setHash(!showHash)}>哈希</button>
    </div>
    <div hidden={!showVersion}>{version}</div>
    <div hidden={!showHash}>SHA-256 {hash}</div>
  </div>
}

const verdicts:Record<string,string>={waiting:'需重新核验',warning:'待验证',pass:'通过',issue:'有问题',pending:'待判定',stale:'待复查',not_applicable:'不适用'}
// ADR-0032/36. Keep the current receipt action available even when delivery locks the picker.
function inspectVersion(view:Snapshot,layer?:string){
  document.dispatchEvent(new CustomEvent('local01-inspect-version',{cancelable:true,
    detail:{project:view.project_id,source:view.source?.id,version:view.save_evidence?.version_id,layer}}))
}
function CheckHeading({view,inspection,dismiss}:{view:Snapshot;inspection?:React.ReactNode;dismiss?:()=>void}){
  const form=id('rule-check-form') as HTMLFormElement, submit=form.querySelector('button')!
  const picker=id('rule-check-source') as HTMLSelectElement, note=id('rule-check-note')
  const {last,kind}=useContext(EvidenceRefresh)
  const [disabled,disable]=useState(submit.disabled)
  const [message,show]=useState('')
  useLayoutEffect(()=>{
    const sync=()=>{
      disable(submit.disabled)
      show(note.hidden?'':note.textContent??'')
    }
    const changes=new MutationObserver(sync)
    changes.observe(submit,{attributes:true,attributeFilter:['disabled']})
    changes.observe(note,{attributes:true,attributeFilter:['hidden'],childList:true})
    sync()
    return ()=>changes.disconnect()
  },[submit,note,view.source?.id])
  const running=refreshing(view)
  const available=view.source_status==='current'&&!disabled&&!running
  function recheck(){
    if(!available||submit.disabled||panel().hidden||read()!==view||
        view.project_id!==current().active||picker.value!==view.source?.id){
      show('当前稿件或核验状态已变化，请重新打开本版核验。')
      return
    }
    // ADR-0046. The shared controller locks the submit button synchronously on acceptance.
    form.requestSubmit()
    if(submit.disabled)dismiss?.()
    else show('尚未启动核验，请核对当前稿件与工作台连接。')
  }
  const hint=view.source_status==='historical'?'历史版本仅供查看':running?'正在提取机制、核验或更新三问与支柱评审':
    !available?'暂时无法重新核验':'重新核验\n文档结构与引用通过后，将使用模型额度更新原型三问及支柱评审。'
  const action=<ConfirmRefresh key={view.source?.id} inline={!!inspection} kind="check" label="重新核验" hint={hint}
    disabled={!available} file={view.source?.filename} onConfirm={recheck}
    description="将按原文重新计算 G1–G4。核验依据未变时保留原回执。文档结构与引用通过后，AI 会使用模型额度更新原型三问，再用本版已有机制更新支柱评审。不会重新提取机制。"/>
  const saved=inspection&&view.source_status==='current'&&view.save_evidence?.jobs.find(j=>j.kind==='mechanics'&&(j.can_recheck||j.state!=='completed'&&(j.retry||j.correction)))
  return <>
    {inspection?<div className="ls-inspection-heading">{inspection}{view.source_status==='current'&&action}</div>:
      <div className="ls-check-heading">
        <h3>GDD 核验与机制</h3>
        <div className="ls-check-actions">
          {view.save_evidence?.version_id&&<button type="button" className="ls-inspect" aria-haspopup="dialog"
            onClick={()=>inspectVersion(view)}>查看核验</button>}
          {action}
        </div>
      </div>}
    {inspection&&view.source_status==='current'&&!kind&&!available&&
      <div role="status" className="ls-check-message">{hint}，请稍后再试。</div>}
    {saved&&!kind&&!running&&<JobCard job={saved} key={saved.event_id}/>}
    {last&&<div className="ls-check-message" role="status" data-local-recheck="">
      <strong>{last.time} · G1–G4 已复算{last.unchanged?' · 结果未变':''}</strong>
      <div>{['G1','G2','G3','G4'].map(k=>{
        const status=view.save_evidence?.prototype?.layers[k]??view.layers?.[k]?.status
        return k+' '+(status==='pending'?'需补齐':stageLabel(view,k,status)??'待核对')
      }).join(' · ')}</div>
    </div>}
    {message&&<div role="status" className="ls-check-message">{message}</div>}
  </>
}
function stageLabel(view:Snapshot,id:string,status?:string){
  if(status==='warning'&&view.layers?.[id]?.status==='issue'&&(id==='G2'||id==='G4'))return '数值提醒'
  return verdicts[status??'']
}
function EvidenceSummary({view}:{view?:Snapshot}){
  const data=view?.save_evidence
  if(!view?.source||!data?.version_id)return null
  const comparison=data.comparison
  const reviews=data.jobs.filter(j=>j.kind==='pillars')
  const latest=reviews[reviews.length-1]
  const usable=reviews.slice().reverse().find(j=>j.state==='completed'&&j.review)
  const previous=reviews.filter(j=>j!==latest&&j!==usable)
  return <>
    <div className="ls-check-message">通过 {view.counts.passed} / 适用 {view.counts.applicable}
      {!!view.counts.unknown&&' · 待确定 '+view.counts.unknown}</div>
    {data.jobs.filter(j=>j.kind!=='pillars'||j===latest||j===usable).map(job=><JobCard job={job} key={job.event_id}>
      {job.kind==='layers'&&<div className="ls-stages">{Object.entries(stages).map(([id,title])=>{
        const status=data.prototype?.layers[id]||view.layers?.[id]?.status
        return <button key={id} type="button" data-check-stage={id} data-status={status} aria-haspopup="dialog"
          onClick={()=>inspectVersion(view,id)}><span>{id}　{title}</span><b>{status?stageLabel(view,id,status)??'待判定':'待检查'}</b></button>
      })}</div>}
    </JobCard>)}
    {previous.length>0&&<details><summary>以往支柱评审 · {previous.length}</summary>
      {previous.slice().reverse().map((job,i)=><div key={job.event_id}>
        {job.review&&<button type="button" onClick={()=>{
          const dialog=document.getElementById('pillar-review-'+job.event_id)
          if(dialog instanceof HTMLDialogElement&&!dialog.open)dialog.showModal()
        }}>查看以往评审 {previous.length-i} · {job.review.dispositions.length} 次决定</button>}
        <JobCard job={{...job,retry:false}}/>
      </div>)}
    </details>}
    {comparison?.parent_version&&<details><summary>与上版对照</summary><div>上版 · {comparison.parent_version}</div>
      {!!comparison.changed?.length&&<div>依据已变更 · {comparison.changed.map(k=>stages[k]??k).join('、')}</div>}
      {Object.entries(comparison.reused??{}).map(([name,row])=><p key={name}>
        {stages[name]??name} 沿用依据 · 规约 {row.rule} · 未变输入 {row.inputs}</p>)}
    </details>}
    <ReceiptHistory key={"history-"+data.version_id} view={view}/>
    <EvidenceMeta key={data.version_id} version={data.version_id} hash={view.source.sha256}/>
  </>
}
