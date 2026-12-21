// ADR-0053. External text is display-only. Only the local reviewer's question can become a draft.
import {useLayoutEffect,useRef,useState} from 'react'
import type {Focus} from './MechanicInterview.tsx'
import {current} from './navigation.ts'
import './knowledge.css'

type Detail=Focus&{version_id:string;sha256:string;line:number}
type Action='group'|'review'|'open'|'visual'|'visual-open'
export type Lookup={action:Action|'graph';offset?:number;focus:Detail;request_id:string;key?:string;text?:string}
type Source={source:string;revision:string;path?:string}
type Reference={key:string;title:string;summary:string;source:string;revision:string;locator:string;sha256:string
  reasons:string[];difference:string;scope:string;comparison:string;question:string;matched:string[]}
type Visual={ref:string;title:string;provenance:Source;entry_sha256:string;difference:string;visual_status:string
  reasons:string[];retired:boolean;retired_dependencies:string[];details?:{perception_cues?:string[];feedback?:{muted?:string}}}
type Item={text:string;id:string;status:string;truncated:boolean;searched?:number;candidates?:Reference[]
  suggestion?:string;question?:string;difference?:string;findings?:{kind:string;quote:string;reason:string}[]}
type Result=import('./graphLayers.ts').GraphPage & {group?:GroupResult;status:string;snapshot_id?:string;catalog_version?:string;reason?:string;items?:Item[]
  body?:string;entry?:Reference|Visual;truncated?:boolean;searched_count?:number;candidates?:Visual[]
  missing?:{ref:string;reason:string}[]}
export type Receipt={result:Result;quote:string;valid:()=>boolean}
type Props={focus:Detail;quote:string;adopt:(suggestion:string)=>void}

const labels:Record<string,string>={
  group_limit:'本组引文过多，请选择逐行查阅',invalid_configuration:'本机配置不可用',reader_corrupt:'读取器校验失败',
  not_configured:'本机未配置知识库',permission_denied:'没有读取权限',busy:'读取器正忙',timeout:'查阅超时',
  invalid_result:'未能核实返回内容',reader_error:'读取器不可用',invalid_request:'请检查当前明细和版本',
  cancelled:'已取消查阅',no_catalog:'目录不可用',snapshot_missing:'找不到此快照',snapshot_corrupt:'快照损坏',
  id_missing:'未登记此条目',version_missing:'未登记此版本',unavailable:'原件或依赖不可用',
  isolation_failed:'未能核实资料范围',zero_hit:'没有匹配项，可保留原词',hit:'找到相关参考',
  multiple:'多项匹配，需自行判断',batch:'已按行为查阅',ok:'已核对固定版本',
}
const relations:Record<string,string>={equivalent:'等义表达',different_effect:'效果不同',related:'相关参考',insufficient:'信息不足'}
const reasons:Record<string,string>={alias:'别名',tokens:'原句词语',id:'标识'}
const why=(items:string[])=>items.map(s=>reasons[s]||s).join('、')

function Status({result:r}:{result:Omit<Result,"candidates">}){
  return <>
    <span role="status">{labels[r.reason==='snapshot_corrupt'?r.reason:r.status]||'无法核实参考'}
      {r.truncated&&' · 仅展示部分结果'}{r.searched_count!==undefined&&' · 已查 '+r.searched_count+' 项'}</span>
    {r.snapshot_id&&<small>快照 {r.snapshot_id} · 目录 {r.catalog_version}</small>}
    {r.missing?.map((m,i)=><small key={i}>{m.ref} · {m.reason}</small>)}
  </>
}

function SourceInfo({item}:{item:Reference|Visual}){
  const source='ref' in item?item.provenance:item
  return <details className="ls-kb-source">
    <summary>{'ref' in item?item.ref:item.key} · 来源与版本</summary>
    <small>{source.source} · {source.revision}<br/>{'ref' in item?item.provenance.path:item.locator}<br/>
      {'SHA-256 · '+('ref' in item?item.entry_sha256:item.sha256)}</small>
  </details>
}

type GroupCandidate={ref:string;title:string;summary:string;sha256:string
  hits:{segment:number;matched:string;relation:string;basis:string}[]
  abilities:{ref:string;title:string;summary:string}[]
  sources:{source:string;license:string;revision:string;locator:string}[]}
type GroupResult={segments?:{lines:number[];text:string}[];candidates?:GroupCandidate[];suppressed?:number}

const basisLabels:Record<string,string>={
  title:'机制名',alias:'别名',translation:'跨语言词条',capability:'关联 Capability',identifier:'标识',
  behavior:'行为与上下文',context:'上下文佐证',scope:'规则适用范围',term:'术语',statement:'原句',reviewed:'已核对的局部规则',
}

function GroupReferences({data}:{data:GroupResult&Pick<Result,'status'|'snapshot_id'|'catalog_version'|'truncated'>}){
  const rows=data.candidates||[], parts=data.segments||[]
  if(!data.segments)return <><Status result={data}/><p>仍可继续编辑，或稍后重新查阅。</p></>
  return <>
    <b>整组原文 · {parts.length} 段 · {rows.length} 条参考</b>
    {!rows.length&&<p role="status">没有可用的机制匹配，可保留原有设计。</p>}
    {data.truncated&&<small>仅显示部分候选。</small>}
    {!!data.suppressed&&<small>已忽略仅由作品名触发的匹配。</small>}
    <details className="ls-kb-source">
      <summary>核对本组引文与检索分段</summary>
      {parts.map((part,i)=><div key={i}>
        <small>第 {i+1} 段 · 原稿第 {part.lines.join('、')} 行</small>
        <blockquote>{part.text}</blockquote>
      </div>)}
    </details>
    {rows.map(row=><article key={row.ref} className="ls-kb-reference">
      <b>{row.title}</b>
      <p>{row.summary}</p>
      {row.hits.map(h=><small key={h.segment}>
        第 {h.segment+1} 段 · {basisLabels[h.basis]||'参考'} · {h.matched} · {h.relation==='equivalent'?'局部规则相符':relations[h.relation]||'仅供参考'}
      </small>)}
      {row.abilities.length>0&&<details className="ls-kb-source">
        <summary>关联 Capability · {row.abilities.map(a=>a.title).join('、')}</summary>
        {row.abilities.map(a=><div key={a.ref}><small>{a.ref}</small>{a.summary}</div>)}
      </details>}
      <details className="ls-kb-source">
        <summary>来源与版本</summary>
        <small>{row.ref} · {data.snapshot_id} · {data.catalog_version}</small>
        {row.sources.map((s,i)=><small key={i}>{s.source} · {s.locator} · {s.revision} · {s.license}</small>)}
        <small>SHA-256 · {row.sha256}</small>
      </details>
    </article>)}
  </>
}

function Original({data}:{data:Result}){
  const entry=data.entry
  return <>
    <Status result={data}/>
    {entry&&('ref' in entry?<div>
      <b>{entry.retired?'已退役 · ':''}{entry.visual_status}</b>
      {entry.retired_dependencies?.map(k=><small key={k}>已退役依赖 · {k}</small>)}
      <ul>{entry.details?.perception_cues?.map((v,i)=><li key={i}>{v}</li>)}</ul>
      {entry.details?.feedback?.muted&&<p>静音反馈 · {entry.details.feedback.muted}</p>}
      <SourceInfo item={entry}/>
    </div>:<div><SourceInfo item={entry}/><blockquote>{data.body||entry.summary}</blockquote></div>)}
  </>
}

function Actions({item,adopt,inspect}:{item:Item;adopt:(s:string)=>void;inspect:(r:Reference)=>void}){
  return <article>
    <strong>{item.text}</strong>
    <small><Status result={item}/> {item.searched!==undefined&&'· 已查 '+item.searched+' 项'}</small>
    {item.difference&&<p>{item.difference}</p>}
    {item.findings?.map((finding,i)=><p key={i}>
      {finding.kind==='omission'?'可能遗漏':'可能冲突'} · {finding.reason}「{finding.quote}」</p>)}
    {item.candidates?.map(c=><div key={c.key} className="ls-kb-reference">
      <b>{c.title}</b> · {relations[c.comparison]||'仅供参考'}
      <p>{c.summary}</p>
      <small>{c.scope} · 匹配依据 {why(c.reasons)} {c.matched?.join('、')}</small>
      <p>区别 · {c.difference}</p>
      {c.question&&<p>参考问题 · {c.question}</p>}
      <SourceInfo item={c}/>
      <button type="button" onClick={()=>inspect(c)}>查看原件</button>
    </div>)}
    {item.question&&<p>访谈提示 · {item.question}</p>}
    {item.suggestion&&<div className="ls-kb-note">
      <b>原稿修订建议</b><p>{item.suggestion}</p>
      <button type="button" onClick={()=>adopt(item.suggestion!)}>追加到编辑框</button>
      <small>仅追加这条待确认问题。请编辑后自行保存。</small>
    </div>}
  </article>
}

export function KnowledgeReview({focus,quote,adopt}:Props){
  const [review,setReview]=useState<Receipt>()
  const [visualRead,setVisual]=useState<Receipt>()
  const visual=visualRead?.result
  const [opened,setOpened]=useState<Result>()
  const [busy,wait]=useState(false)
  const [message,show]=useState('')
  const pending=useRef<AbortController|undefined>(undefined)
  const output=useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>()=>pending.current?.abort(),[])
  function leave(note:string){
    pending.current?.abort()
    pending.current=undefined
    wait(false);setOpened(undefined);setVisual(undefined);setReview(undefined);show(note)
  }
  const stale=()=>leave('未能核实当前版本，请重新打开明细。原稿未改变。')
  async function read(action:Action,selected?:Reference|Visual){
    if(pending.current)return
    if((review&&!review.valid())||(visualRead&&!visualRead.valid())){stale();return}
    const key=selected&&('ref' in selected?selected.ref:selected.key)
    const controller=new AbortController()
    pending.current=controller
    const {signal}=controller
    wait(true);show('');setOpened(undefined)
    try{
      const data=await current().artifacts('kb',{action,focus,key,request_id:crypto.randomUUID()},{signal})
      if(signal.aborted)return
      const result=data.result
      if(data.quote!==quote||!data.valid()||!result?.status||review&&!review.valid()||
        visualRead&&!visualRead.valid())throw new Error()
      if(action==='group'){
        const group=result as unknown as GroupResult
        if(['hit','multiple','zero_hit'].includes(result.status)&&
          (!group.segments?.length||!group.candidates||!result.snapshot_id||
           !group.segments.some(p=>p.lines.includes(focus.line))))throw new Error()
        setReview({...data,result:{...result,group}})
      }else if(action==='review'){
        if(result.status==='batch'&&(!result.items?.length||result.items.some((item,i)=>
          item.id!=='part-'+i||!item.text||!quote.includes(item.text))))throw new Error()
        setReview(data)
      }else if(action==='visual'){
        setVisual(data)
      }else{
        const entry=result.entry
        const source=action==='open'?review?.result:visual
        if(result.status==='ok'&&(!selected||!entry||result.snapshot_id!==source?.snapshot_id||
          result.catalog_version!==source?.catalog_version||('ref' in selected?
            !('ref' in entry)||entry.ref!==key||entry.provenance.revision!==selected.provenance.revision||
            entry.provenance.source!==selected.provenance.source:
            !('key' in entry)||entry.key!==key||entry.sha256!==selected.sha256||
            entry.source!==selected.source||entry.revision!==selected.revision)))throw new Error()
        setOpened(result)
      }
    }catch{
      if(!signal.aborted)stale()
    }finally{
      if(!signal.aborted){
        pending.current=undefined
        wait(false)
        requestAnimationFrame(()=>output.current?.focus({preventScroll:false}))
      }
    }
  }
  const dismiss=()=>leave('已取消，原稿未改变。')
  useLayoutEffect(()=>{if(output.current)output.current.scrollTop=0},[review,visual,opened])
  return <section className="ls-kb" aria-label="原稿对照">
    <div className="ls-row">
      {!review&&!visual&&!busy&&<>
        <button type="button" onClick={()=>void read('group')}>按机制组查阅</button>
        <button type="button" onClick={()=>void read('review')}>查阅机制参考</button>
        <button type="button" onClick={()=>void read('visual')}>查阅视觉参考</button>
      </>}
      {busy&&<><span role="status">正在核对固定版本…</span>
        <button type="button" onClick={dismiss}>取消查阅</button></>}
      {(review||visual)&&!busy&&<>
        <button type="button" onClick={()=>leave('已拒绝建议，原稿未改变。')}>拒绝建议</button>
        <button type="button" onClick={()=>leave('稍后可从这条原文重新查阅。')}>稍后再看</button>
      </>}
    </div>
    {message&&<small role="status">{message}</small>}
    {!(review||visual)?<small>按机制组查阅同组已核实的引文。查阅机制参考仅核对当前行。均不消耗模型额度。</small>:
      <div className="ls-kb-results" ref={output} tabIndex={-1}>
        <b>外部参考 · 第 {focus.line} 行</b>
        <small>以下内容仅供对照。要讨论原文，请选择上方「进入访谈」。</small>
        <fieldset disabled={busy}>
          {opened?<><Original data={opened}/><button type="button" onClick={()=>setOpened(undefined)}>返回候选</button></>:
            visual?<><Status result={visual}/>
              {visual.candidates?.map(v=><div key={v.ref} className="ls-kb-reference">
                <b>{v.title}</b><p>{v.difference}</p><small>{v.visual_status} · 匹配依据 {why(v.reasons)}</small>
                <small>{v.ref} · {v.provenance.source} · {v.provenance.revision}</small>
                <button type="button" onClick={()=>void read('visual-open',v)}>查看视觉原件</button>
              </div>)}
              {review&&<button type="button" onClick={()=>setVisual(undefined)}>返回机制参考</button>}
            </>:review?.result.group?<GroupReferences data={{...review.result.group,status:review.result.status,
              snapshot_id:review.result.snapshot_id,catalog_version:review.result.catalog_version,
              truncated:review.result.truncated}}/>:review&&<>
              <Status result={review.result}/>
              <div><button type="button" onClick={()=>void read('visual')}>查阅视觉参考</button></div>
              {review.result.items?.map(item=><Actions key={item.id} item={item}
                inspect={c=>void read('open',c)} adopt={s=>review.valid()?adopt(s):stale()}/>)}
            </>}
        </fieldset>
      </div>}
  </section>
}
