// AD-8/10, ADR-0032. Project the pinned report without promoting unverified text into evidence.
type Ref = {name:string; line_text?:string; line:number; excerpt:string}
type Fact = {id:string; kind:string; status:'explicit'|'inferred'|'open'; detail:string|null
  quantity_id?:string|null; sources:Ref[]; evidence_status:string; depends_on:string[]}
export type MechanicReport={result_id:string;loop_outline?:{line:number;text:string}[];transitions?:import('./graphLayers.ts').Transition[];transition_total?:number;witnesses?:[number,number,number][];working_gdd?:boolean;
  mechanisms:{id:string;title:string;facts:Fact[]}[]
    comparison?:{affected?:{id:string;reason:string;dependency?:string}[]}
  quantities?:{id:string;label:string}[]}
const kinds:Record<string,string>={trigger:'触发',condition:'条件',result:'结果',constraint:'限制',exception:'例外',
  feedback:'反馈',scope:'范围',pillar:'支柱',core_loop:'核心循环'}
const labels={explicit:'原文',inferred:'推断',open:'未决'}
const inactive:Record<string,string>={needs_review:'待复核',discarded:'已弃用',withdrawn:'已撤回',historical:'历史记录'}
export const columns=['序号','机制名称','明细名称','明细类型','行号','具体内容','依赖','备注']
export type RuleRow={
  seq:number; group:string; title:string; id:string; kind:string; status:string; type:string
  refs:Ref[]; dependencies:string[]; implicitDependencies?:string[]; notes:string; quantity?:string
}
export function ruleRows(report:MechanicReport){
  const rows:RuleRow[]=[]
  // Match workbench.mechanics_revisions.dependent_facts even for reports saved before this viewer.
  // Never promote a consumer, inferred value, or missing parameter into a definition.
  const definitions=new Map<string,string[]>()
  for(const m of report.mechanisms)for(const f of m.facts){
    if(f.kind!=='constraint'||f.status!=='explicit'||!f.quantity_id)continue
    if(!definitions.has(f.quantity_id))definitions.set(f.quantity_id,[])
    definitions.get(f.quantity_id)!.push(f.id)
  }
  const quantities=new Map(report.quantities?.map(q=>[q.id,q.label]))
  const changes=new Map(report.comparison?.affected?.map(a=>[a.id,a]))
  for(const m of report.mechanisms){
    const active=new Set<string>()
    const base={group:m.id,title:m.title}
    for(const f of m.facts){
      const hidden=inactive[f.evidence_status]
      if(!hidden)active.add(f.kind)
      const status=hidden||labels[f.status], change=changes.get(f.id)
      const quantity=!hidden&&f.quantity_id||undefined
      const implicitDependencies=(definitions.get(f.quantity_id||'')||[])
        .filter(id=>id!==f.id&&!f.depends_on.includes(id))
      const notes=[!hidden&&f.detail,quantity&&[quantities.get(quantity),quantity].filter(Boolean).join(' · '),
        change&&(change.dependency?'上版引用变动 · '+change.dependency:'上一稿受影响')].filter(Boolean).join('\n')
      rows.push({...base,seq:rows.length+1,id:f.id,kind:f.kind,status,quantity,
        type:(kinds[f.kind]??f.kind)+' · '+status,refs:hidden?[]:f.sources,dependencies:[...f.depends_on,...implicitDependencies],implicitDependencies,notes})
    }
    for(const kind of ['trigger','condition','result','constraint','exception']){
      if(!active.has(kind))rows.push({...base,seq:rows.length+1,id:'',kind,status:'缺失',
        type:kinds[kind]+' · 缺失',refs:[],dependencies:[],notes:''})
    }
  }
  return rows
}

export const dependencySuffix=(row:RuleRow,id:string)=>row.implicitDependencies?.includes(id)?' · 参数依赖':''
export const dependencyLabel=(row:RuleRow,id:string)=>id+dependencySuffix(row,id)
export const rowName=(r:RuleRow)=>r.id||'未提取到信息'
export function citation(r:RuleRow,i:number,content=false){
  const ref=r.refs[i], prefix=r.refs.length>1?'['+(i+1)+'] ':''
  const file=ref.name&&ref.name.toLowerCase()!=='gdd.md'?ref.name+' · ':''
  return prefix+(content?ref.excerpt:file+ref.line)
}
export function matchesRule(row:RuleRow,query:string){
  return !query||[row.group,row.title,rowName(row),row.type,row.notes,...row.dependencies,
    ...row.refs.flatMap(r=>[r.name,r.line,r.excerpt])].join(' ').toLowerCase().includes(query.trim().toLowerCase())
}

// ADR-0046. Receipt lines outrank fact citations. Only fall back to related passages when neither is available.
type IssueRef={lines?:number[];facts?:string[];fact_ids?:string[];fact_id?:string;mechanic_id?:string}
export function issueSources(issue:IssueRef,rows:RuleRow[],byId:Map<string,RuleRow>){
  const keys=new Set([...(issue.facts||[]),...(issue.fact_ids||[]),...(issue.fact_id?[issue.fact_id]:[])])
  const facts=[...keys].map(id=>byId.get(id)).filter((r):r is RuleRow=>!!r)
  const row=facts[0]||rows.find(r=>r.group===issue.mechanic_id)
  const lines=new Set((issue.lines||[]).filter(n=>Number.isSafeInteger(n)&&n>0))
  const add=(r:RuleRow)=>r.refs.forEach(ref=>lines.add(ref.line))
  if(!lines.size)facts.forEach(add)
  const fallback=!lines.size
  if(fallback)rows.filter(r=>r.group===issue.mechanic_id||facts.some(f=>f.group===r.group)).forEach(add)
  return {row,facts,lines:[...lines],related:fallback&&lines.size>0}
}
