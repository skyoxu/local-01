// ADR-0031. Keep identity independent of sidebar labels and ordering.
export type Thread = {
  thread_id:string; title?:string; sequence:number; parent_thread_id?:string; pinned?:boolean; last_reply?:string
}
export type Project = {
  name:string; status:string; directory_id?:string; navigation_error?:boolean
  navigation?:{project_id:string;title?:string;pinned?:boolean;threads:Thread[];main_thread_id?:string}
}
export type Navigation = {
  generation:number; workspace:string; journalWorkspace:string; artifacts:import('./artifacts.ts').Catalog
  projects:Project[]; active?:string; selectedName?:string; thread?:string|null
  clearSelection:()=>void
  setRight:(show:boolean)=>void
  open:(project:Project,thread?:string|null)=>Promise<void>
  edit:(project:Project,thread:string|null,action:'pin'|'rename'|'hide',value:string|boolean)=>Promise<void>
}
declare function studioNavigation():Navigation
export const current=()=>studioNavigation()
export const label=(project:Project)=>project.navigation?.title||project.name
export const title=(project:Project,thread:Thread)=>thread.title?.trim().replace(/\s+/g,' ')||
  (thread.thread_id===project.navigation?.main_thread_id?'项目主对话':'新对话')
export const projects=(rows:Project[])=>[...rows].sort((a,b)=>Number(!!b.navigation?.pinned)-Number(!!a.navigation?.pinned))
const time=(t:Thread)=>Date.parse(t.last_reply||'')||0
export const children=(project:Project)=>[...project.navigation?.threads||[]].sort((a,b)=>
  Number(!!b.pinned)-Number(!!a.pinned)||time(b)-time(a)||b.sequence-a.sequence)
export const recent=(rows:Project[])=>rows.flatMap(project=>(project.navigation?.threads||[])
  .filter(thread=>time(thread)>0).map(thread=>({project,thread})))
  .sort((a,b)=>time(b.thread)-time(a.thread)||
    (b.thread.last_reply||'').localeCompare(a.thread.last_reply||'')||a.thread.thread_id.localeCompare(b.thread.thread_id))
