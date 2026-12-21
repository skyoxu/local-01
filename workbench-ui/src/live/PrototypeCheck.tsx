// ADR-0046. Only current source references can target the editor.
import {useState,type ReactNode} from 'react'
import {InspectionEdit,type Target} from './InspectionEdit.tsx'
import type {RevisionEvents} from './useInspectionSession.ts'
import {InspectionTabs} from './InspectionTabs.tsx'
import {MechanicsTable} from './MechanicsTable.tsx'
import {LayeredGraph} from './LayeredGraph.tsx'
import {ruleRows,rowName,issueSources,type MechanicReport,type RuleRow} from './mechanicRows.ts'
import {RuleObservations,type Explanations} from './RuleObservations.tsx'
import {Check,CircleAlert,CircleCheck,Clock3,Layers3,Minus,Route,Waypoints} from 'lucide-react'
import './prototype.css'
import './inspectionOverview.css'

type Problem={code:string;reason?:string;lines?:number[];facts?:string[];fact_ids?:string[];fact_id?:string;mechanic_id?:string;
  path?:string[];truncated?:boolean;values?:Record<string,string|number>;check?:string}
export type Gate={state:string;usable_extractions?:number;layers:Record<string,string>;blockers:number;warnings:number;source_id?:string
  analysis?:Explanations & {steps_total?:number;steps_traversed?:number;states?:number;recovered?:boolean
    targets_total?:number;targets_reached?:number;missing_values?:string[];incomplete?:string[]
    untested_counters?:string[];resource_review?:string[];conflict_method?:string
    depth?:{status:string;states?:number;evaluations?:number;rules?:number;stalls?:number
      shortages?:number;without_exit?:number;conflicts?:number}
    unwitnessed?:{step:number;origin:string;event:string;reason:string;guard?:string}[]
    omitted?:{step:number;reason:string}[];checks:Record<string,string>;scope:string;pending:string[];issues:Problem[];findings:Problem[]}}
type Ref={name:string;sha256:string;line:number;excerpt:string}
type Layers=Record<string,{status:string;applicability?:string;findings?:{status:string;code:string;sources?:Ref[]}[]}>
const titles:Record<string,string>={G1:'文档结构与引用',G2:'数值与单位一致性',G3:'规则分支与场景',G4:'数值叠加与复算',
  B1:'初始化',B2:'循环与恢复',B3:'规则冲突',B4:'必要目标可达性',B5:'运行中软锁',B6:'必要资源'}
const labels:Record<string,string>={pass:'通过',scoped:'已建模范围内通过',not_applicable:'不适用',block:'阻塞',warning:'待验证'}
type Analysis=NonNullable<Gate['analysis']>
const skipped:Record<string,string>={invalid_step:'无法解析规则表达式',unverified_facts:'缺少已核实的原文依据',
  duplicate_update:'同一步多次修改同一变量，结算顺序不明确',incomplete_event:'同一事件有未核实的分支',
  missing_value:'读取时尚未赋值',invalid_value:'变量类型不一致或数值超出范围'}
function checkNote(graph:Analysis,key:string){
  if(graph.scope==='unavailable')return '没有可核实的状态转移记录。'
  if(key==='B6'&&graph.resource_review?.length)return '有 '+graph.resource_review.length+' 个数量未参与决策，请核对持有和使用条件。'
  const d=graph.depth
  if(key==='B2'&&d?.without_exit)return '有 '+d.without_exit+' 个状态没有找到通往已声明出口的路径。'
  if(key==='B5'&&d?.stalls)return '有 '+d.stalls+' 个非终止状态未找到能改变状态的操作。'
  if(key==='B6'&&d?.shortages)return '有 '+d.shortages+' 个停滞状态涉及资源不足。'
  if(key==='B3'&&d?.conflicts)return '同一事件存在不同的确定性结果，请核对条件和优先级。'
  const notes:Record<string,string>={
    B1:'尚未找到从初始状态出发的明确操作。',
    B2:'尚无法确认所有循环都能退出或恢复。',
    B3:'仍有条件或分支未覆盖，无法排除冲突。',
    B4:graph.incomplete?.includes('targets')?'部分必要目标缺少有效引用。':
      graph.targets_total?'已到达 '+graph.targets_reached+' / '+graph.targets_total+' 个必要目标，其余路径尚未证实。':'尚未确认需要到达的目标。',
    B5:'尚无法排除未覆盖路径中途无操作可选的情况。',
    B6:'尚无法确认所有路径上的资源都足以继续。'}
  return notes[key]
}
// ADR-0054. Raw path evidence and the compressed proof use different budgets.
function DepthNote({graph}:{graph:Analysis}){
  const d=graph.depth
  if(!d)return null
  const stopped:Record<string,string>={state_limit:'达到深度检查的状态上限',rule_limit:'达到规则计算上限',
    variable_limit:'变量数量超出安全范围',invalid:'部分转移无法可靠计算',ambiguous:'存在不确定分支',
    open_counter:'起点存在可无限重复的计数操作'}
  return <div data-play-depth=""><div><Layers3 size={16} aria-hidden="true"/>深度检查{d.status==='exhausted'&&<span>已完成遍历</span>}</div><p>
    {d.status==='exhausted'?<>深度检查已遍历 {d.states?.toLocaleString('zh-CN')} 个等价状态，计算 {d.evaluations?.toLocaleString('zh-CN')} 次。
      {d.rules!==graph.steps_traversed&&<>其中触发了 {d.rules} 条规则，路径图保留快速检查的原始记录。</>}
      结论仅适用于当前已建模的规则。</>:
      <>{stopped[d.status]||'深度检查未完成'}，仅保留有依据的单项结论。</>}
  </p></div>
}
function scopedNote(graph:Analysis,key:string){
  const notes:Record<string,string>={B2:'每个可达状态都存在通往合法出口的路径。',
    B3:graph.conflict_method==='static'?'确定性事件没有互相重叠的分支。':'遍历中未发现同一事件产生互斥结果。',
    B4:'已在压缩后的状态中找到全部已声明目标。',
    B5:'每个非终止状态都有改变状态的后续操作。',
    B6:'已声明的资源均有赋值，未发现因资源不足而停滞的状态。'}
  return notes[key]
}
function ReviewTitle({gate,current}:{gate:Gate;current:boolean}){
  const graph=gate.analysis
  const waiting=gate.state==='waiting'
  const Icon=gate.blockers?CircleAlert:waiting?Clock3:CircleCheck
  const pending=graph?.pending.length??0
  const numeric=graph?.findings.filter(row=>row.code==='quantity_conflict').length??0
  const checks=Object.values(graph?.checks??{}).filter(s=>s==='warning').length
  const other=Math.max(0,gate.warnings-pending-numeric-checks)
  const notes=[checks&&`原型待验证 ${checks} 项`,pending&&`未决明细 ${pending} 条`,
    numeric&&`数值提醒 ${numeric} 条`,other&&`其他待验证 ${other} 项`].filter(Boolean)
  return <h3>
    <Icon size={24} aria-hidden="true"/>
    <span>{waiting?(current?'需要重新核验':'历史版本 · 核验资料不完整'):
      gate.blockers?'阻塞问题 · '+gate.blockers:'未发现阻塞问题'}</span>
    {!!notes.length&&<small>{notes.join('　·　')}</small>}
  </h3>
}

function SearchStats({graph}:{graph:Analysis}){
  if(graph.steps_total===undefined&&!graph.depth&&!graph.recovered)return null
  return <div className="ls-search-stats">
    {graph.recovered&&<p>已从本次提取的修补记录恢复状态图，仅按本版已核实的明细复算。</p>}
    {graph.steps_total!==undefined&&<div data-play-progress="">
      <div><Route size={16} aria-hidden="true"/>快速检查<span>走通 {graph.steps_traversed} / {graph.steps_total} 条规则</span></div>
      {!!graph.steps_total&&<progress aria-label="快速检查已走通的规则" value={graph.steps_traversed??0} max={graph.steps_total}/>}
      <p>已探索 {graph.states?.toLocaleString('zh-CN')} 个状态{graph.scope==='limit'?'，达到快速检查上限':''}。</p>
    </div>}
    <DepthNote graph={graph}/>
  </div>
}
function PlayabilityChecks({graph}:{graph:Analysis}){
  const waiting=Object.values(graph.checks).filter(value=>value==='warning').length
  return <div className="ls-review-verdicts">
    <div className="ls-review-label"><h4>原型可执行性</h4>
      {!!waiting&&<small>待验证 {waiting} 项</small>}
    </div>
    <div className="ls-prototype-grid">{Object.entries(graph.checks).map(([key,value])=>{
      const Icon=value==='warning'?Clock3:value==='block'?CircleAlert:value==='observed'?Waypoints:
        value==='not_applicable'?Minus:Check
      return <div key={key} data-check={key} data-tone={value}>
        <span>{titles[key]}</span>
        <b><Icon size={16} aria-hidden="true"/>{value==='observed'?(key==='B1'?'已走通开局':'已找到路径'):labels[value]}</b>
        {value==='scoped'&&<small>{scopedNote(graph,key)}</small>}
        {value==='warning'&&<small>{graph.findings.some(f=>f.code===key&&f.reason==='conflict')?
          '已发现可能冲突的分支，请核对下方路径。':checkNote(graph,key)}</small>}
      </div>
    })}</div>
  </div>
}

function MoreChecks({graph}:{graph:Analysis}){
  return <>
    {!!graph.unwitnessed?.length&&<details data-play-unwitnessed="">
      <summary>查看快速检查未走通的 {graph.unwitnessed.length} 条规则</summary>
      {graph.unwitnessed.map(item=><p key={item.step}>转移规则 #{item.step} · {item.origin} → {item.event} · {
        item.reason==='guard_excluded'?<>按当前提取的规则，进入该状态时无法满足 <code>{item.guard}</code>。</>:
        item.reason==='budget'?'本次计算达到上限，尚未找到路径。':
        item.reason==='uncertain'?'存在未确定的分支，尚无可核实路径。':'当前提取的规则中尚未找到路径。'}</p>)}
      <small>仅解释当前状态模型，建议对照原稿核查触发时机和前置条件。</small>
    </details>}
    {!!graph.untested_counters?.length&&<details data-play-counters="">
      <summary>有 {graph.untested_counters.length} 个计数器发生变化，但未参与条件判断</summary>
      <p>{graph.untested_counters.join('、')}</p>
      <small>若这些数量决定操作是否可用，请核对持有、消耗或解锁条件。仅用于记录的数值可以忽略。</small>
    </details>}
    {!!graph.missing_values?.length&&<p>需要核对首次使用前的取值 · {graph.missing_values.join('、')}</p>}
    {!!graph.omitted?.length&&<details data-play-omitted="">
      <summary>查看 {graph.omitted.length} 条未能完整计算的规则</summary>
      {graph.omitted.map(item=><p key={item.step}>转移规则 #{item.step} · {skipped[item.reason]||'需要核对原文'}</p>)}
    </details>}
  </>
}
const reasons:Record<string,string>={no_start:'初始状态无法执行操作',no_recovery:'进入循环后无法到达声明的出口',
  conflict:'同一状态与事件对应互斥结果',unreachable:'声明的必要目标无法抵达',stuck:'可进入没有后续操作的非终点状态',
  starved:'当前资源不足，无法继续',mechanic_fact_pending:'机制依据待复核',core_action_missing:'缺少可核实的核心操作或结果',
  mechanic_evidence_required:'机制缺少当前依据',mechanic_outcome_required:'结果缺少当前依据',
  quantity_conflict:'数值提醒 · 同一出处对应多个数值编号，不阻塞交付预审',
  mechanic_passage_pending:'相关原文段落仍待核对',mechanic_evidence_damaged:'原文引用已失效',
  mechanic_prerequisite_pending:'必要依赖尚未核实',dbt_value_conflict:'同一数值的定义与使用不一致',
  missing_rule_rows:'缺少对应规则表',led_result_mismatch:'复算结果与原稿不一致',rt_no_matching_branch:'场景没有可用分支',
  conflicting_applicability:'排除说明与规则冲突',unproven_exclusion:'缺少不适用的依据'}
// ADR-0032/46. Explain the returned rule code without changing its severity or source lines.
const fixes:Record<string,{label:string;hint:string}>={
  missing_dbt_authority:{label:'消费行找不到对应的权威定义',
    hint:'「权威」与「消费」两行须使用相同的参数 ID 和作用域。行号和出处请单独写在「出处」列。'},
  unresolved_rt_entry:{label:'无法解析这条分支规则',
    hint:'核对流程、编号、类型和动作。每个条件写成数值比较，多项用「且」连接，初始状态用分号分隔。将「或」拆成独立分支。'},
  unresolved_led_input_or_operation:{label:'无法复算这一步',
    hint:'直接写数值和单位时，「输入」留空。引用已定义的输入时填写它的编号，数值留空。请同时核对操作和单位。'},
}
type Props={revision:RevisionEvents;message:string;project:string;version:string;filename:string;sha:string;gate?:Gate;layers?:Layers;report?:MechanicReport
  heading:(title:ReactNode)=>ReactNode;recovery?:ReactNode;checks:ReactNode;guide?:ReactNode;footer:ReactNode;empty:ReactNode;current:boolean}
const uniqueHints=(rows:{code:string}[])=>[...new Set(rows.map(row=>fixes[row.code]?.hint).filter(Boolean))]
const unique=(values:number[])=>[...new Set(values)]
export function PrototypeCheck({revision,message,project,version,filename,sha,gate,layers,report,heading,recovery,checks,guide,footer,empty,current}:Props){
  const [target,open]=useState<Target>()
  const [focus,point]=useState<{id:string;seq:number}>()
  const rows=report?ruleRows(report):[]
  const byId=new Map(rows.filter(r=>r.id).map(r=>[r.id,r]))
  const graph=gate?.analysis
  function focuses(candidates:RuleRow[]){
    const result:NonNullable<Target['focuses']>={}
    if(report)for(const row of candidates){
      if(['待复核','已弃用','已撤回','历史记录'].includes(row.status))continue
      const refs=row.refs.length?row.refs:rows.filter(r=>r.group===row.group).flatMap(r=>r.refs)
      for(const line of unique(refs.map(r=>r.line))){
        const choices=result[line]??=[]
        choices.push({label:[row.title,row.id||row.type].join(' · '),
          verified:!!row.id&&report.mechanisms.find(m=>m.id===row.group)?.facts
            .some(f=>f.id===row.id&&f.evidence_status==='verified'&&f.sources.some(r=>r.line===line)),
          focus:{result_id:report.result_id,group:row.group,fact:row.id,kind:row.kind}})
      }
    }
    return result
  }
  function locate(row:RuleRow,issue?:string){
    const refs=row.refs.length?row.refs:rows.filter(r=>r.group===row.group).flatMap(r=>r.refs)
    open({issue:issue||[row.title,rowName(row),row.type,row.notes].filter(Boolean).join(' · '),
      focuses:focuses([row]),lines:unique(refs.map(r=>r.line)),related:!row.refs.length&&!!refs.length})
  }
  function problem(p:Problem,i:number){
    const {facts,row,lines,related}=issueSources(p,rows,byId)
    const title=reasons[p.reason||p.code]||reasons[p.code]||'请核对这条规则'
    return <div key={i} className="ls-rule-issue" data-tone={p.code==='quantity_conflict'?'warning':undefined}>
      <button type="button" disabled={!current} onClick={()=>open({issue:row?title+' · '+row.title:title,lines,related,
        focuses:focuses(facts.length?facts:row?[row]:[])})}>
        {title}{row?' · '+row.title:''}　查看原文{lines.length>1?' · '+lines.length+' 处':''}</button>
      {p.path&&<div>{p.reason==='unreachable'?'起点与不可达目标　'+p.path.join(' ⇏ '):p.path.join(' → ')}{p.truncated?' …':''}</div>}
      {p.values&&<small>{Object.entries(p.values).map(([k,v])=>k+'='+v).join(' · ')}</small>}
      {facts.map(f=><button key={f.id} type="button" data-hint="在依赖关系图中定位"
        onClick={()=>point(old=>({id:f.id,seq:(old?.seq||0)+1}))}>定位明细 #{f.seq}</button>)}
    </div>
  }
  const issues=gate&&<section className="ls-prototype ls-review" data-gate={gate.state}>
    {heading(<ReviewTitle gate={gate} current={current}/>)}
    {Object.entries(gate.layers).map(([key,status])=>{
      if(['pass','not_applicable','waiting'].includes(status))return null
      const problems=layers?.[key]?.findings?.filter(f=>!['pass','not_applicable'].includes(f.status))||[]
      const numeric=(code:string)=>key==='G2'&&code==='dbt_value_conflict'||key==='G4'&&code==='led_result_mismatch'
      const soft=status==='warning'&&problems.some(p=>numeric(p.code))
      const missing=status==='pending'&&layers?.[key]?.applicability==='unknown'&&!problems.length&&
        (key==='G2'||key==='G3'||key==='G4')?key:undefined
      return <div key={key} className="ls-rule-issue" data-tone={status}>
        <b>{titles[key]} · {soft?'数值提醒 · 不阻塞交付预审':status==='warning'?'待验证':'需补齐'}</b>
        {(problems.length?problems:[{code:'',sources:[]}]).map((p,i)=>{
          const refs=p.sources||[],lines=unique(refs.filter(r=>r.sha256===sha&&r.name===filename).map(r=>r.line))
          const external=refs.find(r=>r.sha256!==sha)
          const fix=fixes[p.code]
          const issue=(!soft&&numeric(p.code)&&refs.length?'数值提醒 · ':'')+titles[key]+' · '+(fix?.label||reasons[p.code]||refs[0]?.excerpt?.slice(0,100)||'请补充规则或说明不适用的依据')
          return <button key={i} type="button" disabled={!current} onClick={()=>open({
            pair:p.code==="missing_dbt_authority",issue:fix?issue+'。'+fix.hint:issue,lines,external:external?.name,stage:missing})}>
            {missing?'补充规则或说明不适用 · 可用 AI 辅助':issue+'　'+(lines.length?'第 '+lines.join('、')+' 行':'查看原文')}</button>
        })}
        {uniqueHints(problems).map(hint=><div key={hint}>{hint}</div>)}
      </div>
    })}
    {graph?.issues.map(problem)}
    <div className="ls-review-overview">
      <div className="ls-review-stages">
        <div className="ls-review-label"><h4>文档核验</h4>
          <small>{Object.values(gate.layers).filter(s=>s==='pass').length} 项通过</small></div>
        {checks}
        {graph&&<SearchStats graph={graph}/>}
      </div>
      {graph&&<PlayabilityChecks graph={graph}/>}
    </div>
    {graph&&<div className="ls-review-evidence">
      <h4>核验依据与提醒</h4>
      <MoreChecks graph={graph}/>
      <RuleObservations graph={graph} byId={byId} locate={current?locate:undefined}
        show={current?(lines,issue)=>open({lines,issue}):undefined}/>
      {graph.findings.filter((f:Problem&{status?:string})=>f.status==='warning').map(problem)}
      {!!graph.pending.length&&<details><summary>未决明细 · {graph.pending.length}　随包交付，留待试玩</summary>
        {graph.pending.map(id=>{const row=byId.get(id)
          return row&&<button key={id} type="button" disabled={!current} onClick={()=>locate(row)}>
            #{row.seq} · {row.title} · {row.notes||row.type}</button>})}</details>}
    </div>}
  </section>
  return <>
    <InspectionTabs message={message} count={report?.mechanisms.length} jump={focus?.seq} checks={<>{recovery}{issues}{!gate&&checks}{guide}</>} footer={footer}
      graph={active=>report?<LayeredGraph active={active} key={JSON.stringify([project,version,sha,report.result_id,current,focus?.seq])}
        pin={current&&report.working_gdd?{version,sha,result:report.result_id}:undefined} report={report} start={focus?.id}/>:empty}
      mechanics={report?<MechanicsTable key={report.result_id} report={report} source={{filename,version,hash:sha}}
        edit={current?locate:undefined}/>:empty}/>
    {target&&<InspectionEdit {...{target,project,version,sha}} revision={{saving:revision.saving,saved:draft=>{
      open(undefined);point(undefined);revision.saved(draft)
    }}} dismiss={()=>{revision.saving(false);open(undefined)}}/>}
  </>
}
