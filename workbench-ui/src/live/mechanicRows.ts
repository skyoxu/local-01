// AD-8/10, ADR-0032. Project the pinned report without promoting unverified text into evidence.
type Ref = {name:string; line_text?:string; line:number; excerpt:string}
type Fact = {id:string; kind:string; status:'explicit'|'inferred'|'open'; detail:string|null
  quantity_id?:string|null; sources:Ref[]; evidence_status:string; depends_on:string[]}
export type MechanicReport={result_id:string;mechanisms:{id:string;title:string;facts:Fact[]}[]
    comparison?:{affected?:{id:string;reason:string;dependency?:string}[]}
  quantities?:{id:string;label:string}[]}
const kinds:Record<string,string>={trigger:'触发',condition:'条件',result:'结果',constraint:'限制',exception:'例外',
  feedback:'反馈',scope:'范围',pillar:'支柱',core_loop:'核心循环'}
const labels={explicit:'原文',inferred:'推断',open:'未决'}
const inactive:Record<string,string>={needs_review:'待复核',discarded:'已弃用',withdrawn:'已撤回',historical:'历史记录'}
export const columns=['序号','机制名称','明细名称','明细类型','行号','具体内容','依赖','备注']
export type RuleRow={
  seq:number; group:string; title:string; id:string; kind:string; status:string; type:string
  refs:Ref[]; dependencies:string[]; notes:string; quantity?:string
}
export function ruleRows(report:MechanicReport){
  const rows:RuleRow[]=[]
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
      const notes=[!hidden&&f.detail,quantity&&[quantities.get(quantity),quantity].filter(Boolean).join(' · '),
        change&&(change.dependency?'上版引用变动 · '+change.dependency:'上一稿受影响')].filter(Boolean).join('\n')
      rows.push({...base,seq:rows.length+1,id:f.id,kind:f.kind,status,quantity,
        type:(kinds[f.kind]??f.kind)+' · '+status,refs:hidden?[]:f.sources,dependencies:f.depends_on,notes})
    }
    for(const kind of ['trigger','condition','result','constraint','exception']){
      if(!active.has(kind))rows.push({...base,seq:rows.length+1,id:'',kind,status:'缺失',
        type:kinds[kind]+' · 缺失',refs:[],dependencies:[],notes:''})
    }
  }
  return rows
}

// A dependency points upstream. Reverse it once, then expand each reachable detail only once.
export function dependencyGraph(report:MechanicReport){
  const nodes=new Map(ruleRows(report).filter(row=>row.id).map(row=>[row.id,row]))
  const children=new Map<string,string[]>()
  for(const row of nodes.values()){
    for(const upstream of new Set(row.dependencies)){
      if(!nodes.has(upstream))continue
      if(!children.has(upstream))children.set(upstream,[])
      children.get(upstream)!.push(row.id)
    }
  }
  const roots=[...nodes.values()].filter(row=>!row.dependencies.length&&children.has(row.id))
  return {nodes,children,roots}
}

export type Branch={row:RuleRow;path:string;shared:boolean;cycle:boolean;children:Branch[]}

// Visit in display order. A repeated ID is cyclic only if it is an ancestor on this path.
export function expandTree(graph:ReturnType<typeof dependencyGraph>,root:string,expanded=new Set<string>()){
  const tree:Branch[]=[],paths=new Map<string,string[]>()
  const pending=[{id:root,list:tree,ancestors:[] as number[]}]
  while(pending.length){
    const {id,list,ancestors}=pending.pop()!,row=graph.nodes.get(id)
    if(!row)continue
    const cycle=ancestors.includes(row.seq)
    const lineage=[...ancestors,row.seq],path=lineage.join('/')
    const previous=paths.get(id)||[]
    const shared=!cycle&&previous.length>0
    const branch:Branch={row,path,shared,cycle,children:[]}
    list.push(branch)
    if(cycle)continue
    previous.push(path)
    paths.set(id,previous)
    if(shared&&!expanded.has(path))continue
    const next=graph.children.get(id)||[]
    for(let i=next.length-1;i>=0;i--)pending.push({id:next[i],list:branch.children,ancestors:lineage})
  }
  return {tree,total:paths.size,paths}
}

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
