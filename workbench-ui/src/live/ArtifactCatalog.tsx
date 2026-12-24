import {Identifier} from './Identifier.tsx'
// AD-6, ADR-0031, ADR-0035. The paired controller owns project selection and transport.
import {useContext,useEffect,useEffectEvent,useRef,useState} from 'react'
import {ArrowLeft,ChevronRight,FileText,RefreshCw} from 'lucide-react'
import {SummaryTips} from './SummaryTips.tsx'
import {current,title} from './navigation.ts'
import {downloadOriginal,revisionJournal,reuseJournal,verifyOriginal,verifyRevision,withOriginalStatus,
  type Artifact,type Catalog,type Original,type PendingRevision} from './artifacts.ts'
import {ArtifactLineage} from './ArtifactLineage.tsx'
import './artifacts.css'

const statuses={candidate:'候选',draft:'草稿',adopted:'已采用',review:'待复查',signed:'已签认'}
const workflows:Record<string,string>={
  intake:'导入旧稿',recovered:'恢复原件','gds-create-game-brief':'游戏简报','gds-gdd':'游戏设计稿','gds-domain-research':'公开研究',
  'gds-create-narrative':'叙事设计','gds-ux':'视觉与交互','gds-prd':'需求文档','gds-brainstorm-game':'创意发散',
}
const errors:Record<string,string>={
  artifact_read_only:'此稿已锁定，请从所属会话核对工作稿。',
  version_confirmation_required:'创建独立版本需要你先确认。尚未写入。',
  gdd_thread_occupied:'本会话已有 GDD。请在项目成果中打开本会话的工作稿，避免覆盖已有修改。',
  unknown_chat_thread:'此会话已不可用，请重新打开所属会话。',
  artifact_target_required:'请先选定文件名和具体版本。',artifact_changed:'原文已变化，请重新选择文件和版本。',
  artifact_name_conflict:'已有同名文件。请换一个名字，或留空让工作台按保存时间命名。',
  artifact_unavailable:'无法核实此版本的原文和来源，请刷新目录。',invalid_artifact_text:'请输入非空的修订正文。',
  invalid_name:'请填写有效的 .md 文件名。',input_too_large:'修订正文不能超过 64 KiB。',
  invalid_request:'工作台未接受此次保存，请检查文件名和正文后重试。',
  operation_conflict:'此操作已用于另一份修订，请刷新目录核对已存版本。',
}
function message(error:unknown){
  const value=error as {code?:string;message?:string}
  return (value.code&&errors[value.code])||value.message||'无法读取项目成果。'
}
function Description({item}:{item:Artifact}){
  const nav=current()
  const project=nav.projects.find(p=>p.navigation?.project_id===nav.active)
  const thread=project?.navigation?.threads.find(t=>t.thread_id===item.thread_id)
  const origin=thread&&project?title(project,thread):item.thread_id?'来自会话':
    item.task_id?'来自项目任务':'项目原件'
  return <div className="ls-artifact-meta">
    <div><span data-state={item.status}>{statuses[item.status]}</span>{workflows[item.workflow_id]||item.workflow_id}
      {item.publication==='late'&&' · 迟到结果'}</div>
    <div>{item.saved_utc?new Date(item.saved_utc).toLocaleString('zh-CN',{hour12:false}):'保存时间未记录'} · {item.parent?'手工修订':item.executor||item.encoding}</div>
    {item.citation_notice&&<div className="ls-lineage-warning">引用与原检索记录不同，仍可用作参考。</div>}
    {item.origin_status==='unverified'&&<div className="ls-lineage-warning">历史来源待核对</div>}
    <div data-origin={item.thread_id||item.task_id}>{item.parent?'原件来自 ':''}{origin}</div>
    {item.parent&&item.filename!==item.parent.filename&&<div>修订自 {item.parent.filename}</div>}
  </div>
}

type Journal=ReturnType<typeof revisionJournal>
type EditorProps={saving?:(busy:boolean)=>void;assist?:(body:string,change:(value:string)=>void,locked:boolean)=>React.ReactNode;review?:boolean;item:Original;api:Catalog;journal:Journal;prior:PendingRevision|null
  saved:(draft:Artifact)=>void;cancel:()=>void;reset:()=>void}

export function Editor({item,api,journal,prior,saved,cancel,reset,review,assist,saving}:EditorProps){
  const gdd=item.native_name==='gdd.md'
  const [thread]=useState(()=>prior?prior.request.thread_id:gdd?current().thread:null)
  const foreign=gdd&&(!thread||thread!==item.thread_id)
  const confirm=useRef<HTMLDialogElement>(null)
  const [body,change]=useState(prior?.request.markdown??item.markdown)
  const [name,rename]=useState(prior?.request.new_filename??'')
  const [busy,setBusy]=useState(false),[error,fail]=useState('')
  const [pending,remember]=useState(prior)
  const mounted=useRef(true),sending=useRef(false)
  useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false}},[])
  const unchanged=(review||gdd)&&!pending&&body.replace(/\r\n?/g,'\n')===item.markdown.replace(/\r\n?/g,'\n')
  async function submit(approved=false){
    if(sending.current||unchanged)return
    if(!pending&&new TextEncoder().encode(body).byteLength>64*1024){fail(errors.input_too_large);return}
    if(!pending&&name.trim().length>255){fail(errors.invalid_name);return}
    if((gdd||pending?.request.thread_id)&&(current().thread??null)!==(thread??null)){
      fail('已切换会话。请回到原会话保存，当前修改仍在编辑框内。')
      return
    }
    if(foreign){
      fail('请从所属会话的摘要打开当前工作稿。')
      return
    }
    if(!pending&&!approved){
      confirm.current?.showModal()
      return
    }
    const operation=pending??{artifact_id:item.artifact_id,request:{
      filename:item.filename,version_id:item.version_id,sha256:item.sha256,markdown:body,
      operation_id:crypto.randomUUID(),...(gdd&&thread?{thread_id:thread}:{}),...(name.trim()?{new_filename:name.trim()}:{}),
    }}
    const request=operation.request
    try{
      if(!pending)journal.save(operation)
      else if(JSON.stringify(journal.read())!==JSON.stringify(operation))throw new Error('原保存记录已变化，请重新打开摘要。')
    }catch(reason){fail(message(reason));return}
    sending.current=true
    saving?.(true)
    setBusy(true)
    fail('')
    try{
      const {artifact}=await api('revise',request)
      await verifyRevision(operation,artifact)
      if(!mounted.current)return
      journal.clear(request.operation_id)
      saved(artifact)
    }catch(reason){
      if(!mounted.current)return
      const {status,code}=reason as {status?:number;code?:string}
      const rejected=(!pending&&status===400&&['artifact_unavailable','artifact_changed'].includes(code??''))||
        (status===400&&code==='invalid_request')||status&&status>=400&&status<500&&code&&
        ['artifact_read_only','operation_conflict','version_confirmation_required','gdd_thread_occupied','unknown_chat_thread','artifact_name_conflict','invalid_name','invalid_artifact_text','input_too_large','restricted_request'].includes(code)
      if(rejected){
        try{journal.clear(request.operation_id)}
        catch(error){remember(operation);fail(message(error));return}
        remember(null)
        reset()
        fail(message(reason))
      }else{
        remember(operation)
        fail('保存回执待核对。请按原操作重试，不会重复新增。')
      }
    }finally{sending.current=false;if(mounted.current){saving?.(false);setBusy(false)}}
  }
  return <form className="ls-artifact-edit" onSubmit={event=>{event.preventDefault();void submit()}}>
    <dialog ref={confirm} className="ls-version-confirm" aria-label={gdd?"确认修订":"创建新版本"}
      onClose={event=>event.stopPropagation()} onCancel={event=>event.stopPropagation()}>
      <h3>{gdd?"确认保存修改？":"确认创建新版本？"}</h3>
      <p>{gdd?'本版核验和机制提取结果将失效，需重新核验。':
        '将另存一份新版本文档'+(name.trim()?'「'+name.trim()+'」':'，文件名按保存时间生成')+'。'}</p>
      <p>原稿「{item.filename}」和已签认的快照保持不变。</p>
      <div className="ls-row">
        <button type="button" autoFocus onClick={()=>confirm.current?.close()}>取消</button>
        <button type="button" className="primary" disabled={busy} onClick={()=>{
          if(!confirm.current?.open)return
          confirm.current.close()
          void submit(true)
        }}>{gdd?'确认保存':'确认创建'}</button>
      </div>
    </dialog>
    {gdd?<p>更新当前 GDD，保留修订历史和已签认快照。</p>:<>
      <p>另存为草稿，原件及已签版本保持不变。</p>
      <label>新文件名（可选）<input disabled={busy||!!pending} value={name} placeholder="留空按保存时间命名"
        onChange={event=>rename(event.target.value)}/></label>
    </>}
    {assist?.(body,change,busy||!!pending)}
    <label>修订正文<textarea disabled={busy||!!pending} value={body} rows={12} required
      onChange={event=>change(event.target.value)}/></label>
    {pending&&<p role="status">待核对原保存 · <Identifier label="操作编号" value={pending.request.operation_id}/></p>}
    {error&&<p role="alert">{error}</p>}
    <div className="ls-row">
      <button type="button" disabled={busy||!!pending} onClick={cancel}>{assist?'返回核验':review?'返回预审':'取消'}</button>
      <button className="primary" disabled={busy||unchanged||!body.trim()}>{busy?'正在保存…':pending?'核对原保存':gdd?'保存修改':'保存新版本'}</button>
    </div>
  </form>
}

function savedOperation(journal:Journal){
  try{return {pending:journal.read(),issue:''}}
  catch(error){return {pending:null,issue:message(error)}}
}

export function ArtifactCatalog({thread,prepared}:{thread?:string|null;prepared?:()=>void}){
  const [{api,journal,workspace,project}]=useState(()=>{
    const nav=current()
    return {api:nav.artifacts,journal:revisionJournal(nav.journalWorkspace,nav.active!),workspace:nav.journalWorkspace,project:nav.active!}
  })
  const [{pending,issue},sync]=useState(()=>savedOperation(journal))
  useEffect(()=>{
    const reload=()=>sync(savedOperation(journal))
    document.addEventListener('local01-artifacts',reload)
    return ()=>document.removeEventListener('local01-artifacts',reload)
  },[journal])
  const [copied,markCopied]=useState('')
  const reset=()=>{markCopied('');sync(savedOperation(journal))}
  const [items,update]=useState<Artifact[]|null>(null),[rejected,warn]=useState(0)
  const [detail,show]=useState<Original|null>(null),[editing,edit]=useState(false)
  const [reading,wait]=useState(false),[problem,fail]=useState(''),[notice,announce]=useState('')
  const listSeq=useRef(0),readSeq=useRef(0)
  const fresh=useRef<{list:number;item:Artifact}|null>(null)
  const listed=useRef<{list:number;items:Artifact[]}|null>(null)
  const signal=useContext(SummaryTips)
  const [refreshing,setRefreshing]=useState(false)
  async function refreshList(){
    const seq=++listSeq.current
    try{
      const result=await api('list')
      if(seq!==listSeq.current)return
      const read=fresh.current
      const rows=result.artifacts.map(item=>read?.list===seq&&read.item.version_id===item.version_id&&
        read.item.sha256===item.sha256?read.item:item)
      listed.current={list:seq,items:rows}
      update(rows)
      warn(result.unverified_count)
      fail('')
      return ''
    }catch(error){if(seq===listSeq.current){fail(message(error));return message(error)}}
  }
  async function refresh(manual=false){
    if(manual){setRefreshing(true);signal('catalog')}
    const requests=[refreshList()]
    const seq=listSeq.current
    if(detail&&!editing)requests.push(open(detail))
    const results=await Promise.all(requests)
    if(!manual)return
    setRefreshing(false)
    if(seq!==listSeq.current)return
    const problem=results.find(Boolean)
    if(problem){fail(problem);signal('catalog',problem)}
    else if(results.every(value=>value===''))signal('catalog','项目成果已刷新','success')
  }
  const autoRefresh=useEffectEvent(()=>void refresh())
  useEffect(()=>{
    autoRefresh()
    document.addEventListener('local01-artifacts',autoRefresh)
    return ()=>{listSeq.current++;document.removeEventListener('local01-artifacts',autoRefresh)}
  },[thread])
  useEffect(()=>()=>{readSeq.current++},[])
  async function open(item:Artifact,saved=false,recover=false){
    const seq=++readSeq.current,list=listSeq.current
    wait(true)
    fail('')
    announce('')
    try{
      const {artifact}=await api('read',{version_id:item.version_id})
      await verifyOriginal(item,artifact)
      if(seq!==readSeq.current)return
      if(listed.current&&listed.current.list>list&&!saved){
        const latest=withOriginalStatus(artifact,listed.current.items)
        if(!latest)throw new Error('目录已变化，请重新选择文件和版本。')
        show(latest)
      }else{
        const {markdown:_,lineage,original_base64,text_sha256,...metadata}=artifact
        fresh.current={item:metadata,list}
        update(old=>old?.some(row=>row.version_id===metadata.version_id)
          ?old.map(row=>row.version_id===metadata.version_id?metadata:row):[metadata,...(old||[])])
        show(artifact)
      }
      edit(recover)
      if(saved)announce(artifact.native_name==='gdd.md'?'已保存并核对本次修改。':'已保存并核对新版本。')
      return ''
    }catch(error){if(seq===readSeq.current){fail(message(error));return message(error)}}
    finally{if(seq===readSeq.current)wait(false)}
  }
  async function download(item:Original){
    const seq=readSeq.current,epoch=current().generation
    const active=()=>seq===readSeq.current&&current().active===project&&current().generation===epoch
    fail('')
    try{await downloadOriginal(api,item,active)}
    catch(error){if(active())fail(message(error))}
  }
  function startEdit(){
    // Keep the selected, verified copy. A detail read started before this click cannot close the editor.
    readSeq.current++
    wait(false)
    edit(true)
    announce('')
  }
  function saved(item:Artifact){
    listSeq.current++ // A list started before this acknowledgment can omit the new version.
    edit(false)
    show(null)
    reset()
    if(item.native_name==='gdd.md')document.dispatchEvent(new CustomEvent('local01-artifacts'))
    void open(item,true)
  }
  const belongs=(row:Artifact)=>!row.thread_id||row.thread_id===thread||row.native_name==='domain-research.md'
  const visible=items?.filter(row=>belongs(row)&&(!row.edition_head||row.version_id===row.edition_head))
  const archive=items?.filter(row=>belongs(row)&&row.edition_head&&row.version_id!==row.edition_head)??[]
  const selected=detail&&items&&withOriginalStatus(detail,items)
  const working=selected&&['brief.md','gdd.md'].includes(selected.native_name)
  const parent=pending&&items?.find(item=>item.version_id===pending.request.version_id&&
    item.filename===pending.request.filename&&item.sha256===pending.request.sha256&&item.artifact_id===pending.artifact_id)
  return <section className="ls-artifacts" aria-label="项目成果">
    <div className="ls-row"><h3>项目成果{visible&&(visible.length>0||!rejected)&&' · '+visible.length}</h3>
      <button type="button" className="ls-refresh" aria-label="刷新成果目录" data-hint={refreshing?'正在刷新项目成果':'刷新成果目录'}
        disabled={refreshing} aria-busy={refreshing} onClick={()=>void refresh(true)}><RefreshCw aria-hidden="true"/></button>
    </div>
    {problem&&<p role="alert">{problem}</p>}
    {issue&&<p role="alert">{issue}</p>}
    {pending&&!editing&&<div>
      <p role="status">有一份保存回执待核对 · {pending.request.filename} · <Identifier label="版本" value={pending.request.version_id}/></p>
      {parent&&(!pending.request.thread_id||pending.request.thread_id===thread)?<button type="button" disabled={reading} onClick={()=>void open(parent,false,true)}>恢复待核对的修订</button>:
        items&&<details>
          <summary>请回到原会话核对待保存操作，或取回修订正文</summary>
          <p>原保存可能已生效。退出只会清除此标签页的待核对记录，请先复制正文和操作编号。</p>
          <code>{pending.request.operation_id}</code>
          <textarea readOnly aria-label="待核对的修订正文" value={pending.request.markdown}/>
          <label><input type="checkbox" checked={copied===pending.request.operation_id}
            onChange={e=>markCopied(e.target.checked?pending.request.operation_id:'')}/>我已保留正文和操作编号</label>
          <button type="button" disabled={reading||copied!==pending.request.operation_id} onClick={()=>{
            if(reading||copied!==pending.request.operation_id)return
            try{
              journal.clear(copied)
              reset()
              announce('已退出本次核对，未重新提交。原保存结果仍需核实。')
            }catch(error){fail(message(error))}
          }}>退出本次核对</button>
        </details>}
    </div>}
    {notice&&<p role="status">{notice}</p>}
    {rejected>0&&<p role="status">{rejected} 组记录待核对。请检查任务回执、原件和配套文件是否齐全，再刷新目录。</p>}
    {reading&&<p role="status">正在核对原文…</p>}
    {detail?<article data-version={detail.version_id}>
      {!editing&&<button className="ls-row" onClick={()=>{readSeq.current++;wait(false);show(null);announce('')}}><ArrowLeft/>全部版本</button>}
      <h4>{detail.filename}</h4>
      {selected&&<Description item={selected}/>}

      {editing?<Editor item={detail} api={api} journal={journal} prior={pending} reset={reset}
        saved={saved} cancel={()=>{
          // Edits suppress live detail refresh. Never restore stale lineage after cancelling.
          edit(false)
          show(null)
          if(selected)void open(selected)
        }}/>:
        selected?<>{working?<p role="status">{selected.thread_id===thread&&thread?'请在摘要的工作版本中查看当前稿和保存历史。':'历史原件，只读。'}</p>:selected.edition_head&&selected.edition_head!==selected.version_id?
          <p role="status">历史修订，只读。请在当前工作稿上继续修改。</p>:selected.publication!=='original'&&
          <button className="primary" disabled={!!pending||!!issue} onClick={startEdit}>修订此版本</button>}
          <button type="button" disabled={reading} onClick={()=>void download(selected)}>下载此版本</button>
          <pre aria-label="版本原文">{detail.markdown}</pre>
          {!working&&(!selected.edition_head||selected.edition_head===selected.version_id)&&selected.lineage&&<ArtifactLineage key={selected.version_id} item={selected} items={items!} api={api}
            journal={reuseJournal(workspace,project,selected.version_id)} prepared={prepared} linked={next=>{listSeq.current++;readSeq.current++;wait(false);show(next)
              announce('已追加复用记录，原依据保持不变。')}}/>}</>:<p role="status">请刷新目录，重新选择已核实的版本。</p>}
    </article>:<>
      {!items&&!problem&&<p role="status">正在读取项目成果…</p>}
      {items?.length===0&&!rejected&&<p>还没有已保存的成果。</p>}
      {items&&<p>仅已生成并核实的版本可单件下载，未生成的成果请先完成对应步骤。</p>}
      {visible?.map(item=><div className="ls-artifact-entry" key={item.version_id}>
        <button className="ls-artifact" data-version={item.version_id}
        data-sha256={item.sha256} onClick={()=>void open(item)}>
        <div className="ls-row"><FileText/><strong>{item.filename}</strong><ChevronRight/></div>
        <Description item={item}/>
        </button>
        {!!item.edition_id&&archive.some(row=>row.edition_id===item.edition_id)&&<details className="ls-gdd-history">
          <summary>修订历史 · {archive.filter(row=>row.edition_id===item.edition_id).length}</summary>
          {archive.filter(row=>row.edition_id===item.edition_id).map(row=>
            <button type="button" key={row.version_id} data-revision={row.version_id} onClick={()=>void open(row)}>
              {row.saved_utc&&new Date(row.saved_utc).toLocaleString('zh-CN',{hour12:false})}
              {row.status==='signed'?' · 已签认':!row.parent?' · 初稿':''}
              {row.filename!==item.filename&&<small>{row.filename}</small>}
            </button>)}
        </details>}
        <Identifier label={item.edition_id?'修订编号':'版本'} value={item.version_id}/><Identifier label="哈希" value={item.sha256}/>
        {item.task_id&&<Identifier label="任务" value={item.task_id}/>}
      </div>)}
    </>}
  </section>
}
