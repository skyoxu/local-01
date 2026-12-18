import {Identifier} from './Identifier.tsx'
// AD-6/8/11, ADR-0031/32/35. The paired service owns selection and eligibility.
import {InspectionHeader} from './InspectionTabs.tsx'
import {useEffect,useLayoutEffect,useMemo,useState,useRef,useId} from 'react'
import {ArrowLeft,RefreshCw} from 'lucide-react'
import {ConfirmRefresh} from './ConfirmRefresh.tsx'
import {current} from './navigation.ts'
import {Preflight,nextStep,reviewGuide,type Change,type Report,type Interview} from './Preflight.tsx'
import {refused,useDeliveryReadback} from './useDeliveryReadback.ts'
import {DeliveryOwner,pendingConfirmation,recoverConfirmation,submitConfirmation,type Confirmation,type Owner} from './DeliveryOwner.tsx'
import {exportFailure,exportNotice,type ExportNotice} from './exportFeedback.ts'
import {ReviewRepair,repairing,type Repair} from './ReviewRepair.tsx'
import {ReviewMaterials,ExtractionNotice} from './ReviewMaterials.tsx'
import {ReviewRevision} from './ReviewRevision.tsx'
import type {Reference} from './artifacts.ts'
import {ReviewItem,type EvidenceView} from './ReviewItem.tsx'
import type {Gate} from './PrototypeCheck.tsx'
import {hasUsableExtraction,rematchMechanics,reviewEntry} from './reviewEntry.ts'
import {useInspectionRoute} from './InspectionRoute.tsx'
import './delivery.css'

type FileRef={prototype?:Gate;pending_stage?:string|null;filename:string;native_name:string;version_id:string;group_id?:string;revision:number}
type Option={id:string;files?:FileRef[];ids?:string[];task_id?:string;relation_id?:string}
type Gap={location:string;expected:string;actual:string;action:string;files?:string[]
  detail?:{status?:string;mechanic_id?:string;fact_id?:string;reason?:string}}
export type DeliveryView={prototype?:Gate;root_id:string|null;generation:number;workspace_id:string;project_id:string
  can_reselect_mechanics?:boolean;match_mechanics?:boolean;mechanics_auto?:boolean
  conflicts?:{id:string;codes:string[]}[]
  repair?:Repair;owner?:Owner;snapshot_id?:string;preflight?:Report;combination_id?:string;issue_interviews?:Record<string,Interview>
  preflight_history?:{decision:string;answer:string|null}[]
  root?:FileRef&Reference;roots:FileRef[];files:FileRef[];members:FileRef[];eligible:boolean;gaps:Gap[]
  options:Record<string,Option[]>;pins:Record<string,Option>;layers?:Record<string,string>
  source?:{id:string};operation_id?:string;applied_generation?:number}
type Flow=HTMLElement&{reviewEntry?:typeof reviewEntry;observe:(fields:{delivery?:DeliveryView})=>void;refreshDelivery?:()=>Promise<DeliveryView|undefined>
  openDelivery?:()=>void;preparePreflight?:(generation:number)=>void;changedDelivery?:()=>void;delivery?:DeliveryView;prepareDelivery?:()=>boolean}
type Action={action:string;snapshot_id?:string;kind?:string;id?:string;version_id?:string}
declare function saveHandoffZip(document:Document, blob:Blob, confirmationId:string):void
const short=(id:string)=>id?.slice(0,12)
const words:Record<string,string>={
  conflicting_extractions:'有多份可用的提取结果，请选择一份',
  gdd:'设计稿',brief:'简报',mechanics:'机制与规则',pillars:'支柱评审',narrative:'叙事设计',ux:'视觉与交互',
  draft:'设计稿正文',direction:'视觉与交互',unverified:'所选版本',source:'引用来源',decision:'退回项',unavailable:'缺少可用版本',ambiguous:'有多版，请选一版',unselected:'待选',
  missing_members:'缺件或内容变化',selection_changed:'失效或组别不符',root_changed:'原稿失效',historical:'历史版本',
  loop:'核心循环',experience:'目标体验',incomplete:'未写全',verified_version:'本稿的有效材料',one_version:'一个版本',
  reuse_unverified:'复用关系未核实',mechanics_required:'须先核对机制',insufficient_direction:'证据不足',
  interaction_evidence_required:'交互反馈',visual_evidence_required:'视觉方向',mechanic:'机制原文',
  applicable_pass_or_exclusion:'适用层通过或有依据地排除',pillar:'设计支柱',premise:'设计前提',
  pillar_source_insufficient:'缺少支柱评审原文',mechanic_fact_pending:'未决事实',mechanic_evidence_required:'缺少机制出处',
  full_extraction_required:'缺少完整机制提取',pass:'通过',not_applicable:'有据排除',stale:'待复查',issue:'存在问题',pending:'待判定',
}
const label=(value:string)=>words[value]||(/^[a-f0-9]{64}$/.test(value)?short(value):value)
const describe=(file:FileRef)=>file.filename+' · '+short(file.version_id)
// ADR-0031/32/35. Show evidence gaps before comparison. The service alone grants clearance.
const layers:Record<string,string>={
  G1:'文档结构与引用',G2:'数值与单位一致性',G3:'规则分支与场景',G4:'数值叠加与复算'}
const guidance:Record<string,string>={
  G1:'核对正文、附件和章节引用。',G2:'补充数值来源、单位及使用位置，或注明不适用的理由。',
  G3:'补充场景、条件及预期结果，或注明不适用的理由。',G4:'补充起始值、计算顺序与取整方式，或注明不适用的理由。'}
function issues(view:DeliveryView){
  const groups=new Map<string,{gap:Gap;text:string}[]>()
  for(const g of view.gaps){
    if(g.location==='mechanics'&&g.actual==='unavailable'&&view.gaps.some(i=>i.location==='mechanics'&&i.detail))continue
    const title=layers[g.location]?'GDD 各阶段核验':label(g.location)
    const list=groups.get(title)??[]
    const text=layers[g.location]?g.location+' '+layers[g.location]+' · '+label(g.actual)+'。'+
      (g.actual==='pending'?guidance[g.location]:'查看本版核验中的依据并修订。'):
      g.actual==='mechanic_fact_pending'?g.detail?.reason||'请核对原文依据。':
      ['需要 '+label(g.expected),label(g.actual),...g.files||[],g.detail?.reason].filter(Boolean).join(' · ')
    list.push({gap:g,text})
    groups.set(title,list)
  }
  return [...groups]
}
function ReviewIssues({view,evidence}:{view:DeliveryView;evidence?:EvidenceView}){
  return <div data-eligible="false">
    <p>{issues(view).map(([title,list])=>title+' '+list.length+' 项').join('，')}</p>
    {issues(view).map(([title,list])=><details key={title} open data-review-issues={title}>
      <summary>{title} · {list.length} 项</summary>
      <ol>{list.map((item,i)=><li key={i}><ReviewItem {...item} view={view} evidence={evidence}/></li>)}</ol>
    </details>)}
    <small>材料核对通过前不能签认或导出。</small>
  </div>
}
const reason=(view:DeliveryView)=>view.owner?.current?'已签认修订 '+view.owner.current.revision+
  (view.owner.can_export?'。请在摘要点击「导出此快照并下载」，单独导出交付包。':'。请重新登录并核对签认快照。'):
  view.snapshot_id?'快照无法核实，请返回项目目录。':
  view.prototype?.state==='choice'?'有多份可用的机制提取结果，请在关联材料中选择一份。':
  view.prototype?.state==='blocked'?'请在「查看核验」处理本版阻塞问题。':
  view.prototype?.state==='waiting'&&!view.options.mechanics?.length?'请先完成本版核验和机制提取。':view.eligible?nextStep(view.preflight):
  '交付预审 · 材料待补齐。'+issues(view).map(([title,list])=>title+' '+list.length+' 项').join('，')+'。'+
  view.gaps.filter(g=>g.actual==='ambiguous'||g.files?.length).map(g=>
    label(g.location)+' · '+label(g.actual)+' '+(g.files||[]).join('、')+'。').join('')+'点击「交付预审」查看待办和对应原文。'

// Keep the paired read available to the main composer while the right panel is closed or showing a child.
export function useDelivery(visible:boolean){
  const nav=current()
  const owner=useMemo(()=>({nav,alive:false,pending:false}),[nav.workspace,nav.active,nav.generation])
  const [saved,show]=useState<DeliveryView>(),[busy,wait]=useState(false),[error,fail]=useState('')
  const [entry,enter]=useState<number>()
  const [recovery,report]=useState('')
  const [notice,notify]=useState<ExportNotice>()
  const view=saved?.project_id===nav.active&&saved?.workspace_id===nav.workspace?saved:undefined
  const flow=document.getElementById('project-flow') as Flow
  const active=()=>owner.alive&&owner.nav.active===current().active&&owner.nav.generation===current().generation
  const readback=useDeliveryReadback(owner,()=>void update())
  const unresolved=()=>pendingConfirmation(nav.workspace,nav.active)
  async function download(){
    const signed=view?.owner?.current
    if(!active()||!view?.owner?.can_export||!signed||owner.pending||flow.delivery!==view)return
    owner.pending=true
    wait(true)
    const operation_id=crypto.randomUUID()
    const attempt={workspace:nav.workspace,journalWorkspace:nav.journalWorkspace,active:nav.active,
      generation:nav.generation,snapshot:signed.snapshot_id,operation:operation_id}
    notify(attempt)
    const progress=(status:string)=>document.dispatchEvent(new CustomEvent('local01-activity',
      {detail:{label:'生成并核验交付包',project:attempt.active,status}}))
    progress('starting')
    let verified=false
    try{
      const api=owner.nav.artifacts
      const blob=await api('export',{operation_id,generation:view.generation,signed})
      if(!active())return
      const latest=await api('tree')
      if(!active())return
      if(latest.generation!==view.generation||latest.owner?.current?.snapshot_id!==signed.snapshot_id||
         !latest.owner.can_export||!latest.owner.exports.some(row=>row.operation_id===operation_id))throw new Error()
      saveHandoffZip(document,blob,signed.confirmation_id)
      verified=true
      notify({...attempt,message:'已生成并核验交付包，已请求浏览器下载。请在下载列表核对保存结果。'})
    }catch(error){
      if(active())notify({...attempt,message:exportFailure(error)})
    }finally{
      progress(verified?'completed':'unknown')
      owner.pending=false
      if(active())await update()
    }
  }
  async function update(fields?:Action,command?:Change|Confirmation){
    if(!active()||owner.pending||!nav.active||(fields&&!view))return
    owner.pending=true
    wait(true)
    fail('')
    report(unresolved()?'正在核对签认结果…':'')
    try{
      const op=crypto.randomUUID(),api=owner.nav.artifacts
      if(command&&view){
        const authority=command.route==='preflight'?{generation:view.generation,...(command.body.action==='revise'?{}:{combination_id:view.combination_id})}:{}
        if(command.route==='confirm')await submitConfirmation(api,view,command,op)
        else {
          const saved=await api(command.route,{operation_id:op,...authority,...command.body})
          if(command.route==='grill'&&['accept','answer'].includes(String(command.body.action))&&active()){
            const s=saved as Interview
            if(s.id!==command.body.interview_id||s.offer.task_id!==command.body.stage_task||
              s.version!==Number(command.body.version)+1)throw new Error()
            if(s.dialogue&&s.status==='active'&&!s.in_flight&&!s.asked?.some(q=>q.status==='awaiting_answer'))
              await api('question',{operation_id:crypto.randomUUID(),interview_id:s.id,
                base_revision:s.project_revision,version:s.version})
          }
        }
        if(!active())return
      }
      const data=fields?await api('select',{...fields,generation:view!.generation,operation_id:op}):await api('tree')
      if(!active())return
      if(fields&&(data.operation_id!==op||data.applied_generation!==view!.generation+1||
          data.generation!==data.applied_generation))throw new Error()
      const recovered=await recoverConfirmation(api,data)
      if(!active())return
      readback.clear()
      report(recovered)
      show(data)
      flow.delivery=Object.assign(data,{reason:data.root_id?reason(data):""})
      flow.observe({delivery:data})
      flow.changedDelivery?.()
      return data
    }catch(error){
      if(active()){
        const pending=unresolved()
        const review=command?.route==='preflight'&&['review','revise'].includes(String(command.body.action))
        const interrupted=(review||command?.route==='confirm')&&!refused(error)
        if(pending||interrupted||(!command&&!fields))readback.failed(interrupted)
        report('')
        fail(pending?'未核实签认回执。网络恢复后会自动核对，也可刷新选材。不会重复签认。':
          command?.route==='confirm'?'未核实签认回执。请刷新选材核对登录状态、版本差异和签认历史。未自动重发。':
          interrupted?'连接中断，正在核对交付进度。不会自动重发预审或修订请求。':
          '交付选择可能已变更。请刷新选材后核对，未自动重试。')
        flow.delivery=undefined
        flow.observe({delivery:undefined})
        flow.changedDelivery?.()
      }
    }finally{owner.pending=false;if(active())wait(false)}
  }
  useEffect(()=>{
    if(!nav.active)return
    owner.alive=true
    report('')
    flow.reviewEntry=reviewEntry
    flow.refreshDelivery=()=>update()
    flow.openDelivery=()=>{
      if(!active())return
      const data=flow.delivery
      current().setRight(true)
      if(data?.root_id&&!data.snapshot_id&&!data.owner?.current)enter(data.generation)
    }
    void update()
    return ()=>{owner.alive=false;delete flow.refreshDelivery;delete flow.reviewEntry;delete flow.openDelivery;enter(undefined)}
  },[owner])
  useEffect(()=>{if(visible)void update()},[visible])
  useEffect(()=>{
    if(!repairing(view)&&view?.preflight?.status!=='running'&&!Object.values(view?.issue_interviews??{}).some(s=>['queued','starting','session_ready','running','stopping'].includes(s.in_flight?.status||'')))return
    const timer=setInterval(()=>void update(),900)
    return ()=>clearInterval(timer)
  },[view,owner])
  const feedback=exportNotice(notice,nav,error?undefined:view?.owner?.current?.snapshot_id,error?undefined:view?.owner)
  return {view,busy,error,update,recovery,entry,enter,download,feedback,catalog:()=>nav.artifacts}
}

export function Delivery({controller,evidence}:{controller:ReturnType<typeof useDelivery>;evidence?:EvidenceView}){
  const {view,busy,error,update,recovery,entry,enter}=controller
  const [choosing,choose]=useState(false)
  const modal=useRef<HTMLDialogElement>(null)
  const review=useRef<HTMLDialogElement>(null)
  const [requested,requestReview]=useState('')
  const tabs=useId()
  const [page,selectPage]=useState(0)
  const ready=!!view?.root_id&&!view.snapshot_id&&!error
  const active=ready?page:0
  useLayoutEffect(()=>selectPage(0),[requested,error])
  function panel(i:number){
    return {id:tabs+'-panel-'+i,'aria-labelledby':tabs+'-tab-'+i,hidden:active!==i,role:'tabpanel',tabIndex:0}
  }
  const guide=view&&reviewGuide(view)
  useEffect(()=>choose(false),[view?.root_id])
  const [message,note]=useState('')
  const openIssues=useInspectionRoute(evidence,note)
  function prepareRoot(file:FileRef){
    if(!view||locked||file.pending_stage!==null)return
    choose(false)
    if(evidence?.project_id===view.project_id&&evidence.source_status==='current'&&evidence.save_evidence?.version_id===file.version_id&&
        evidence.save_evidence.prototype?.state==='blocked'&&!hasUsableExtraction(file.prototype))return openIssues(view.project_id,file.version_id,evidence.source?.id)
    if(file.prototype?.state==='blocked')return openIssues(view.project_id,file.version_id,file.prototype.source_id)
    if(file.prototype?.state==='waiting')return
    requestReview(file.version_id)
    void update({action:'prepare',version_id:file.version_id})
  }
  useLayoutEffect(()=>{
    const flow=document.getElementById('project-flow') as Flow
    flow.preparePreflight=enter
    return ()=>{delete flow.preparePreflight}
  })
  useLayoutEffect(()=>{
    // A read may already be in flight. Keep one explicit click until its matching view settles.
    if(entry===undefined||busy)return
    enter(undefined)
    if(!view||view.snapshot_id||view.generation!==entry)return
    if(view.root_id){
      note('')
      if(!locked&&rematchMechanics(view)){
        requestReview(view.root_id)
        void update({action:'match'})
        return
      }
      if(view.prototype?.state==='blocked')return openIssues(view.project_id,view.root_id,view.source?.id)
      if(view.prototype?.state==='waiting'&&!view.options.mechanics?.length)return
      requestReview(view.root_id)
      return
    }
    if(error)return
    if(view.roots.length===1)prepareRoot(view.roots[0])
    else if(view.roots.length>1)choose(true)
  },[entry,busy,view,error])
  useLayoutEffect(()=>{
    if(choosing&&!modal.current?.open)modal.current?.showModal()
    const dialog=review.current
    if(!requested||!dialog)return
    // Open after the parent becomes visible, even when a pending read settled on the click.
    if(view?.repair?.phase==='reviewed'&&view.repair.root_id===requested&&view.root_id===view.repair.version_id&&view.root_id){
      requestReview(view.root_id)
      return
    }
    if(!busy&&!error&&view?.root_id===requested&&view.prototype?.state==='blocked'){
      dialog.close()
      requestReview('')
      return openIssues(view.project_id,requested,view.source?.id)
    }
    if(!busy&&!error&&(view?.snapshot_id||view?.root_id!==requested)){
      dialog.close()
      requestReview('')
    }else if(!dialog.open){
      dialog.showModal()
      dialog.querySelector('.ls-inspection-body')?.scrollTo(0,0)
    }
  },[choosing,requested,view,busy,error])
  useLayoutEffect(()=>{
    if(review.current?.open)review.current.querySelector('.ls-inspection-body')?.scrollTo(0,0)
  },[view?.generation,view?.preflight?.status,error])
  const locked=busy||!!error||repairing(view)
  useEffect(()=>note(''),[view])
  function inspect(tree:DeliveryView){
    const detail={project:tree.project_id,source:tree.source?.id,version:tree.root_id,
      layer:tree.gaps.find(g=>layers[g.location])?.location}
    if(document.dispatchEvent(new CustomEvent('local01-inspect-version',{cancelable:true,detail})))
      note('尚未载入这份 GDD 的核验记录。请关闭弹窗，在摘要选择「查看本稿核验」后再打开。')
    else note('')
  }
  function prepare(command:string){
    const flow=document.getElementById('project-flow') as Flow
    if(!flow.prepareDelivery?.()){note('主会话暂不可用，请等当前操作完成后重试。');return}
    const input=document.getElementById('project-chat-text') as HTMLTextAreaElement
    if(!input.value){
      input.value=command
      input.dispatchEvent(new Event('input',{bubbles:true}))
      note('已填入设计流程。请核对后手动发送。')
    }else note('已保留原输入。请在设计流程单独输入「'+command+'」并发送。')
    review.current?.close()
    if(innerWidth<850)current().setRight(false)
    input.focus()
  }
  return <>
    {choosing&&view&&!view.root_id&&<dialog className="ls-root-dialog" aria-labelledby="delivery-dialog-title" ref={modal}
      onCancel={()=>choose(false)}>
      <h3 id="delivery-dialog-title">{reviewEntry(view,evidence)?.gate==='blocked'?'查看哪份 GDD 的阻塞问题？':'本次预审使用哪份 GDD？'}</h3>
      <p>仅匹配所选稿件的材料。有阻塞的版本将打开「查看核验」，不会启动预审。</p>
      {view.roots.map(f=><button type="button" key={f.version_id} data-root-choice={f.version_id}
        disabled={locked||f.pending_stage!==null||f.prototype?.state==='waiting'} onClick={()=>prepareRoot(f)}>
        {describe(f)} · 修订 {f.revision}
        {!f.pending_stage&&f.prototype?.state==='blocked'&&<small>查看阻塞问题 · {f.prototype.blockers}</small>}
        {!f.pending_stage&&f.prototype?.state==='waiting'&&<small>需要重新核验</small>}
        {!f.pending_stage&&f.prototype?.state==='choice'&&<small>多份提取结果可用 · 请选择</small>}
        {!f.pending_stage&&f.prototype?.state==='warning'&&<small>待验证 · {f.prototype.warnings}</small>}
        {f.pending_stage&&<small>待核对 · {label(f.pending_stage)}</small>}
      </button>)}
      <button type="button" onClick={()=>choose(false)}>取消</button>
    </dialog>}
    <section className="ls-delivery" aria-label="交付记录"
      hidden={!message&&!requested&&!view?.root_id&&!view?.owner?.history.length&&!error&&!recovery&&!controller.feedback.summary} data-generation={view?.generation} data-root={view?.root_id||''}>
      <div className="ls-row"><b>交付记录</b>
        <ConfirmRefresh key={view?.root_id} label="刷新选材" hint={busy?'正在刷新选材':'刷新选材'} disabled={busy}
          description="重新读取交付选材和核验状态，不消耗模型额度。" onConfirm={()=>update()}/></div>
      {view?.root_id&&!view.snapshot_id&&<button type="button" disabled={locked}
        onClick={()=>void update({action:'directory'})}><ArrowLeft/>返回项目目录</button>}
      {message&&<small role="status">{message}</small>}
      {recovery&&<p role="status">{recovery}</p>}
      {error&&<p role="alert">{error}</p>}
      {controller.feedback.summary&&<p role="status">{controller.feedback.summary}</p>}
      {view?.snapshot_id&&<button type="button" disabled={locked} onClick={()=>void update({action:'directory'})}>返回项目目录</button>}
      {view&&!error&&(view.root_id||view.owner?.history.length)?<DeliveryOwner catalog={controller.catalog} key={view.owner?.seen||view.generation}
        view={view} locked={locked} feedback={controller.feedback.inline} download={()=>void controller.download()} confirm={command=>void update(undefined,command)}
        open={snapshot_id=>void update({action:'snapshot',snapshot_id})}/>:null}
      <dialog ref={review} className="ls-inspection ls-review-dialog" aria-label="交付预审" onClose={e=>{if(!e.currentTarget.open)requestReview('')}}>
        <InspectionHeader id={tabs} name="交付预审内容" close="关闭交付预审" select={selectPage}
          labels={ready&&view?['交付预审','关联材料 · '+view.files.length]:['交付预审']} active={active}/>
        <div className="ls-inspection-body" {...panel(0)}>
          {error?<><p role="alert">{error}</p><button type="button" disabled={busy} onClick={()=>void update()}>刷新选材</button></>:
          view?.root_id&&!view.snapshot_id?<>
            <div className="ls-review-tools">
              <h3>{view.root?.filename||'原稿已失效'} <Identifier label="版本" value={view.root_id}/></h3>
              <button type="button" disabled={busy} data-hint="刷新选材" onClick={()=>void update()}><RefreshCw/>刷新选材</button>
              <button type="button" disabled={locked} onClick={()=>void update({action:'directory'})}><ArrowLeft/>返回项目目录</button>
            </div>
            <div className="ls-review-next" data-review-next="" role="status">
              {repairing(view)?<strong>AI 修订进行中 · 可关闭窗口，稍后回来查看</strong>:
                <><strong>{guide?.[0]}</strong><p>{guide?.[1]}</p></>}
              <ReviewRepair key={view.root_id} view={view} disabled={locked} submit={()=>void update(undefined,
                {route:'preflight',body:{action:'revise',root_id:view.root_id,budget:true,interview:'skip'}})}/>
              {view.owner?.can_confirm&&view.preflight?.review_id&&!view.owner.current&&
                <button type="button" className="primary ls-sign-next" disabled={locked} onClick={()=>{
                  review.current?.close()
                  document.getElementById('delivery-owner')?.focus()
                }}>前往创作者签认</button>}
              {view.source&&view.gaps.some(g=>layers[g.location]||g.location==='mechanics')&&<>
                <ReviewRevision key={view.root_id} view={view} disabled={locked}>
                  <ReviewIssues view={view} evidence={evidence}/>
                </ReviewRevision>
                <button type="button" aria-haspopup="dialog" onClick={()=>inspect(view)}>查看机制与各阶段核验</button>
              </>}
              {message&&<small>{message}</small>}
            </div>
            <ExtractionNotice view={view}/>
            {view.prototype?.state==='choice'&&<button type="button" className="primary"
              onClick={()=>selectPage(1)}>选择机制提取依据</button>}
            {!view.eligible&&<ReviewIssues view={view} evidence={evidence}/>}
            {!view.eligible&&view.prototype?.state!=='choice'&&<button type="button" disabled={locked||!view.root}
              onClick={()=>void update({action:'match'})}>重新匹配关联产物</button>}
            {view.eligible&&<div className="delivery-matched" data-eligible="true">
              <b>请核对本次材料</b>
              {view.members.map(f=><small key={f.version_id}>{f.filename} <Identifier label="版本" value={f.version_id}/></small>)}
              {['mechanics','pillars'].map(k=>view.pins[k]&&<small key={k}>{label(k)} <Identifier label="版本" value={view.pins[k].id}/></small>)}
            </div>}
            {(requested||view.preflight?.status!=='passed')&&
              <Preflight key={view.generation+'-'+view.combination_id+'-'+view.preflight?.operation_id}
                view={view} locked={locked} submit={command=>void update(undefined,command)}/>}
            {view.pins.brief&&!view.gaps.some(g=>['gdd','brief'].includes(g.location))&&<>
              {view.gaps.some(g=>g.location==='ux'&&['prepare_ux','complete_stage','replace_or_clear'].includes(g.action))&&
                <button type="button" disabled={locked} onClick={()=>prepare('核对视觉与交互')}>准备补齐本稿的视觉与交互</button>}
              {view.gaps.some(g=>g.location==='narrative'&&['complete_stage','replace_or_clear'].includes(g.action))&&
                <button type="button" disabled={locked} onClick={()=>prepare('创建叙事')}>准备补齐本稿的叙事</button>}
            </>}
            {view.eligible&&view.layers&&<p>{Object.entries(view.layers).map(([k,v])=>k+' '+label(v)).join(' · ')}</p>}
            <button type="button" className="ls-adjust" onClick={()=>{
              selectPage(1)
              document.getElementById(tabs+'-tab-1')?.focus()
            }}>核对或调整关联材料</button>
          </>:<p role="status">正在匹配这份 GDD 的关联材料…</p>}
        </div>
        {ready&&view?.root_id&&<div className="ls-inspection-body ls-review-materials" {...panel(1)}>
          <ReviewMaterials key={view.root_id} {...{view,locked,update,label,describe}}/>
        </div>}
      </dialog>
    </section>
  </>
}
