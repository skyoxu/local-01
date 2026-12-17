// ADR-0046. Read the selected original by version. An AI preview never writes an artifact.
import {useEffect,useLayoutEffect,useRef,useState} from 'react'
import {Editor} from './ArtifactCatalog.tsx'
import {revisionJournal,verifyOriginal,type Artifact,type Original} from './artifacts.ts'
import {current} from './navigation.ts'

export type Target={stage?:'G2'|'G3'|'G4';issue:string;lines:number[];related?:boolean;external?:string}
type Props={target:Target;project:string;version:string;sha:string;dismiss:()=>void}
type Preview={phase:string;append?:string;replacement?:string;note?:string}
const split=(s:string)=>s.split(/\r\n?|\n/)

function Assist({item,target,body,change,locked}:{item:Original;target:Target;body:string;change:(v:string)=>void;locked:boolean}){
  const rows=split(item.markdown),parts=split(body)
  const [line,choose]=useState(target.lines[0]||0)
  const [busy,wait]=useState(false),[result,show]=useState<Preview>()
  const head=useRef<HTMLDivElement>(null),active=useRef(true)
  const stage=line===0?target.stage:undefined
  const candidate=stage?result?.append:result?.replacement
  const exact=stage?rows.join('\n')===parts.join('\n'):line>0&&!!rows[line-1]?.trim()&&parts[line-1]===rows[line-1]&&parts.length===rows.length
  useEffect(()=>{active.current=true;return ()=>{active.current=false}},[])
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
  async function suggest(){
    if(busy||locked||!exact)return
    const api=current().artifacts
    const req={operation_id:crypto.randomUUID(),version_id:item.version_id,sha256:item.sha256,
      line,issue:stage??target.issue.slice(0,590),budget:true}
    wait(true);show(undefined)
    try{
      for(let n=0;n<150&&active.current;n++){
        if(n)await new Promise(resolve=>setTimeout(resolve,1500))
        if(!active.current)return
        let reply:Preview
        try{reply=await api('preflight',{...req,action:n?'suggest_status':'suggest'}) as Preview}
        catch(err){if(!n||n<3)continue;throw err}
        if(reply.phase==='writing')continue
        if(reply.phase!=='ready')throw new Error()
        show(reply);return
      }
      show({phase:'failed',note:'尚未取得建议，原文未改变。'})
    }catch{show({phase:'failed',note:'无法核对本次建议，未修改原文。请检查模型配置或版本。'})}
    finally{wait(false)}
  }
  return <div ref={head} className="ls-assist">
    <strong>{target.issue}</strong>
    {target.external&&<p>引用来自 {target.external}。外部原件只读，请定位本版 GDD 中的引用。</p>}
    {target.related&&<p>没有直接引文，已定位到同一机制的相关段落。</p>}
    {stage&&<p>本项缺少规则表。AI 会参考本版 GDD 提出补充建议，依据不足时会先提问。采纳后追加到正文末尾，保存新版后再核验。</p>}
    {!stage&&!line&&<p>没有直接行号。可在正文手动修改，或先选择要优化的原文行。</p>}
    <div className="ls-row">
      <label>{target.stage?'优化范围':'定位原文行'} <select disabled={busy||locked} value={line} onChange={e=>{choose(+e.target.value);show(undefined)}}>
        <option value={0}>{target.stage?'补充本项（无需选行）':'选择行'}</option>
        {rows.map((text,i)=>text.trim()&&<option key={i} value={i+1}>{i+1} · {text.slice(0,32)}</option>)}
      </select></label>
      {target.lines.length>1&&target.lines.map(n=><button type="button" disabled={busy||locked} key={n}
        onClick={()=>{choose(n);show(undefined)}}>第 {n} 行</button>)}
    </div>
    {line>0&&<blockquote>{rows[line-1]}</blockquote>}
    <button type="button" disabled={busy||locked||!exact} onClick={()=>void suggest()}>{busy?'正在优化…':'AI 辅助优化'}</button>
    <small>使用模型额度，仅预览建议。{stage?(!exact&&'正文已修改，请先保存新版或还原正文。'):'已手动改写的行请先保存。'}</small>
    {result&&<section role="status">{result.note}{candidate&&<>
      <blockquote>{candidate}</blockquote>
      <button type="button" disabled={busy||locked||!exact} onClick={()=>{
        if(!exact)return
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
          parts[line-1]=candidate
          change(parts.join(eol))
        }
        show(undefined)
      }}>采用到编辑框</button></>}</section>}
  </div>
}

export function InspectionEdit({target,project,version,sha,dismiss}:Props){
  const modal=useRef<HTMLDialogElement>(null)
  const [item,edit]=useState<Original>(),[saved,record]=useState<Artifact>()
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
      {error?<p role="alert">{error}</p>:saved?<div role="status"><h3>已保存新版本 · {saved.filename}</h3>
        <p>原稿和既有签认保持不变。请在项目成果中查看新版核验进度。</p>
        <button type="button" onClick={close}>返回核验</button></div>:!item?<p>正在核对本版原文…</p>:
        item.publication==='original'||item.native_name!=='gdd.md'?<><p>导入原件只读。请在生成的 GDD 上修订。</p>
          <pre>{item.markdown}</pre></>:
        <Editor item={item} api={api} journal={journal} prior={null} review cancel={close} reset={()=>{}}
          saved={draft=>{record(draft);document.dispatchEvent(new CustomEvent('local01-artifacts'))}}
          assist={(body,change,locked)=><Assist {...{item,target,body,change,locked}}/>}/>}
    </div>
  </dialog>
}
