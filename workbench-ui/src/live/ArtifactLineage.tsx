import {Identifier} from './Identifier.tsx'
// AD-6, ADR-0031, ADR-0035. Read exact material before an explicit, version-bound reuse.
import {useEffect,useRef,useState} from 'react'
import {ref,sameRef,verifyOriginal,verifyReuse,type reuseJournal,
  type Artifact,type Catalog,type Member,type Original,type Reference,type ReuseRequest} from './artifacts.ts'

type Journal=ReturnType<typeof reuseJournal>
type Props={item:Original;items:Artifact[];api:Catalog;journal:Journal;linked:(item:Original)=>void;prepared?:()=>void}
const errors:Record<string,string>={
  artifact_changed:'文件或版本有变化。请刷新目录，重新核对两份原文。',
  artifact_confirmation_required:'请先核对来源原文是否适用于这份设计稿。',
  artifact_link_denied:'请选择本项目可查验的简报或研究报告。',
  artifact_link_unverified:'复用回执待核对。请检查两份原件后刷新目录。',
  artifact_already_linked:'已记录这条关联，请刷新目录核对。',
  operation_conflict:'此操作已用于另一关联，请重新打开设计稿。',
  artifact_unavailable:'无法查验这份来源，请刷新目录后重新选择。',
}
function feedback(reason:unknown){
  const e=reason as {code?:string;message?:string}
  return e.code&&errors[e.code]||e.message||'无法核对来源，请刷新目录。'
}

function MemberList({label,rows}:{label:string;rows:Member[]}){
  return <div><h5>{label} · {rows.length}</h5>
    {rows.map(member=><div className="ls-lineage-member" key={member.version_id} data-member={member.version_id}>
      <strong>{member.filename}</strong> · {member.native_name}
      <div>版本 · {member.version_id}</div>
      <div>SHA-256 · {member.sha256}</div>
      {member.group_id&&<div>配组 · {member.group_id}</div>}
      {member.source_id&&<div>文件引文 ID · {member.source_id}</div>}
    </div>)}
  </div>
}

function restore(journal:Journal,item:Original){
  try{
    const pending=journal.read()
    if((item.project_id&&item.project_id!==journal.project)||(pending&&!sameRef(item,pending.target))){
      throw new Error(errors.artifact_changed)
    }
    return {pending,issue:''}
  }catch(reason){return {pending:null,issue:feedback(reason)}}
}

export function ArtifactLineage({item,items,api,journal,linked,prepared}:Props){
  const [initial]=useState(()=>restore(journal,item))
  const [preview,show]=useState<Original|null>(null),[selection,select]=useState('')
  const [busy,wait]=useState(false),[error,fail]=useState(''),[notice,note]=useState('')
  const [checked,confirm]=useState(false),[pending,remember]=useState<ReuseRequest|null>(initial.pending)
  const seq=useRef(0),sending=useRef(false)
  useEffect(()=>()=>{seq.current++},[])
  const lineage=item.lineage
  const choices=items.filter(other=>lineage.choices.includes(other.version_id))
  const material=preview&&choices.some(other=>sameRef(other,preview))?preview:null
  async function inspect(row:Reference|null){
    const id=++seq.current
    show(null)
    confirm(false)
    select(row?.version_id||'')
    wait(!!row)
    note('')
    fail('')
    if(!row)return
    try{
      const {artifact}=await api('read',{version_id:row.version_id})
      const source=items.find(other=>sameRef(other,row))
      if(!source)throw new Error(errors.artifact_changed)
      await verifyOriginal(source,artifact)
      if(id===seq.current)show(artifact)
    }catch(reason){if(id===seq.current)fail(feedback(reason))}
    finally{if(id===seq.current)wait(false)}
  }

  function leave(){
    if(!pending)return false
    try{journal.clear(pending)}
    catch(reason){fail(feedback(reason));return false}
    remember(null)
    void inspect(null)
    return true
  }

  useEffect(()=>{
    if(!pending||busy||!sameRef(pending.target,item))return
    const matches=lineage.reuses.filter(row=>row.operation_id===pending.operation_id)
    if(matches.length!==1)return
    try{verifyReuse(pending,matches[0])}
    catch{return}
    if(leave())note('已核对原操作，复用记录已保存。')
  },[pending,busy,item,lineage])

  async function prepare(){
    const id=++seq.current
    fail('')
    wait(true)
    try{
      const {design_id,project_id,base_revision}=item
      const {validation_sha256}=lineage
      if(!validation_sha256)throw new Error(errors.artifact_changed)
      await api('prepareValidation',{design_id,project_id,base_revision,validation_sha256})
      if(id!==seq.current)return
      note('已选中此原件。请在 GDS 工作流中填写校验要求，再点「运行任务」。')
      prepared?.()
    }catch(reason){if(id===seq.current)fail(feedback(reason))}
    finally{if(id===seq.current)wait(false)}
  }

  async function submit(){
    if(sending.current||busy||initial.issue)return
    let request=pending
    if(!request){
      if(!checked||!material||!lineage.can_reuse)return
      request={operation_id:crypto.randomUUID(),target:ref(item),source:ref(material),verified:true}
    }
    if(!sameRef(item,request.target)||(item.project_id&&item.project_id!==journal.project)||
       (material?.project_id&&material.project_id!==journal.project)){fail(errors.artifact_changed);return}
    try{
      if(pending)journal.check(pending)
      else journal.save(request)
    }catch(reason){fail(feedback(reason));return}
    const id=++seq.current
    sending.current=true
    wait(true)
    fail('')
    note('')
    let acknowledged=false
    try{
      const {receipt}=await api('reuse',request)
      acknowledged=true
      verifyReuse(request,receipt)
      const {artifact}=await api('read',{version_id:item.version_id})
      await verifyOriginal(item,artifact)
      const saved=artifact.lineage.reuses.find(row=>row.relation_id===receipt.relation_id)
      if(!saved)throw new Error(errors.artifact_link_unverified)
      verifyReuse(request,saved)
      if(id!==seq.current)return
      journal.clear(request)
      show(null)
      select('')
      confirm(false)
      remember(null)
      linked(artifact)
    }catch(reason){
      if(id!==seq.current)return
      const {status}=reason as {status?:number}
      if(!pending&&!acknowledged&&status&&status>=400&&status<500){
        try{journal.clear(request)}
        catch(error){remember(request);fail(feedback(error));return}
        remember(null)
        fail(feedback(reason))
      }else{
        remember(request)
        fail('尚未核实复用回执。请刷新成果目录，或按原操作核对。')
      }
    }finally{sending.current=false;if(id===seq.current)wait(false)}
  }

  return <section className="ls-lineage" aria-label="核对来源">
    {item.citation_notice&&<p className="ls-lineage-warning">引用与原检索记录不同，请自行辨别。仍可用作设计参考。</p>}
    {item.origin_status==='unverified'&&<p className="ls-lineage-warning">
      历史来源待核对。请保留原件，并为设计稿补充可查验的简报或研究依据。</p>}
    {item.publication==='original'&&item.design_id&&
      <button className="primary" disabled={busy||!!pending} onClick={()=>void prepare()}>按原文直接核验</button>}
    <details><summary>版本与来源</summary>
      <div>项目 ID · {item.project_id}</div><div>逻辑产物 ID · {item.artifact_id}</div>
      <div>原生文件名 · {item.native_name}</div>
      <div>版本 ID · {item.version_id}</div><div>SHA-256 · {item.sha256}</div>
      <div>工作流 · {item.workflow_id}</div>
      {item.task_id&&<div>来源任务 · {item.task_id}</div>}
      {item.operation_id&&<div>保存操作 · {item.operation_id}</div>}
      {item.parent&&<div>上个版本 · {item.parent.version_id}</div>}
      {lineage.gdd_version_id&&<div>所属 GDD 版本 · {lineage.gdd_version_id}</div>}
      <MemberList label="本次保存" rows={lineage.members}/>
      <MemberList label="保存时的来源" rows={lineage.sources}/>
    </details>
    {lineage.sources.length>0&&<div>
      <h5>保存时的来源 · {lineage.sources.length}</h5>
      {lineage.sources.map(source=><button type="button" key={source.version_id} disabled={busy||!!pending}
        data-source={source.version_id} onClick={()=>void inspect(source)}>
        {source.filename}</button>)}
    </div>}
    {lineage.unverified_count>0&&<p role="alert">{lineage.unverified_count} 条关联待核对，请补齐原件后刷新目录。</p>}
    {lineage.can_reuse&&<>
      <h5>核实后追加 · {lineage.reuses.length}</h5>
      {lineage.reuses.map(row=><div className="ls-reuse-record" data-relation={row.relation_id}
        data-source={row.source.version_id} key={row.relation_id}>
        <button type="button" disabled={busy||!!pending} onClick={()=>void inspect(row.source)}>
          {row.source.filename}</button>
        <Identifier label="版本" value={row.source.version_id}/>
        <div>{new Date(row.verified_utc).toLocaleString('zh-CN',{hour12:false})} · <Identifier label="操作编号" value={row.operation_id}/></div>
      </div>)}
      {initial.issue&&<p role="alert">{initial.issue}</p>}
      <label>核对其他来源
        <select disabled={busy||!!pending||!!initial.issue} value={material?selection:''}
          onChange={event=>void inspect(choices.find(other=>other.version_id===event.target.value)??null)}>
          <option value="">请选择简报或研究报告</option>
          {choices.map((row,index)=><option key={row.version_id} value={row.version_id}>
            {row.filename} · {row.native_name==='brief.md'?'简报':'研究'} · 候选 {index+1}
            {row.status==='draft'?' · 草稿':''}</option>)}
        </select>
      </label>
      {!choices.length&&<p>暂无其他可核对版本。可先保存一份简报或研究报告。</p>}
    </>}
    {notice&&<p role="status">{notice}</p>}
    {busy&&<p role="status">正在核对…</p>}
    {error&&<p role="alert">{error}</p>}
    {preview&&<div className="ls-source-preview" data-preview={preview.version_id}>
      <h5>{preview.filename}</h5><Identifier label="版本" value={preview.version_id}/>
      <Identifier label="哈希" value={preview.sha256}/>
      <pre aria-label="来源预览">{preview.markdown}</pre>
      {material&&!initial.issue&&<>
        <label><input type="checkbox" checked={checked} disabled={busy||!!pending}
          onChange={event=>confirm(event.target.checked)}/>我已核对原文，确认此来源适用于 {item.filename}</label><Identifier label="目标版本" value={item.version_id}/>
        <p>只给当前版本追加关联，保留原依据和草稿状态。</p>
        {!pending&&<button className="primary" type="button" disabled={!checked||busy}
          onClick={()=>void submit()}>确认复用</button>}
      </>}
      {!pending&&<button type="button" disabled={busy} onClick={()=>void inspect(null)}>取消预览</button>}
    </div>}
    {pending&&<p role="status">待核对原操作 · {pending.source.filename} <Identifier label="操作编号" value={pending.operation_id}/><Identifier label="版本" value={pending.source.version_id}/></p>}
    {pending&&<div className="ls-row">
      <button className="primary" type="button" disabled={busy} onClick={()=>void submit()}>核对原操作</button>
      <button type="button" disabled={busy} onClick={leave}>离开核对</button>
    </div>}
  </section>
}
