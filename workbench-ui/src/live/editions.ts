// ADR-0055. A working version is a thread, not a saved document ID or a display name.
import type {Artifact,Target} from './artifacts.ts'

export type Edition={
  thread_id:string;sequence:number;title?:string|null
  needs_brief_confirmation?:boolean
  brief:string|null;gdd:string|null;brief_history:string[];gdd_history:string[]
}
export type Create={action:'create';operation_id:string;title:string;source:Pick<Edition,'thread_id'|'brief'|'gdd'>|null}
export type Save=Target&{operation_id:string;thread_id:string}&(
  {action:'edit';markdown:string}|{action:'restore';restore_id:string}
)
export type Kind='brief'|'gdd'
export type Directory={versions:Edition[];artifacts:Artifact[]}
export const editionLabel=(v:Edition)=>'V'+v.sequence+(v.title?' · '+v.title:'')
export const copySource=(v?:Edition)=>v?{thread_id:v.thread_id,brief:v.brief,gdd:v.gdd}:null
export function documents(directory:Directory,thread:string,kind:Kind){
  const version=directory.versions.find(v=>v.thread_id===thread)
  if(!version||!version[kind])return
  const find=(id:string)=>directory.artifacts.find(a=>a.version_id===id)
  const head=find(version[kind])
  if(!head)return
  const history=(kind==='brief'?version.brief_history:version.gdd_history).slice(0,10).map(find)
    .filter((item):item is Artifact=>!!item&&item.version_id!==head.version_id)
  return {version,head,history,locked:kind==='brief'&&!!version.gdd,kind}
}
