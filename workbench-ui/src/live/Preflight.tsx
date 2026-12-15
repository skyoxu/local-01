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
export type Interview={id:string;version:number;project_revision:number;status:string;offer:{task_id:string}
  asked?:{id:string;decision:string;suggested_answer:string;answer?:string;status:string}[]
  in_flight?:{status:string;diagnostic?:string;owned:boolean;retry_allowed:boolean;operation_id?:string
    task_id:string;generation:number}}
export type Change={route:'preflight'|'grill'|'question'|'grill-recovery'|'reconcile';body:Record<string,unknown>}
const reasons:Record<string,string>={budget:'尚未确认可用预算。仅复用已有核对结果不会产生调用。',
  coverage:'需要核对的片段超出单次请求上限。请精简或拆分材料后再审。',
  local:'请按下方位置补齐原件和核验证据。',opencode_required:'请先核对本项目的 OpenCode 设置。',
  preflight_unverified:'未能核实全部关联或原文位置。',recheck:'已记下排除依据，请手动复审。',
  uncertain:'部分关联尚无确定结论。请核实原文或针对缺口访谈。',
  outcome_unknown:'原请求结果不明。请核对原回执，不要重发。',pending_receipt:'部分关联仍在核对原回执。',
  model_call_failed:'模型服务未能完成核对。',executor_unavailable:'模型服务不可用。',interrupted:'服务中断，请核对原回执。'}
export function nextStep(state?:Report){
  switch(state?.status){
    case 'running':return '交付预审进行中。请在摘要中查看进度。'
    case 'passed':return '交付预审通过。已登录的用户均可在摘要中核对所见版本并亲自签认 H1。'
    case 'conflict':{
      const f=state.findings.find(i=>i.finding==='conflict'&&!i.exclusion)!
      return '交付预审发现矛盾 · '+f.decision+'。请核对 '+f.left.filename+' 第 '+f.left.line+' 行与 '+f.right.filename+' 第 '+f.right.line+' 行。可在摘要中访谈、修订或有据排除。'
    }
    case 'incomplete':return '交付预审未完成。'+(reasons[state.reason!]||'请检查原任务 · '+state.reason)
    default:return '材料齐全，请在摘要中手动启动交付预审。尚未预审。'
  }
}
type Submit=(action:Change)=>void
export function FindingCard({item,submit}:{item:Finding;submit?:Submit}){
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
    {['offered','declined'].includes(s.status)&&<>
      <small>{s.status==='declined'?'已跳过。':'预审前可针对本次材料访谈。'}访谈会单独请求追问，不改稿、不启动预审。</small>
      <button type="button" onClick={()=>ask('accept',{version_id:root})}>{s.status==='declined'?'重开预审访谈':'接受预审访谈'}</button>
      {s.status==='offered'&&<button type="button" onClick={()=>ask('decline')}>跳过预审访谈</button>}
    </>}
    {s.asked?.map(i=><p key={i.id}>{i.decision}<br/>建议 · {i.suggested_answer}{i.answer&&<small>已回答 · {i.answer}</small>}</p>)}
    {s.status==='paused'&&<button type="button" onClick={()=>ask('resume')}>继续预审访谈</button>}
    {active&&<>
      {q?<><label>你的决定<textarea value={text} onChange={e=>write(e.target.value)}/></label>
        <button type="button" disabled={!text.trim()||/^(c|continue|继续)$/i.test(text.trim())}
          onClick={()=>ask('answer',{question_id:q.id,answer:text})}>记录回答</button></>:
        !flight||['invalid_result','failed','unavailable'].includes(flight.status)?
        <button type="button" onClick={next}>请求本轮追问</button>:<p>追问任务 · {flight.diagnostic||flight.status}</p>}
      {flight?.status==='paused'&&flight.owned&&(flight.retry_allowed?
        <button type="button" onClick={()=>submit({route:'grill-recovery',body:{...recovery,action:'retry_dispatch'}})}>
          已确认未发送，重试原追问</button>:<>
          <small>追问结果未确认。核对原回执不会重新发送。关闭后如需新追问，请另行请求。</small>
          {flight.operation_id&&<button type="button" onClick={()=>submit({route:'reconcile',body:{
            action:'reconcile',operation_id:flight.operation_id,task_id:flight.task_id,generation:flight.generation}})}>
            核对追问回执</button>}
          <label>关闭原因<textarea maxLength={1000} value={reason} onChange={e=>explain(e.target.value)}/></label>
          <button type="button" disabled={!reason.trim()} onClick={()=>submit({route:'grill-recovery',body:{
            ...recovery,action:'close_attempt',reason}})}>关闭本次追问</button>
        </>)}
      <button type="button" onClick={()=>ask('pause')}>暂停并返回预审</button>
    </>}
    {['active','paused','completed'].includes(s.status)&&<button type="button" onClick={()=>ask('end')}>结束访谈，返回预审</button>}
    {s.status==='ended'&&<small>已回到预审。回答已留存，原稿未改动。</small>}
  </section>
}
export function Preflight({view,locked,submit}:{view:DeliveryView;locked:boolean;submit:Submit}){
  const [budget,confirm]=useState(false)
  const s=view.preflight,g=view.interview
  if(!s)return null
  const needs=s.covered<s.pairs
  function review(){
    confirm(false)
    submit({route:'preflight',body:{action:'review',budget:needs&&budget,interview:g?.status==='declined'?'skip':'returned'}})
  }
  return <fieldset id="delivery-preflight" disabled={locked||s.status==='running'} data-review={s.status} tabIndex={-1}>
    <legend>交付预审</legend>
    {s.issues?.map((i,n)=><small key={n}>{i.filename} · {i.location} · {i.actual} · {i.action} <Identifier label="版本" value={i.version_id}/></small>)}
    {view.eligible&&s.reason!=='local'&&<>
      <small>已核实 {s.covered} / {s.pairs} 个关联 · 本次复用 {s.reused||0} 个</small>
      {s.findings.filter(i=>i.finding!=='consistent').map(i=><FindingCard key={i.id} item={i} submit={submit}/>)}
      {s.findings.some(i=>i.finding==='consistent')&&<details><summary>查看一致项与原文</summary>
        {s.findings.filter(i=>i.finding==='consistent').map(i=><FindingCard key={i.id} item={i} submit={submit}/>)}</details>}
      {g&&<Grill key={g.id+g.version} session={g} root={view.root_id!} submit={submit}/>}
      {s.reconcile&&<button type="button" onClick={()=>submit({route:'reconcile',body:{task_id:s.task_id,
        operation_id:s.operation_id,action:'reconcile',generation:0}})}>核对原回执</button>}
      {!s.reconcile&&(!g||!['offered','active'].includes(g.status))&&<>
        {needs&&<label><input type="checkbox" checked={budget} onChange={e=>confirm(e.target.checked)}/>
          我已核实可用预算，允许本次最多一次 OpenCode 合并核对</label>}
        <button className="primary" type="button" onClick={review}>
          {needs?budget?'启动交付预审':'仅本地检查与复用':'手动复审 · 复用有效证据'}</button>
      </>}
    </>}
  </fieldset>
}
