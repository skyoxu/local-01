// ADR-0031, ADR-0035. Observe the validated task stream without requesting or replaying work.
export type Change = { label:string; project?:string; status:string; key?:string; cursor?:number; baseline?:boolean }
type Item = {time:number;label:string;project?:string;status:string}
type Mark = {status:string;cursor:number}
type Feed = {items:Item[];marks:[string,Mark][];unread:number}
export const captions:Record<string,string>={
  queued:'已排队', starting:'已启动', running:'进行中', stopping:'正在停止',
  completed:'已完成', awaiting_answer:'待回复', paused:'已暂停', retryable:'可重试',
  failed:'失败', cancelled:'已取消', blocked:'受阻', unsent:'确认未发送', unknown:'结果待核对',
}
// Presentation only. Never put a project name, child prompt or attachment in the stored feed.
export function activityText(item:Pick<Item,'label'|'status'>,project?:string){
  const {label,status}=item
  const prefix=project?'「'+project+'」':''
  const pin=/^(取消置顶|置顶)(项目|会话)$/.exec(label)
  if(pin)return prefix+pin[2]+pin[1]+(status==='starting'?'中…':status==='completed'?'完毕':' · '+captions[status])
  const context=prefix?prefix+' · ':''
  if(status==='starting')return context+'正在'+label+'…'
  if(status==='completed'&&/^(创建|打开|新建|提交)/.test(label))return context+'已'+label
  return context+label+' · '+captions[status]
}
const aliases:Record<string,string>={session_ready:'running',pending:'queued',cancelled_unknown:'unknown',
  unavailable:'failed',missing_session:'failed',invalid_result:'failed',stale:'blocked',passed:'completed'}
const active=new Set(['queued','starting','running','stopping'])
export function initialFeed():Feed{return {items:[],marks:[],unread:0}}
export function advance(feed:Feed,change:Change):Feed{
  if(!change || !Object.hasOwn(captions,change.status)&&!Object.hasOwn(aliases,change.status))return feed
  const {key,project,label,cursor=0}=change
  const status=aliases[change.status]||change.status
  let marks=feed.marks
  if(key){
    const id=JSON.stringify([project,key])
    const prior=marks.find(([k])=>k===id)?.[1]
    if(prior&&cursor&&prior.cursor>=cursor)return feed
    if(prior?.status===status&&prior.cursor===cursor)return feed
    marks=[[id,{status,cursor}],...marks.filter(([k])=>k!==id).slice(0,399)]
    // Do not announce old completed tasks on page load or repeat a streaming status.
    if(prior?.status===status||(!prior&&change.baseline&&!active.has(status)))return {...feed,marks}
  }
  const item={time:Date.now(),label,project,status}
  return {marks,items:[item,...feed.items.slice(0,99)],unread:Math.min(100,feed.unread+Number(!active.has(status)))}
}
