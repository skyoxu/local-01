// ADR-0047. Only join declared state endpoints. No label matching or prerequisite inference.
import type {MechanicReport} from './mechanicRows.ts'

export type Transition={step:number;origin:string;event:string;destination:string;mode:string
  facts:string[];guards:string[];updates:string[]}
export type Link={group:string;ref:string;title:string;lines:number[];abilities:{ref:string;title:string}[]
  basis:string;relation:string;strength:string;signals:string[];reason:string;matched:string}
export type GraphPage={status:string;snapshot_id?:string;catalog_version?:string;edges?:Link[]
  offset?:number;scanned?:number;total?:number;truncated?:boolean}

export function sourceIndex(report:MechanicReport){
  const evidence=report.mechanisms.flatMap(group=>group.facts
    .filter(f=>f.evidence_status==='verified'&&f.status==='explicit'&&f.sources.length)
    .map(f=>({group,f})))
  const facts=new Map(evidence.map(e=>[e.f.id,e]))
  const steps=(report.transitions||[]).filter(s=>s.facts.length&&s.facts.every(id=>facts.has(id)))
  const from=new Map<string,Transition[]>()
  for(const step of steps){
    const list=from.get(step.origin)||[]
    list.push(step)
    from.set(step.origin,list)
  }
  return {facts,steps,from}
}

export function trace(start:Transition,from:Map<string,Transition[]>){
  const path=[start]
  while(path.length<3){
    const last=path[path.length-1]
    if(last.destination===start.origin)break
    const choices=(from.get(last.destination)||[]).filter(s=>!path.includes(s))
    // Do not pick a winner at a fork.
    if(choices.length!==1)break
    path.push(choices[0])
  }
  return path
}

export function mapLinks(edges:Link[]){
  const byGroup=new Map<string,Link[]>()
  const abilities=new Map<string,{title:string;groups:Set<string>}>()
  for(const link of edges){
    const list=byGroup.get(link.group)||[]
    list.push(link)
    byGroup.set(link.group,list)
    for(const a of link.abilities){
      const item=abilities.get(a.ref)||{title:a.title,groups:new Set<string>()}
      item.groups.add(link.group)
      abilities.set(a.ref,item)
    }
  }
  return {byGroup,abilities}
}
