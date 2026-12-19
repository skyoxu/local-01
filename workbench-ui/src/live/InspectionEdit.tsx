// ADR-0046. Read the selected original by version. An AI preview never writes an artifact.
import {useLayoutEffect,useRef,useState} from 'react'
import {Editor} from './ArtifactCatalog.tsx'
import {revisionJournal,verifyOriginal,type Original} from './artifacts.ts'
import type {RevisionEvents} from './useInspectionSession.ts'
import {current} from './navigation.ts'
import {KnowledgeReview} from './KnowledgeReview.tsx'
import {MechanicInterview,type Focus} from './MechanicInterview.tsx'

export type Target={focuses?:Record<number,{label:string;focus:Focus;verified?:boolean}[]>;pair?:boolean;stage?:'G2'|'G3'|'G4';issue:string;lines:number[];related?:boolean;external?:string}
type Props={revision:RevisionEvents;target:Target;project:string;version:string;sha:string;dismiss:()=>void}
type Check={layers:Record<string,string>;issues:{stage:string;code:string;lines:number[]}[]}
const attempts=5
type Preview={phase:string;attempt?:number;start?:number;append?:string;replacement?:string;note?:string;check?:Check}
const labels:Record<string,string>={pass:'通过',not_applicable:'不适用',pending:'需补齐',warning:'数值提醒（不阻塞）',issue:'有冲突'}
const advice:Record<string,string>={
  missing_dbt_authority:'消费行找不到对应的权威定义，请对齐参数 ID 和作用域。',
  multiple_dbt_authorities:'同一参数和作用域只能有一条权威定义。',
  dbt_unit_ambiguous:'请统一权威与消费行的单位。',dbt_value_conflict:'权威与消费行的数值不同。',
  unverified_pair:'未核实权威行与消费行的对应关系。',unresolved_rt_entry:'请检查分支条件与动作。',
  unresolved_led_input_or_operation:'请检查输入、操作与单位。'}
function CheckResult({check,attempt}:{check?:Check;attempt?:number}){
  if(!check)return <p>未取得预核验结果，请重新获取建议。</p>
  return <div className="ls-preview-check" data-invalid={!!check.issues.length}>
    <b>保存前预核验{attempt?' · 第 '+attempt+' 次':''}</b>
    <div>{Object.entries(check.layers).map(([k,v])=>k+' '+(labels[v]??'待核对')).join(' · ')}</div>
    {check.issues.map(i=><div key={i.stage}>{i.stage} {i.lines.length?'第 '+i.lines.join('、')+' 行 · ':''}
      {advice[i.code]??'建议仍有待核对的问题，请修改原文或重新获取建议。'}</div>)}
    <small>{!check.issues.length?'仅检查文档规则，不代表机制或交付预审通过。':attempt===attempts?
      '已尝试 5 次，仍未通过预核验。未改动正文，请核对上方问题。':attempt?
      '已停止后续重试，未改动正文。':'这份建议未通过预核验，未改动正文。'}</small>
  </div>
}
const split=(s:string)=>s.split(/\r\n?|\n/)

function Assist({item,target,body,change,locked}:{item:Original;target:Target;body:string;change:(v:string)=>void;locked:boolean}){
  const rows=split(item.markdown),parts=split(body)
  const [line,choose]=useState(target.lines[0]||0)
  const [busy,wait]=useState(false),[result,show]=useState<Preview>()
  const head=useRef<HTMLDivElement>(null),active=useRef(true)
  const [progress,report]=useState<{attempt:number;previous?:Check}>()
  const halted=useRef(false)
  const [stopped,stop]=useState(false)
  const [talk,discuss]=useState(false)
  const [visit,reopen]=useState(0)
  const [choice,pick]=useState(0)
  const options=target.focuses?.[line]||[]
  const focus=options[choice]?.focus
  function leave(){discuss(false);reopen(n=>n+1)}
  function select(n:number,index=0){leave();pick(index);choose(n);show(undefined)}
  function stopRetries(){halted.current=true;stop(true)}
  const stage=line===0?target.stage:undefined
  const candidate=stage?result?.append:result?.replacement
  const exact=rows.join('\n')===parts.join('\n')&&(!!stage||line>0&&!!rows[line-1]?.trim())
  const usable=exact&&result?.check?.issues.length===0
  useLayoutEffect(()=>{active.current=true;return ()=>{active.current=false}},[])
  useLayoutEffect(()=>{if(busy&&(!exact||locked))stopRetries()},[busy,exact,locked])
  useLayoutEffect(()=>{
    if(!line)return
    const area=head.current?.closest('form')?.querySelector('textarea')
    if(!area||!exact)return
    const offset=parts.slice(0,line-1).reduce((n,s)=>n+s.length+1,0)
    area.focus({preventScroll:true})
    area.setSelectionRange(offset,offset+parts[line-1].length)
    const mirror=document.createElement('div')
    const style=getComputedStyle(area)
    Object.assign(mirror.style,{position:'fixed',visibility:'hidden',whiteSpace:'pre-wrap',overflowWrap:'break-word',
      width:area.clientWidth+'px',padding:style.padding,boxSizing:'border-box',font:style.font,lineHeight:style.lineHeight})
    mirror.textContent=area.value.slice(0,offset)+' '
    document.body.append(mirror)
    area.scrollTop=Math.max(0,mirror.offsetHeight-area.clientHeight/3)
    mirror.remove()
  },[line])
  async function suggest(pair=false,interview?:string){
    if(busy||locked||!exact)return
    const api=current().artifacts
    const req={operation_id:crypto.randomUUID(),version_id:item.version_id,sha256:item.sha256,
      line,issue:interview??stage??target.issue.slice(0,590),budget:!pair}
    halted.current=false;stop(false);wait(true);show(undefined)
    try{
      if(pair){
        const reply=await api('preflight',{...req,action:'suggest_pair'}) as Preview
        if(!active.current)return
        if(reply.phase==='unmatched')show({phase:'unmatched',note:'未找到可安全合并的一对旧表记录。请手动核对参数、作用域、数值和出处。'})
        else if(reply.phase==='ready'&&reply.start===line-3&&line>=4&&reply.replacement)
          show({...reply,note:'将第 '+reply.start+'–'+line+' 行改为下表。请确认两条记录指同一参数。'})
        else throw new Error()
        return
      }
      let previous:Check|undefined
      for(let attempt=1;attempt<=attempts;attempt++){
        report({attempt,previous})
        let reply:Preview|undefined
        for(let n=0;n<150;n++){
          if(n)await new Promise(resolve=>setTimeout(resolve,1500))
          if(!active.current||current().active!==item.project_id)return
          try{reply=await api('preflight',{...req,attempt,action:n?'suggest_status':'suggest'}) as Preview}
          catch(err){if(n<3)continue;throw err}
          if(!active.current||current().active!==item.project_id)return
          if(reply.phase!=='writing')break
        }
        if(!reply||reply.phase!=='ready'){
          show({phase:'failed',note:'尚未取得可核对的建议，已停止自动重试。原文未改变。'})
          return
        }
        if(!reply.check?.issues.length||attempt===attempts||halted.current||!(stage?reply.append:reply.replacement)){
          show({...reply,attempt});return
        }
        previous=reply.check
      }
    }catch{show({phase:'failed',note:pair?'无法核实当前版本，原文未修改。':'无法核对本次建议，未修改原文。请检查模型配置或版本。'})}
    finally{report(undefined);wait(false)}
  }
  return <div ref={head} className="ls-assist">
    <strong>{target.issue}</strong>
    {target.external&&<p>引用来自 {target.external}。外部原件只读，请定位本版 GDD 中的引用。</p>}
    {target.related&&<p>没有直接引文，已定位到同一机制的相关段落。</p>}
    {stage&&<p>本项缺少规则表。AI 会参考本版 GDD 提出补充建议，依据不足时会先提问。会先预核验，采纳后追加到正文末尾。</p>}
    {!stage&&!line&&<p>没有直接行号。可在正文手动修改，或先选择要优化的原文行。</p>}
    <div className="ls-row">
      <label>{target.stage?'优化范围':'定位原文行'} <select disabled={busy||locked} value={line} onChange={e=>select(+e.target.value)}>
        <option value={0}>{target.stage?'补充本项（无需选行）':'选择行'}</option>
        {rows.map((text,i)=>text.trim()&&<option key={i} value={i+1}>{i+1} · {text.slice(0,32)}</option>)}
      </select></label>
      {target.lines.length>1&&target.lines.map(n=><button type="button" disabled={busy||locked} key={n}
        onClick={()=>select(n)}>第 {n} 行</button>)}
    </div>
    {line>0&&<blockquote>{rows[line-1]}</blockquote>}
    {target.pair&&line===target.lines[0]&&<div>
      <button type="button" disabled={busy||locked||!exact} onClick={()=>void suggest(true)}>预览统一参数 ID</button>
      <small>本地匹配旧表，保留两处出处，不消耗模型额度。</small>
    </div>}
    {options.length>1&&<label>访谈对象 <select disabled={busy||locked} value={choice}
      onChange={e=>select(line,+e.target.value)}>
      {options.map((o,i)=><option key={i} value={i}>{o.label}</option>)}
    </select></label>}
    <div className="ls-row">
      {!talk&&<button type="button" disabled={busy||locked||!exact} onClick={()=>void suggest()}>{progress?'正在优化 · '+progress.attempt+'/'+attempts:busy?'正在匹配…':'AI 辅助优化'}</button>}
      {focus&&<MechanicInterview key={visit} focus={{...focus,line,version_id:item.version_id,sha256:item.sha256}}
        locked={busy||locked||!exact} close={leave} opened={()=>{discuss(true);show(undefined)}}
        preview={token=>void suggest(false,token)}/>}
    </div>
    {focus&&!talk&&<small>访谈对象 · {options[choice].label}。提问会使用模型额度，回答和建议不会自动改稿。</small>}
    {focus&&options[choice].verified&&!talk&&!busy&&!locked&&exact&&
      <KnowledgeReview key={JSON.stringify([visit,line,focus,item.version_id])}
        focus={{...focus,line,version_id:item.version_id,sha256:item.sha256}} quote={rows[line-1]}
        adopt={suggestion=>{
          parts[line-1]+=' '+suggestion
          change(parts.join(body.includes('\r\n')?'\r\n':'\n'))
          show(undefined)
          const field=head.current?.closest('form')?.querySelector('textarea')
          if(field)requestAnimationFrame(()=>{
            if(!field.isConnected)return
            const end=parts.slice(0,line).join('\n').length
            field.focus()
            field.setSelectionRange(end-suggestion.length,end)
          })
        }}/>}
    {busy&&talk&&<p role="status">正在根据访谈生成修订建议 · {progress?.attempt||1}/{attempts}</p>}
    {progress&&<div className="ls-preview-check" role="status">
      {progress.previous?.issues.map(i=><div key={i.stage}>
        上次预核验 · {i.stage} {i.lines.length?'第 '+i.lines.join('、')+' 行 · ':''}
        {advice[i.code]??'此项仍需调整。'}</div>)}
      {stopped?'本次结束后停止重试。':progress.attempt<attempts&&
        <button type="button" onClick={stopRetries}>停止后续重试</button>}
    </div>}
    <small>预核验未通过时会根据原因自动修订，含首次最多 5 次，每次使用模型额度。{!exact&&(stage||line>0)&&'正文已修改，请先保存修改或还原正文。'}</small>
    {result&&<section role="status">{result.note}{candidate&&<>
      {exact?<CheckResult check={result.check} attempt={result.attempt}/>:<p>正文已变化，原预核验结果不再适用。</p>}
      <blockquote>{candidate}</blockquote>
      <button type="button" disabled={busy||locked||!usable} onClick={()=>{
        if(!usable)return
        const eol=body.includes('\r\n')?'\r\n':'\n'
        if(stage){
          change(body+eol+eol+split(candidate).join(eol))
          const field=head.current?.closest('form')?.querySelector('textarea')
          if(field)requestAnimationFrame(()=>{
            if(!field.isConnected)return
            field.focus({preventScroll:true})
            field.setSelectionRange(parts.join('\n').length+2,field.value.length)
            field.scrollTop=field.scrollHeight
          })
        }else{
          if(result.start)parts.splice(result.start-1,4,...split(candidate))
          else parts[line-1]=candidate
          change(parts.join(eol))
        }
        leave();show(undefined)
      }}>采用到编辑框</button></>}</section>}
  </div>
}

export function InspectionEdit({target,project,version,sha,dismiss,revision}:Props){
  const modal=useRef<HTMLDialogElement>(null)
  const [item,edit]=useState<Original>()
  const [error,fail]=useState('')
  const nav=current(),api=nav.artifacts
  const [journal]=useState(()=>revisionJournal(nav.journalWorkspace,project))
  useLayoutEffect(()=>{
    const el=modal.current!
    el.showModal()
    let live=true
    async function load(){
      if(current().active!==project||journal.read()||document.querySelector('.ls-artifact-edit'))throw new Error()
      const {artifact}=await api('read',{version_id:version})
      if(artifact.project_id!==project||artifact.version_id!==version||artifact.sha256!==sha)throw new Error()
      await verifyOriginal(artifact,artifact)
      if(live&&current().active===project)edit(artifact)
    }
    load().catch(()=>{if(live)fail('原文版本无法核实，或有未处理的修订。请先核对项目成果。')})
    return ()=>{live=false;el.close()}
  },[version,project,sha])
  const close=()=>modal.current?.close()
  return <dialog ref={modal} className="ls-inspection ls-line-editor" aria-label="核对与修订原文"
    onClose={e=>{e.stopPropagation();if(!e.currentTarget.open)dismiss()}}>
    <header><strong>核对与修订原文</strong><button type="button" aria-label="关闭原文" onClick={close}>×</button></header>
    <div className="ls-inspection-body">
      {error?<p role="alert">{error}</p>:!item?<p>正在核对本版原文…</p>:
        item.edition_head&&item.version_id!==item.edition_head?<><p>这是历史修订，请在当前工作稿上修改。</p>
          <pre>{item.markdown}</pre></>:item.publication==='original'||item.native_name!=='gdd.md'?<><p>导入原件只读。请在生成的 GDD 上修订。</p>
          <pre>{item.markdown}</pre></>:
        <Editor item={item} api={api} journal={journal} prior={null} review cancel={close} reset={()=>{}}
          {...revision}
          assist={(body,change,locked)=><Assist {...{item,target,body,change,locked}}/>}/>}
    </div>
  </dialog>
}
