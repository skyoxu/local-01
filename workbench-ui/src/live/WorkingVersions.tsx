// ADR-0031/35/55. Project and editor bindings are captured before reading any original.
import {useEffect,useRef,useState} from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import {X,FileText,LockKeyhole,Link2} from 'lucide-react'
import {current,label,type Project} from './navigation.ts'
import {ref,verifyReuse,verifyOriginal,verifyRevision,type Artifact} from './artifacts.ts'
import {copySource,documents,editionLabel,type Directory,type Edition,type Kind,type Save} from './editions.ts'
import './editions.css'

const names={brief:'游戏简报',gdd:'GDD'}
const errors:Record<string,string>={
  gdd_brief_required:'此版本缺少游戏简报，请查看原稿或选择其他版本。',
  unknown_chat_thread:'会话不可用，请重新选择项目和会话。',
  artifact_changed:'原稿已变化。请保留未保存文字，关闭弹窗并刷新摘要后核对。',
  artifact_unavailable:'无法核实原件，请刷新摘要后重新核对。',
  artifact_read_only:'此稿已锁定，无法修改或恢复。',
  operation_conflict:'原操作与本次提交不一致，请刷新并核对保存结果。',
  invalid_request:'提交未通过，请核对名称、目标和正文。',
  input_too_large:'修订正文不能超过 64 KiB。',
}
const message=(error:unknown)=>{
  const {code,message}=error as {code?:string;message?:string}
  return errors[code??'']||message||'读取版本失败，请刷新后核对。'
}
function sameView(nav:ReturnType<typeof current>){
  const now=current()
  return now.active===nav.active&&now.workspace===nav.workspace&&now.generation===nav.generation&&now.thread===nav.thread
}
export function NewEdition({project,close}:{project:Project;close:(created?:boolean)=>void}){
  const [nav]=useState(current)
  const [items,show]=useState<Edition[]>()
  const [source,choose]=useState(''),[error,fail]=useState(''),[busy,wait]=useState(false)
  const pending=useRef(false)
  const selected=items?.find(v=>v.thread_id===source)
  useEffect(()=>{
    let active=true
    if(!nav.active||nav.active!==project.navigation?.project_id){fail('请重新打开项目。');return}
    nav.artifacts('list').then(result=>{
      if(active)show(result.versions.filter(item=>item.brief||item.gdd))
    }).catch(error=>{if(active)fail(message(error))})
    return ()=>{active=false}
  },[nav,project])
  async function create(title:string){
    if(pending.current||!items||source&&!selected?.brief)return
    if(!sameView(nav)){fail('会话已切换，请重新打开新建窗口。');return}
    pending.current=true
    wait(true);fail('')
    const fields={title,source:copySource(selected)}
    const key='local01.edition.create.'+JSON.stringify([nav.journalWorkspace,nav.active,fields])
    try{
      const operation_id=sessionStorage.getItem(key)||crypto.randomUUID()
      sessionStorage.setItem(key,operation_id)
      const receipt=await nav.artifacts('revise',{action:'create',operation_id,...fields})
      if(receipt.operation_id!==operation_id||!/^[a-f0-9]{32}$/.test(receipt.thread_id)||
          receipt.thread_id===source)throw new Error('版本回执不匹配，请核对会话列表。')
      await nav.refresh()
      if(!sameView(nav))throw new Error('已创建版本。会话已切换，请从项目列表打开。')
      const listed=current().projects.find(p=>p.navigation?.project_id===nav.active)
      if(!listed?.navigation?.threads.some(t=>t.thread_id===receipt.thread_id))throw new Error('已创建版本，请刷新会话列表核对。')
      await nav.open(listed,receipt.thread_id)
      sessionStorage.removeItem(key)
      close(true)
    }catch(error){
      fail((error as {code?:string}).code==='artifact_changed'?'来源已变化，请关闭并重新选择复制来源。':message(error))
    }finally{pending.current=false;wait(false)}
  }
  return <Dialog.Root open onOpenChange={open=>{if(!open&&!busy)close()}}><Dialog.Portal>
    <Dialog.Overlay className="ls-shade"/><Dialog.Content className="ls-prompt ls-edition" aria-describedby={undefined}>
      <div className="ls-row"><Dialog.Title>新建版本</Dialog.Title>
        <Dialog.Close disabled={busy} aria-label="关闭"><X/></Dialog.Close></div>
      <p>{label(project)} · 每个版本拥有独立会话。</p>
      <form onSubmit={event=>{event.preventDefault();void create(String(new FormData(event.currentTarget).get('title')).trim())}}>
        <label>版本名称<input aria-label="版本名称" name="title" maxLength={100} placeholder="可选，稍后可重命名" disabled={busy}/></label>
        <label>复制来源<select aria-label="复制来源" value={source} disabled={busy||!items} onChange={e=>choose(e.target.value)}>
          <option value="">空白版本</option>
          {items?.map(v=><option value={v.thread_id} key={v.thread_id} disabled={!v.brief}>
            {editionLabel(v)}{!v.brief?' · 缺少简报，仅供参考':''}
          </option>)}
        </select></label>
        <p role="status">{selected?<>{selected.gdd?'复制游戏简报和 GDD，保留原有的关联核对状态。':'此版本尚无 GDD，仅复制游戏简报。'}
          不带入对话、修订历史、核验和签认记录。</>:'从空白会话开始，不会调用模型。'}</p>
        {error&&<p role="alert">{error}</p>}
        <div className="ls-row"><Dialog.Close type="button" disabled={busy}>取消</Dialog.Close>
          <button type="submit" className="primary" disabled={busy||!items||!!source&&!selected?.brief}>{busy?'正在创建…':'创建版本'}</button></div>
      </form>
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
}

type DocumentSet=NonNullable<ReturnType<typeof documents>>
function Editor({target,close}:{target:DocumentSet;close:(saved?:boolean)=>void}){
  const {version,head,history,locked,kind}=target
  const [nav]=useState(current)
  const [original,load]=useState<string>(),[draft,edit]=useState(''),[preview,show]=useState('')
  const [past,select]=useState<Artifact>()
  const [reading,read]=useState(true),[busy,wait]=useState(false),[error,fail]=useState(''),[confirm,ask]=useState(false)
  const previous=useRef<Save|null>(null),sending=useRef(false)
  useEffect(()=>{
    let active=true
    if(!past&&original!==undefined){read(false);fail('');return}
    const item=past||head
    read(true);fail('')
    nav.artifacts('read',{version_id:item.version_id}).then(async({artifact})=>{
      await verifyOriginal(item,artifact)
      if(!active)return
      if(past)show(artifact.markdown)
      else {load(artifact.markdown);edit(artifact.markdown)}
    }).catch(error=>{if(active)fail(message(error))}).finally(()=>{if(active)read(false)})
    return ()=>{active=false}
  },[past,nav,head])
  const body=past?preview:draft
  const blocked=locked||busy||reading||original===undefined||!body.trim()||(!past&&draft===original)
  async function save(){
    if(blocked||!confirm||sending.current)return
    if(!sameView(nav)||nav.thread!==version.thread_id){fail('会话已切换，请重新核对工作稿。');return}
    if(new TextEncoder().encode(body).byteLength>64*1024){fail(errors.input_too_large);return}
    const {filename,version_id,sha256}=head
    const request:Save=previous.current??{filename,version_id,sha256,operation_id:crypto.randomUUID(),thread_id:version.thread_id,
      ...past?{action:'restore',restore_id:past.version_id}:{action:'edit',markdown:body}}
    previous.current=request
    sending.current=true;wait(true);fail('')
    try{
      const {artifact}=await nav.artifacts('revise',request)
      await verifyRevision({artifact_id:head.artifact_id,request:{...request,markdown:body}},artifact)
      if(!sameView(nav))return
      close(true)
      document.dispatchEvent(new CustomEvent('local01-artifacts',{detail:{thread_id:version.thread_id,kind}}))
      void nav.refresh().catch(()=>{})
    }catch(error){
      const status=(error as {status?:number}).status
      if(status&&status>=400&&status<500){previous.current=null;ask(false);fail(message(error))}
      else fail('暂未核实保存回执。可再次确认以核对原操作，或刷新摘要查看结果。')
    }finally{sending.current=false;wait(false)}
  }
  return <Dialog.Root open onOpenChange={open=>{if(!open&&!busy)close()}}><Dialog.Portal>
    <Dialog.Overlay className="ls-shade"/><Dialog.Content className="ls-prompt ls-edition ls-edition-editor" aria-describedby={undefined}>
      <div className="ls-row"><Dialog.Title>{names[kind]} · {editionLabel(version)}</Dialog.Title>
        <Dialog.Close disabled={busy} aria-label="关闭"><X/></Dialog.Close></div>
      <p>{(past||head).filename}</p>
      <label>保存历史<select aria-label="保存历史" disabled={busy||confirm||reading||original===undefined} value={past?.version_id||''}
        onChange={event=>{select(history.find(item=>item.version_id===event.target.value));show('')}}>
        <option value="">当前稿</option>
        {history.map((item,index)=><option key={item.version_id} value={item.version_id}>
          前 {index+1} 次 · {item.saved_utc?new Date(item.saved_utc).toLocaleString('zh-CN',{hour12:false}):item.filename}</option>)}
      </select></label>
      {locked&&<p>已有 GDD，游戏简报只读，不能恢复历史稿。</p>}
      {past&&<p>历史预览 · 恢复时将追加一份修订，当前稿仍会保留。</p>}
      <textarea aria-label="正文" spellCheck={false} readOnly={reading||locked||!!past||confirm||busy||original===undefined}
        value={reading?'':body} placeholder={reading?'正在核对原文…':''} onChange={event=>edit(event.target.value)}/>
      {error&&<p role="alert">{error}</p>}
      {confirm&&<p role="alert">{kind==='gdd'?'本次修改会使原核验和机制提取结果失效，新稿需重新核验。历史签认快照保持不变。':
        '将保存为本会话的新修订，原稿保留。'}</p>}
      <div className="ls-row">
        <button disabled={busy} onClick={()=>confirm&&!previous.current?ask(false):close()}>{locked?'关闭':confirm?'取消确认':'取消'}</button>
        {!locked&&<button className="primary" disabled={blocked} onClick={()=>confirm?void save():ask(true)}>
          {busy?'正在保存…':confirm?past?'确认恢复':'确认保存':past?'恢复此稿':'保存修订'}</button>}
      </div>
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
}
export function EditionSummary({thread}:{thread:string}){
  const [nav]=useState(current)
  const [directory,load]=useState<Directory>(),[target,open]=useState<DocumentSet>(),[error,fail]=useState('')
  const [notice,report]=useState('')
  const [linking,setLinking]=useState(false)
  const sending=useRef(false)
  async function linkBrief(version:Edition){
    if(sending.current||!sameView(nav)||nav.thread!==thread||!directory||!version.needs_brief_confirmation)return
    const brief=documents(directory,thread,'brief')?.head
    const draft=documents(directory,thread,'gdd')?.head
    if(!brief||!draft||brief.thread_id!==thread||draft.thread_id!==thread||
        brief.native_name!=='brief.md'||draft.native_name!=='gdd.md')return
    sending.current=true
    setLinking(true)
    report('')
    const request={thread_id:thread,operation_id:crypto.randomUUID(),verified:true as const,
      source:ref(brief),target:ref(draft)}
    try{
      const {receipt}=await nav.artifacts('reuse',request)
      verifyReuse(request,receipt)
      const data=await nav.artifacts('list')
      if(!sameView(nav))return
      const saved=data.versions.find(v=>v.thread_id===thread)
      if(!saved||saved.brief!==version.brief||saved.gdd!==version.gdd||saved.needs_brief_confirmation!==false){
        report('工作稿已变化，请重新核对当前简报和 GDD。')
      }else report('已确认本版简报与 GDD 的关联。')
      load(data)
    }catch(error){
      if(!sameView(nav))return
      const code=(error as {code?:string}).code
      report(code==='artifact_already_linked'?'这两份稿件已关联。':
        code==='artifact_link_denied'||code==='artifact_changed'?'稿件已变化，请重新核对当前简报和 GDD。':
        '暂时无法核对关联结果，请刷新摘要查看。')
    }finally{
      sending.current=false
      setLinking(false)
      if(sameView(nav))document.dispatchEvent(new CustomEvent('local01-artifacts',{detail:{thread_id:thread,kind:'brief-link'}}))
    }
  }
  useEffect(()=>{
    let sequence=0
    function refresh(){
      const request=++sequence
      nav.artifacts('list').then(data=>{
        if(sequence===request&&sameView(nav)){load(data);fail('')}
      }).catch(error=>{if(sequence===request){load(undefined);fail(message(error))}})
    }
    refresh()
    document.addEventListener('local01-artifacts',refresh)
    return ()=>{sequence++;document.removeEventListener('local01-artifacts',refresh)}
  },[nav])
  const version=directory?.versions.find(v=>v.thread_id===thread)
  if(!version&&!target)return error?<p role="alert">{error}</p>:null
  return <section className="ls-edition-summary" data-edition-thread={thread} aria-label="工作版本">
    {version&&<><strong>{editionLabel({...version,title:current().projects.find(p=>p.navigation?.project_id===nav.active)
      ?.navigation?.threads.find(t=>t.thread_id===thread)?.title||version.title})}</strong>
      {(['brief','gdd'] as Kind[]).map(kind=>{
        const entry=documents(directory!,thread,kind)
        return entry?<button disabled={linking} key={kind} data-document={kind} data-head={entry.head.version_id}
          onClick={()=>{report('');open(entry)}}><FileText/>{names[kind]}{entry.locked&&<LockKeyhole aria-label="只读"/>}</button>:null
      })}
      {!version.brief&&!version.gdd&&<small>本会话暂无工作稿</small>}
      {version.needs_brief_confirmation&&version.brief&&version.gdd&&<>
        <p>请核对上方两份稿件。确认后，本会话的简报将作为当前 GDD 的依据。</p>
        <button type="button" className="ls-brief-link" disabled={linking} onClick={()=>void linkBrief(version)}>
          <Link2 aria-hidden="true"/>{linking?'正在确认…':'确认简报关联'}
        </button>
      </>}
    </>}
    {notice&&<p role="status">{notice}</p>}
    {target&&<Editor target={target} close={saved=>{
      if(saved){load(undefined);report(target.kind==='gdd'?'GDD 已保存，请重新核验。':'简报已保存。')}
      open(undefined)
    }}/>}
  </section>
}
