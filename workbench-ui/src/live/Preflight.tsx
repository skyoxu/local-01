import {Identifier} from './Identifier.tsx'
// AD-7/9/11, ADR-0031/32/35. Explicit user commands only. Polling reads the tree.
import {useState} from 'react'
import type {DeliveryView} from './Delivery.tsx'

type Passage={filename:string;version_id:string;line:number;excerpt:string;evidence?:string}
type Finding={id:string;finding:string;decision:string;reason:string;action:string;left:Passage;right:Passage
  exclusion?:{quote:string;reason:string;offset?:number;line?:number}}
export type Report={status:string;reason?:string;pairs:number;covered:number;requested?:number;reused?:number
  findings:Finding[];review_id?:string;operation_id?:string;task_id?:string;reconcile?:boolean
  issues?:{filename:string;version_id:string;location:string;actual:string;action:string}[]}
type InterviewQuestion={id:string;decision:string;impact?:string;suggested_answer:string;answer?:string;status:string
  choices?:string[];answer_options?:{answers:string[];recommended:number}}
export type Interview={id:string;version:number;project_revision:number;status:string;offer:{task_id:string}
  dialogue?:boolean;stop_reason?:string;asked?:InterviewQuestion[]
  in_flight?:{status:string;diagnostic?:string;owned:boolean;retry_allowed:boolean;operation_id?:string
    task_id:string;generation:number}}
export type Change={route:'preflight'|'grill'|'question'|'grill-recovery'|'reconcile';body:Record<string,unknown>}
const reasons:Record<string,string>={budget:'尚未确认可用预算。仅复用已有核对结果不会产生调用。',
  coverage:'需要核对的片段超出单次请求上限。请精简或拆分材料后再审。',
  local:'打开「交付预审」查看具体文件，补齐原件和核验证据。',opencode_required:'请先核对本项目的 OpenCode 设置。',
  preflight_unverified:'未能核实全部关联或原文位置。',recheck:'已记下排除依据，请手动复审。',
  uncertain:'部分关联尚无确定结论。请核实原文，再手动复审。',
  outcome_unknown:'原请求结果不明。请核对原回执，不要重发。',pending_receipt:'部分关联仍在核对原回执。',
  model_call_failed:'模型服务未能完成核对。',executor_unavailable:'模型服务不可用。',interrupted:'服务中断，请核对原回执。'}
export function nextStep(state?:Report){
  switch(state?.status){
    case 'running':return '交付预审进行中。点击「交付预审」查看进度。'
    case 'passed':return '交付预审通过。已登录的用户均可在摘要中核对所见版本并亲自签认 H1。'
    case 'conflict':{
      const f=state.findings.find(i=>i.finding==='conflict'&&!i.exclusion)!
      return '交付预审发现矛盾 · '+f.decision+'。请核对 '+f.left.filename+' 第 '+f.left.line+' 行与 '+f.right.filename+' 第 '+f.right.line+' 行。打开「交付预审」核对原文，修订或有据排除。'
    }
    case 'incomplete':return '交付预审未完成。'+(reasons[state.reason!]||'请检查原任务 · '+state.reason)
    default:return '材料齐全，点击「交付预审」核对选材，确认预算后手动启动交付预审。'
  }
}
// ADR-0031/35. A read-only explanation of the same guards used by the service and controls.
export function reviewGuide(view:DeliveryView){
  const s=view.preflight
  if(!view.eligible){
    const gaps=view.gaps
    if(gaps.some(i=>i.actual==='conflicting_extractions'))return ['请确认机制提取依据','有多份可用结果，请选择本次采用的一份。尚未启动预审。']
    const facts=gaps.filter(i=>i.actual==='mechanic_fact_pending').length
    const stages=gaps.filter(i=>/^G[1-4]$/.test(i.location)).map(i=>i.location)
    if(gaps.some(i=>i.actual==='ambiguous'))return ['请选择材料版本','在下方选择标有「有多版」的材料。选齐后再核对是否可以启动预审。']
    if(facts||stages.length)return ['材料待补齐 · 尚未启动预审',
      (facts?'先核对 '+facts+' 条未决机制，明确本版采用的规则和暂不包含的内容。':'')+
      (stages.length?'按下方 '+stages.join('、')+' 的要求补齐依据。':'')+
      '点击「对照清单修订 GDD」，修改后保存当前稿，再核对选材。']
    return ['材料待补齐 · 尚未启动预审','请先按下方清单补齐或重选材料，再点击「重新匹配关联产物」。']
  }
  if(!s)return ['暂未取得预审状态','请刷新选材，核对当前设计稿。']
  if(s.status==='passed'&&s.review_id)return view.owner?.current?
    ['预审通过 · 已签认','关闭窗口后可在摘要单独导出交付包。']:
    ['交付预审通过','请前往创作者签认，核对原件和版本后亲自确认 H1。签认后才能导出。']
  if(s.status==='running')return ['正在核对交付材料','结果会自动更新。可以关闭窗口，稍后点击「交付预审」查看进度。']
  if(s.reconcile)return ['原结果待核实','请点击「核对原回执」查明上次请求结果，不要重复提交。']
  if(s.reason==='local')return ['原件或依据待补齐','请核对下方文件和位置，补充缺失内容或更换材料后再审。']
  if(s.status==='conflict')return ['发现矛盾 · 尚未通过','对照下方两处原文。确有矛盾请修订，适用范围不同可记录排除依据，再手动复审。']
  if(s.status==='incomplete'&&s.reason!=='budget')return ['预审未完成',nextStep(s).replace('交付预审未完成。','')]
  if(s.status==='ready')return ['材料已匹配 · 尚未启动预审',s.covered<s.pairs?'核实预算并勾选授权后，点击「启动交付预审」。也可仅做本地检查与复用。':'点击「手动复审」核对已有证据。']
  return s.covered<s.pairs?
    ['有待核对的内容','核实预算并勾选授权后，点击「启动交付预审」。只做本地检查不会调用模型，未覆盖的内容仍需核对。']:
    ['材料已匹配','点击「手动复审」复用已有证据，核对当前组合。']
}
type Submit=(action:Change)=>void
export function FindingCard({item,submit,children}:{item:Finding;submit?:Submit;children?:React.ReactNode}){
  const [side,choose]=useState<'left'|'right'>('left'),[reason,explain]=useState('')
  const [offset,move]=useState(0)
  const line=Array.from(item[side].excerpt),long=line.length>600
  const quote=long?line.slice(offset,offset+300).join(''):item[side].excerpt
  const labels:Record<string,string>={consistent:'一致',conflict:'矛盾',uncertain:'待核实',preference:'偏好提醒'}
  return <article className="delivery-file" data-finding={item.finding}>
    <b>{item.exclusion?'已记录排除依据':labels[item.finding]} · {item.decision}</b>
    {[item.left,item.right].map((p,i)=><p key={i}><small>{p.filename} · 第 {p.line} 行 <Identifier label="版本" value={p.version_id}/>
      <Identifier label="机制编号" value={p.evidence}/></small>{p.excerpt}</p>)}
    <p>依据 · {item.reason}</p><p>处理 · {item.action}</p>
    {children}
    {item.exclusion?<p>引文{item.exclusion.line&&` · 第 ${item.exclusion.line} 行第 ${(item.exclusion.offset||0)+1} 字起`}「{item.exclusion.quote}」 · {item.exclusion.reason}</p>:submit&&item.finding==='conflict'&&
      <details><summary>有据排除这项矛盾</summary>
        <label>依据原文<select value={side} onChange={e=>{choose(e.target.value as 'left'|'right');move(0)}}>
          <option value="left">第一处</option><option value="right">第二处</option></select></label>
        {long&&<label>引文起始位置（连续 300 字）<input type="number" min={1} max={line.length-299}
          value={offset+1} onChange={e=>move(Math.max(0,Math.min(line.length-300,Math.floor(Number(e.target.value))-1)))}/></label>}
        <p>{quote}</p>
        <label>说明排除理由<textarea value={reason} maxLength={600} onChange={e=>explain(e.target.value)}/></label>
        <button type="button" disabled={!reason.trim()||!quote.trim()} onClick={()=>submit({route:'preflight',body:{action:'exclude',
          id:item.id,side,quote,offset,reason}})}>记录依据，稍后复审</button></details>}
  </article>
}

export const validAnswer=(text:string)=>!!text.trim()&&!/^(c|continue|继续)$/i.test(text.trim())

export function InterviewChoices({question:q,answer,label="预审访谈回答"}:{question:InterviewQuestion;answer:(value:string)=>void;label?:string}){
  // ADR-0043. Keep the saved recommendation paired with its original option set.
  const group=q.answer_options
  const useModel=group&&group.answers.length>=1&&group.answers.every(validAnswer)&&
    Number.isInteger(group.recommended)&&group.recommended>=1&&group.recommended<=group.answers.length
  const options=useModel?group.answers:q.choices??[]
  const preferred=useModel?group.recommended-1:options.indexOf(q.suggested_answer)
  return <>
    <strong>{q.decision}</strong>
    {q.impact&&<small>{q.impact}</small>}
    {options.length>=1&&preferred>=0?<div className="checkpoint-answers" role="group" aria-label={label}>
      {options.map((value,index)=>{
        const recommended=index===preferred
        return <button type="button" key={value} className={recommended?'recommended-answer':undefined}
          aria-label={value} aria-description={recommended?'模型建议':undefined}
          onClick={()=>answer(value)}>
          {recommended&&<strong className="checkpoint-recommended">建议</strong>}
          <span>{value}</span>
        </button>
      })}
    </div>:<p>建议 · {q.suggested_answer}</p>}
  </>
}

function Grill({session:s,root,submit}:{session:Interview;root:string;submit:Submit}){
  const [text,write]=useState('')
  const [reason,explain]=useState('')
  const q=s.asked?.find(i=>i.status==='awaiting_answer')
  const ask=(action:string,fields={})=>submit({route:'grill',body:{action,...fields,stage_task:s.offer.task_id,
    revision:s.project_revision,interview_id:s.id,version:s.version}})
  const next=()=>submit({route:'question',body:{interview_id:s.id,base_revision:s.project_revision,version:s.version}})
  const active=s.status==='active',flight=s.in_flight
  const recovery=flight&&{interview_id:s.id,base_revision:s.project_revision,version:s.version,
    task_id:flight.task_id,generation:flight.generation}
  return <section aria-label="预审访谈">
    {s.status==='offered'&&<button type="button" data-interview-action="continue"
      onClick={()=>ask('accept',{version_id:root})}>进入访谈</button>}
    {s.stop_reason&&<small>{s.stop_reason}原稿未改动，仍需手动复审。</small>}
    {s.status!=='ended'&&s.asked?.filter(i=>i.status!=='awaiting_answer').map(i=>
      <p key={i.id}>{i.decision}{i.answer&&<small>已回答 · {i.answer}</small>}</p>)}
    {s.status==='paused'&&<button type="button" data-interview-action="continue" onClick={()=>ask('resume')}>继续预审访谈</button>}
    {active&&<>
      {q?<>
        <InterviewChoices question={q} answer={answer=>ask('answer',{question_id:q.id,answer})}/>
        <label>你的决定<textarea placeholder="点击选项直接回答，或在这里写自己的想法" value={text}
          onChange={e=>write(e.target.value)}/></label>
        {text.trim()&&<button type="button" data-interview-action="continue" disabled={!validAnswer(text)}
          onClick={()=>ask('answer',{question_id:q.id,answer:text})}>记录回答</button>}</>:
        !flight||['invalid_result','failed','unavailable'].includes(flight.status)?
        <button type="button" data-interview-action="continue" onClick={next}>请求本轮追问</button>:<p>追问任务 · {flight.diagnostic||flight.status}</p>}
      {flight?.status==='paused'&&flight.owned&&(flight.retry_allowed?
        <button type="button" data-interview-action="continue" onClick={()=>submit({route:'grill-recovery',body:{...recovery,action:'retry_dispatch'}})}>
          已确认未发送，重试原追问</button>:<>
          <small>追问结果未确认。核对原回执不会重新发送。关闭后如需新追问，请另行请求。</small>
          {flight.operation_id&&<button type="button" data-interview-action="continue" onClick={()=>submit({route:'reconcile',body:{
            action:'reconcile',operation_id:flight.operation_id,task_id:flight.task_id,generation:flight.generation}})}>
            核对追问回执</button>}
          <label>关闭原因<textarea maxLength={1000} value={reason} onChange={e=>explain(e.target.value)}/></label>
          <button type="button" data-interview-action="end" disabled={!reason.trim()} onClick={()=>submit({route:'grill-recovery',body:{
            ...recovery,action:'close_attempt',reason}})}>关闭本次追问</button>
        </>)}
      <button type="button" data-interview-action="pause" onClick={()=>ask('pause')}>暂停并返回预审</button>
    </>}
    {['active','paused','completed'].includes(s.status)&&<button type="button" data-interview-action="end" onClick={()=>ask('end')}>结束访谈，返回预审</button>}
    {s.status==='ended'&&<small>已回到预审。回答已留存，原稿未改动。</small>}
  </section>
}
export function Preflight({view,locked,submit}:{view:DeliveryView;locked:boolean;submit:Submit}){
  const [budget,confirm]=useState(false)
  const s=view.preflight
  if(!s||!view.eligible&&!s.issues?.some(i=>i.location.includes('/')))return null
  const passed=s.status==='passed',history=view.preflight_history
  const issues=view.issue_interviews??{}
  const canInterview=!s.reconcile&&(s.status==='conflict'||s.status==='incomplete'&&s.reason==='uncertain')
  const needs=s.covered<s.pairs
  function review(){
    confirm(false)
    submit({route:'preflight',body:{action:'review',budget:needs&&budget}})
  }
  return <fieldset id="delivery-preflight" disabled={locked||s.status==='running'} data-review={s.status} tabIndex={-1}>
    <legend>交付预审</legend>
    {s.issues?.filter(i=>view.eligible||i.location.includes('/')).map((i,n)=><small key={n}>
      {i.filename} · {i.actual==='no_design_excerpt'?'未找到可核对的设计正文，请补充内容或更换版本。':i.location+' · '+i.actual}
      <details><summary>检查依据</summary>{i.actual} · {i.action} <Identifier label="版本" value={i.version_id}/></details>
    </small>)}
    {view.eligible&&s.reason!=='local'&&<>
      <small>已核实 {s.covered} / {s.pairs} 个关联 · 本次复用 {s.reused||0} 个</small>
      {s.findings.filter(i=>i.finding!=='consistent').map(i=>{
        const g=canInterview&&!i.exclusion&&['conflict','uncertain'].includes(i.finding)&&issues[i.id]
        return <FindingCard key={i.id} item={i} submit={submit}>
          {g&&<Grill key={g.id+g.version} session={g} root={view.root_id!} submit={submit}/>}
        </FindingCard>
      })}
      {s.findings.some(i=>i.finding==='consistent')&&<details><summary>查看一致项与原文</summary>
        {s.findings.filter(i=>i.finding==='consistent').map(i=><FindingCard key={i.id} item={i} submit={submit}/>)}</details>}
      {!!history?.length&&<details className="ls-preflight-history">
        <summary>预审访谈记录 · {history.length} 条</summary>
        {history.map((item,index)=><p key={index}>{item.decision}
          <small>{item.answer?'已回答 · '+item.answer:'未回答'}</small></p>)}
      </details>}
      {!passed&&s.reconcile&&<button type="button" onClick={()=>submit({route:'reconcile',body:{task_id:s.task_id,
        operation_id:s.operation_id,action:'reconcile',generation:0}})}>核对原回执</button>}
      {!passed&&s.status!=='running'&&!s.reconcile&&!Object.values(issues).some(i=>i.status==='active')&&<>
        {needs&&<label><input type="checkbox" checked={budget} onChange={e=>confirm(e.target.checked)}/>
          我已核实可用预算，允许本次最多一次 OpenCode 合并核对</label>}
        <button className="primary" type="button" onClick={review}>
          {needs?budget?'启动交付预审':'仅本地检查与复用':'手动复审 · 复用有效证据'}</button>
      </>}
    </>}
  </fieldset>
}
