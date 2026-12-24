// AD-6, ADR-0031, ADR-0035. Text in a composer is never a version reference.
export type Target = {version_id:string;filename:string;sha256:string}
export type Reference = Target & {artifact_id:string}
export type Member = Reference & {native_name:string;group_id:string|null;source_id?:string|null}
export type ReuseRequest = {operation_id:string;target:Reference;source:Reference;verified:true}
export type ReuseReceipt = Omit<ReuseRequest,'verified'> & {relation_id:string;verified_utc:string}
export type Lineage = {validation_sha256?:string;group_id:string|null;gdd_version_id:string|null;members:Member[];sources:Member[]
  reuses:ReuseReceipt[];unverified_count:number;can_reuse:boolean;choices:string[]}
export type Artifact = Reference & {
  native_name:string;workflow_id:string;task_id:string|null;thread_id:string|null;edition_id?:string;edition_head?:string
  executor:string|null;saved_utc:string|null;parent:Target|null;operation_id:string|null
  project_id?:string;design_id?:string|null;base_revision:number;origin_status?:'unverified';citation_notice?:boolean;encoding?:string
  status:'candidate'|'draft'|'adopted'|'review'|'signed'; publication:'current'|'late'|'manual'|'original'
}
export type Original = Artifact & {markdown:string;lineage:Lineage;original_base64?:string;text_sha256?:string}
export type Revision = Target & {operation_id:string;markdown:string;new_filename?:string;thread_id?:string;confirm_new_version?:true}
type DeliveryReceipt=import('./DeliveryOwner.tsx').Owner['history'][number]
export type Catalog = {
  (action:'kb',body:import('./KnowledgeReview.tsx').Lookup,options:{signal:AbortSignal}):Promise<import('./KnowledgeReview.tsx').Receipt>
  (action:'export',body:{signed:DeliveryReceipt;generation:number;operation_id:string}):Promise<Blob>
  (action:'confirm',body:Record<string,unknown>):Promise<DeliveryReceipt>
  (action:'receipt',body:{operation_id:string}):Promise<{operation_id:string;status:string;receipt?:DeliveryReceipt}>
  (action:import('./Preflight.tsx').Change['route'],body:Record<string,unknown>):Promise<unknown>
  (action:'tree',body:{version_id:string;sha256:string;seen:string}):Promise<{
    version_id:string;filename:string;sha256:string;seen:string;markdown:string}>
  (action:'tree'):Promise<import('./Delivery.tsx').DeliveryView>
  (action:'select',body:{action:string;generation:number;operation_id:string}):Promise<import('./Delivery.tsx').DeliveryView>
  (action:'list'):Promise<{artifacts:Artifact[];unverified_count:number;versions:import('./editions.ts').Edition[]}>
  (action:'revise',body:import('./editions.ts').Create):Promise<{thread_id:string;operation_id:string}>
  (action:'revise',body:import('./editions.ts').Save):Promise<{artifact:Artifact}>
  (action:'read',body:Pick<Target,'version_id'>):Promise<{artifact:Original}>
  (action:'download',body:Reference):Promise<{artifact:Reference;bytes_base64:string}>
  (action:'revise',body:Revision):Promise<{artifact:Artifact}>
  (action:'reuse',body:ReuseRequest):Promise<{receipt:ReuseReceipt}>
  (action:'prepareValidation',body:Pick<Artifact,'design_id'|'base_revision'|'project_id'>&{validation_sha256:string}):Promise<void>
}

export function needsArtifactTarget(text:string) {
  const value=text.normalize('NFKC').split('\n')
    .filter(line=>!/^\s*(?:文件名|filename)\s*:/i.test(line)).join(' ').trim()
  if(/^(?:怎么|如何|为什么|是否|能否讨论|讨论|不要|请问|介绍|解释|分析)/.test(value))return false
  const target=/(?:简报|设计稿|设计文档|需求文档|研究报告|叙事稿|叙事设计|交互设计|视觉设计|文件|原稿|这份稿|产物|成果|\.md\b|\b(?:gdd|prd|brief|research report|ux|document|file)\b)/i
  const request=value.replace(/^(?:(?:请|帮我|麻烦|帮忙|替我|给我|现在|直接|再|把|将)\s*)+/,'')
  if(/^(?:更新|修订|修改|改写|重写|编辑|覆盖|调整)[^，,。!！?]{1,80}(?:需要|要)\s*(?:什么|哪些|多少|哪种|多久)/.test(request))return false
  const action=/^(?:更新|修订|修改|改写|重写|编辑|覆盖|调整|改成|改为)|^.{1,80}(?:(?:更新|修订|修改|改写|重写|编辑|覆盖|调整|改一下)(?:一下|一版|为.*)?[。！!]*$|改成|改为)|^(?:please\s+)?(?:edit|update|revise|rewrite|overwrite)\b/i
  if(/(?:的)?(?:流程|方法|步骤|方式|条件|要点)(?:是|有)?(?:什么|哪些|怎样|如何)[?。]*$/.test(request))return false
  const instruction=/^.{1,80}(?:更新|修订|修改|改写|重写|编辑|覆盖|调整|改)(?:一下|一版)?(?:吧|下)?(?:[,，].+|[!。！]*)$/
  return target.test(request)&&(action.test(request)||instruction.test(request))
}

export function guardArtifactCommands(){
  const forms=['project-chat','project-chat-child'].map(prefix=>{
    const form=document.getElementById(prefix+'-form')!
    const input=document.getElementById(prefix+'-text') as HTMLTextAreaElement
    const note=document.createElement('p')
    note.className='ls-version-prompt'
    note.setAttribute('role','alert')
    const clear=()=>note.remove()
    function guard(event:Event){
      if(prefix==='project-chat-child'&&input.dataset.checkpointReply==='true')return
      if(!needsArtifactTarget(input.value))return
      event.preventDefault()
      event.stopImmediatePropagation()
      note.textContent='尚未发送。请在 Studio 摘要的「项目成果」中选择文件名和具体版本，再点「修订此版本」。'
      input.before(note)
      input.focus()
    }
    form.addEventListener('submit',guard,true)
    input.addEventListener('input',clear)
    return ()=>{form.removeEventListener('submit',guard,true);input.removeEventListener('input',clear);clear()}
  })
  return ()=>forms.forEach(dispose=>dispose())
}

async function digest(bytes:Uint8Array<ArrayBuffer>){
  const value=await crypto.subtle.digest('SHA-256',bytes)
  return Array.from(new Uint8Array(value),n=>n.toString(16).padStart(2,'0')).join('')
}

export function ref({artifact_id,version_id,filename,sha256}:Reference):Reference{
  return {artifact_id,version_id,filename,sha256}
}

export function sameRef(item:Reference,other:Reference){
  return item.version_id===other.version_id&&item.artifact_id===other.artifact_id&&
    item.sha256===other.sha256&&item.filename===other.filename
}

export async function verifyOriginal(item:Artifact,detail:Artifact & {markdown:string;original_base64?:string;text_sha256?:string}) {
  const fail=()=>new Error('原文与所选版本不一致，请刷新成果目录。')
  if(!sameRef(item,detail)||item.publication!==detail.publication||typeof detail.markdown!=='string'||
    item.project_id&&item.project_id!==detail.project_id)throw fail()
  const preview=await digest(new TextEncoder().encode(detail.markdown))
  if(item.publication!=='original'){
    if(preview!==detail.sha256)throw fail()
    return
  }
  if(typeof detail.original_base64!=='string'||!item.encoding||item.encoding!==detail.encoding||
    item.design_id!==detail.design_id||preview!==detail.text_sha256)throw fail()
  const raw=Uint8Array.from(atob(detail.original_base64),ch=>ch.charCodeAt(0))
  if(await digest(raw)!==detail.sha256)throw fail()
}

export function verifyReuse(request:ReuseRequest,receipt:ReuseReceipt){
  if(request.operation_id!==receipt.operation_id||!sameRef(request.target,receipt.target)||
     !sameRef(request.source,receipt.source)||!hex(receipt.relation_id)||!Number.isFinite(Date.parse(receipt.verified_utc))){
    throw new Error('复用回执与所选版本不匹配，请重新打开设计稿核对。')
  }
}

export async function downloadOriginal(api:Catalog,item:Artifact,active:()=>boolean){
  const result=await api('download',ref(item))
  const bytes=Uint8Array.from(atob(result.bytes_base64),ch=>ch.charCodeAt(0))
  if(!sameRef(item,result.artifact)||!bytes.length||await digest(bytes)!==item.sha256){
    throw new Error('下载内容与所选版本不一致，请刷新目录。')
  }
  if(!active())return
  const url=URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}))
  try{
    const link=document.createElement('a')
    link.href=url
    link.download=item.filename
    link.click()
  }finally{setTimeout(()=>URL.revokeObjectURL(url),30000)}
}

export function withOriginalStatus(detail:Original, items:Artifact[]):Original|null{
  const match=items.find(item=>sameRef(item,detail))
  return match?{...detail,...match,markdown:detail.markdown}:null
}

export type PendingRevision={artifact_id:string;request:Revision}
const hex=(value:unknown)=>typeof value==='string'&&/^[0-9a-f]{64}$/.test(value)
const invalid='无法核对本页的原保存记录。请保留当前页面，先检查项目和浏览器会话存储。'
type TabStorage=Pick<Storage,'getItem'|'setItem'|'removeItem'>
const operationId=(value:unknown)=>typeof value==='string'&&/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(value)
const reuseIssue='无法核对本页的复用记录。请检查项目和浏览器会话存储，再重新打开设计稿。'

function validRef(value:Reference){
  return !!value&&Object.keys(value).length===4&&hex(value.version_id)&&hex(value.artifact_id)&&hex(value.sha256)&&
    typeof value.filename==='string'&&!!value.filename.trim()
}

// Store only the two exact version references and operation identity. Never persist source text or authorization.
export function reuseJournal(workspace:string,project:string,version:string,storage?:TabStorage){
  const key='local01.artifact.reuse.'+JSON.stringify([workspace,project,version])
  function read():ReuseRequest|null{
    try{
      if(!workspace||!project||!hex(version))throw new Error()
      const raw=(storage??sessionStorage).getItem(key)
      if(raw===null)return null
      const data=JSON.parse(raw)
      if(data?.workspace===workspace&&data.project===project&&Object.keys(data).length===5&&
        operationId(data.operation_id)&&validRef(data.target)&&data.target.version_id===version&&
        validRef(data.source)&&data.source.version_id!==version){
        return {operation_id:data.operation_id,target:data.target,source:data.source,verified:true}
      }
    }catch{/* Corrupt or foreign data cannot authorize a retry or be replaced by a new operation. */}
    throw new Error(reuseIssue)
  }
  function check(request:ReuseRequest){
    const prior=read()
    if(!prior||prior.operation_id!==request.operation_id||!sameRef(prior.target,request.target)||
      !sameRef(prior.source,request.source))throw new Error(reuseIssue)
  }
  function save(request:ReuseRequest){
    if(read())throw new Error(reuseIssue)
    try{
      const {operation_id}=request,target=ref(request.target),source=ref(request.source)
      if(request.verified!==true||!operationId(operation_id)||!validRef(target)||!validRef(source)||
        target.version_id!==version||source.version_id===version)throw new Error()
      const record=JSON.stringify({workspace,project,operation_id,target,source})
      ;(storage??sessionStorage).setItem(key,record)
      check(request)
    }catch{throw new Error(reuseIssue)}
  }
  function clear(request:ReuseRequest){
    check(request)
    try{
      const session=storage??sessionStorage
      session.removeItem(key)
      if(session.getItem(key)===null)return
    }catch{/* Keep the unresolved operation visible. */}
    throw new Error(reuseIssue)
  }
  return {project,read,save,check,clear}
}

function validPending(value:PendingRevision) {
  const r=value?.request
  return !!r&&Object.keys(value).length===2&&hex(value.artifact_id)&&hex(r.sha256)&&hex(r.version_id)&&
    Object.keys(r).every(k=>['operation_id','filename','version_id','sha256','markdown','new_filename','thread_id','confirm_new_version'].includes(k))&&
    operationId(r.operation_id)&&
    typeof r.filename==='string'&&!!r.filename&&typeof r.markdown==='string'&&!!r.markdown.trim()&&
    (r.new_filename===undefined||typeof r.new_filename==='string')&&
    (r.thread_id===undefined||(!r.new_filename&&/^[a-f0-9]{32}$/.test(r.thread_id)))&&
    (r.confirm_new_version===undefined||(r.confirm_new_version===true&&!!r.thread_id))
}

// One unresolved operation per tab and project. A read never dispatches a request.
export function revisionJournal(workspace:string, project:string, storage?:TabStorage){
  const key='local01.artifact.pending.'+JSON.stringify([workspace,project])
  function read():PendingRevision|null{
    try{
      if(!workspace||!project)throw new Error()
      const raw=(storage??sessionStorage).getItem(key)
      if(raw===null)return null
      const record=JSON.parse(raw)
      if(record?.workspace===workspace&&record.project===project&&validPending(record.pending))return record.pending
    }catch{/* An unreadable prior operation must not be overwritten. */}
    throw new Error(invalid)
  }
  function save(pending:PendingRevision){
    if(!validPending(pending)||read())throw new Error(invalid)
    try{
      const record=JSON.stringify({workspace,project,pending})
      const store=storage??sessionStorage
      store.setItem(key,record)
      if(store.getItem(key)===record)return
    }catch{/* Never dispatch when the recovery copy failed. */}
    throw new Error(invalid)
  }
  function clear(operation:string){
    if(read()?.request.operation_id!==operation)throw new Error(invalid)
    const session=storage??sessionStorage
    session.removeItem(key)
    if(session.getItem(key)!==null)throw new Error(invalid)
  }
  return {read,save,clear}
}

export async function verifyRevision({artifact_id,request}:PendingRevision, draft:Artifact){
  const parent=draft.parent
  if(draft.operation_id!==request.operation_id||draft.artifact_id!==artifact_id||draft.status!=='draft'||
    draft.publication!=='manual'||!hex(draft.version_id)||draft.version_id===request.version_id||
    parent?.version_id!==request.version_id||parent.filename!==request.filename||parent.sha256!==request.sha256||
    (request.thread_id&&request.thread_id!==draft.thread_id)||
    (request.new_filename&&request.new_filename!==draft.filename))throw new Error('保存回执与原操作不匹配。')
  await verifyOriginal(draft,{...draft,markdown:request.markdown})
}
