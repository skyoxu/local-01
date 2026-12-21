// ADR-0047. Only join declared state endpoints. No label matching or prerequisite inference.
import type {MechanicReport} from './mechanicRows.ts'

export type Transition={step:number;origin:string;event:string;destination:string;mode:string
  facts:string[];guards:string[];updates:string[]}
export type Link={facts:string[];group:string;ref:string;title:string;lines:number[];abilities:{ref:string;title:string}[]
  basis:string;relation:string;strength:string;signals:string[];reason:string;matched:string}
export type GraphPage={status:string;snapshot_id?:string;catalog_version?:string;edges?:Link[]
  offset?:number;scanned?:number;total?:number;truncated?:boolean}

export function sourceIndex(report:MechanicReport){
  const evidence=report.mechanisms.flatMap(group=>group.facts
    .filter(f=>f.evidence_status==='verified'&&f.status==='explicit'&&f.sources.length)
    .map(f=>({group,f})))
  const facts=new Map(evidence.map(e=>[e.f.id,e]))
  const declared=new Map((report.transitions||[]).filter(s=>s.facts.length&&s.facts.every(id=>facts.has(id))).map(s=>[s.step,s]))
  const from=new Map<number,Move[]>(),first=new Map<number,Move>()
  for(const [number,before,after] of report.witnesses||[]){
    const step=declared.get(number)
    if(!step)continue
    const move={...step,before,after}
    const list=from.get(before)||[]
    list.push(move)
    from.set(before,list)
    if(!first.has(number))first.set(number,move)
  }
  const steps=[...first.values()].sort((a,b)=>a.step-b.step)
  return {facts,steps,from}
}

export type Move=Transition&{before:number;after:number}
export function trace(start:Move,from:Map<number,Move[]>){
  const path=[start]
  while(path.length<3){
    const last=path[path.length-1]
    if(path.some(s=>s.before===last.after))break
    const choices=from.get(last.after)||[]
    if(choices.length!==1)break
    path.push(choices[0])
  }
  return path
}

export function mapLinks(edges:Link[]){
  const byGroup=new Map<string,Link[]>()
  const byFact=new Map<string,Set<string>>()
  const abilities=new Map<string,{title:string;groups:Set<string>}>()
  for(const link of edges){
    const list=byGroup.get(link.group)||[]
    list.push(link)
    byGroup.set(link.group,list)
    for(const a of link.abilities){
      const item=abilities.get(a.ref)||{title:a.title,groups:new Set<string>()}
      for(const fact of link.facts){
        const labels=byFact.get(fact)||new Set<string>()
        labels.add(a.title)
        byFact.set(fact,labels)
      }
      item.groups.add(link.group)
      abilities.set(a.ref,item)
    }
  }
  return {byGroup,abilities,byFact}
}
