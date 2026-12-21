// ADR-0031/35. Only enrich choices already authorized by the guide or delivery service.
import type {Artifact} from './artifacts.ts'
import {title,type Navigation} from './navigation.ts'
import type {Gate} from './PrototypeCheck.tsx'
import {label} from './deliveryLabels.ts'

export type Choice={version_id:string;filename:string;sha256?:string;revision?:number
  ready?:boolean;brief_verified?:boolean;pending_stage?:string|null;prototype?:Gate}

export function versionRows<T extends Choice>(choices:T[],items:Artifact[],nav:Navigation){
  const project=nav.projects.find(p=>p.navigation?.project_id===nav.active)
  const threads=project?.navigation?.threads||[]
  const index=new Map<string,Artifact>()
  const sizes=new Map<string,number>()
  for(const item of items){
    if(item.project_id&&item.project_id!==nav.active)continue
    index.set(item.version_id,item)
    if(item.edition_id)sizes.set(item.edition_id,(sizes.get(item.edition_id)||0)+1)
  }
  return choices.map(file=>{
    const item=index.get(file.version_id)
    const source=item&&item.origin_status!=='unverified'&&(!file.sha256||file.sha256===item.sha256)?item:undefined
    const thread=source?.thread_id
    const own=!!thread&&thread===nav.thread
    const match=thread&&threads.find(t=>t.thread_id===thread)
    const name=match&&project?title(project,match):own?'本会话工作稿':thread?'原会话不可见':'历史工作稿'
    const time=Date.parse(source?.saved_utc||'')||0
    const revision=source?.edition_id&&source.edition_head===file.version_id?sizes.get(source.edition_id):undefined
    return {file,own,name,time,revision,foreign:!!thread&&!own}
  }).sort((a,b)=>Number(b.own)-Number(a.own)||b.time-a.time)
}

export function versionStatus(file:Choice,gate=file.prototype){
  if(file.pending_stage)return ['warning','待核对 · '+label(file.pending_stage)]
  if(gate?.state==='blocked')return ['blocked','查看阻塞问题 · '+gate.blockers]
  if(gate?.state==='waiting')return ['warning','需要重新核验']
  if(gate?.state==='choice')return ['warning','多份提取结果可用 · 请选择']
  if(gate?.state==='warning')return ['warning','待验证 · '+gate.warnings]
  if(gate?.state==='ready')return ['ok','核验通过']
  if(file.ready===false)return ['warning',file.brief_verified===false?'待核对简报':'待完善内容']
  if(file.ready)return ['neutral','创作资料齐备']
  if(file.pending_stage===null)return ['neutral','可选作预审依据']
  return []
}
