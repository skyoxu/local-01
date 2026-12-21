// ADR-0031/47/53. Preserve the original dependency explorer and its deep links.
import {useMemo,useState} from 'react'
import {Boxes,Focus,Network,Repeat2} from 'lucide-react'
import {LoopChart} from './LoopChart.tsx'
import {DependencyGraph} from './DependencyGraph.tsx'
import {sourceIndex,mapLinks,trace,type Move} from './graphLayers.ts'
import {useAbilityMap,type Pin} from './useAbilityMap.ts'
import type {MechanicReport} from './mechanicRows.ts'
import './layeredGraph.css'

const layers=[['loop','核心循环',Repeat2],['ability','Capability',Boxes],['detail','机制依赖',Network]] as const
type Layer=typeof layers[number][0]
type Props={report:MechanicReport;active:boolean;start?:string;pin?:Pin}
const modeLabels:Record<string,string>={choice:'玩家选择',random:'随机分支',ordered:'按序判断',unknown:'顺序未定',deterministic:'规则转移'}
const role:Record<string,string>={trigger:'触发',condition:'条件',constraint:'限制',result:'结果',exception:'例外',
  feedback:'反馈',scope:'范围',pillar:'支柱',core_loop:'核心循环'}

export function LayeredGraph({report,active,start,pin}:Props){
  const index=useMemo(()=>sourceIndex(report),[report])
  const {steps,facts,from}=index
  const [layer,switchTo]=useState<Layer>(start||(!steps.length&&!report.loop_outline?.length)?'detail':'loop')
  const [target,focus]=useState({id:start,key:0})
  const [selected,pick]=useState<{step:number;before:number}>()
  const [group,choose]=useState('')
  const [ability,filter]=useState('')
  const [query,search]=useState('')
  const kb=useAbilityMap(index,pin)
  const {byGroup,abilities,byFact}=useMemo(()=>mapLinks(kb.data?.edges||[]),[kb.data])
  const current=(selected&&from.get(selected.before)?.find(s=>s.step===selected.step))||steps.find(s=>s.facts.some(id=>facts.get(id)?.f.kind==='core_loop'))||steps[0]
  const route=current?trace(current,from):[]
  const last=route.at(-1)
  const next=last?from.get(last.after)||[]:[]
  const eligible=abilities.get(ability)?.groups
  const matches=(id:string)=>(byGroup.get(id)||[]).filter(e=>!eligible||e.abilities.some(a=>a.ref===ability))
  const groups=report.mechanisms.filter(g=>(!eligible||eligible.has(g.id))&&
    [g.title,...matches(g.id).map(e=>e.title)].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const chosen=groups.find(g=>g.id===group)||groups[0]
  const links=matches(chosen?.id)
  function drill(id:string){focus(old=>({id,key:old.key+1}));switchTo('detail')}
  function related(id:string){search('');filter('');choose(id);switchTo('ability')}
  function sources(ids:string[]){
    return ids.map(id=>{
      const entry=facts.get(id)
      if(!entry)return null
      const {f,group:g}=entry
      return <div key={id} className="lg-source">
        <strong>{g.title} · {role[f.kind]||f.kind}</strong>
        {f.sources.map((r,i)=><div key={i}><span>{r.name} · 第 {r.line} 行</span> {r.excerpt}</div>)}
        <button type="button" onClick={()=>drill(id)}><Focus/>定位明细</button>
        {layer==='loop'&&<button type="button" onClick={()=>related(g.id)}>查看关联 Capability</button>}
      </div>
    })
  }
  function stepCard(s:Move){
    const titles=new Set<string>(),names=new Set<string>()
    for(const id of s.facts){
      const g=facts.get(id)!.group
      titles.add(g.title)
      for(const title of byFact.get(id)||[])names.add(title)
    }
    return <div className="lg-step" key={s.step}>
      <span>#{s.step} · {modeLabels[s.mode]||'规则转移'}</span>
      <b>{[...titles].join('、')}</b>
      <div>{s.origin} → {s.event} → {s.destination}</div>
      {!!names.size&&<small> Capability 候选 · {[...names].slice(0,2).join('、')}{names.size>2?' 等':''}</small>}
      {!!s.guards.length&&<div>条件　{s.guards.join(' 且 ')}</div>}
      {!!s.updates.length&&<div>变化　{s.updates.join('、')}</div>}
      <details><summary>原文依据 · {s.facts.length}</summary>{sources(s.facts)}</details>
    </div>
  }
  const cues=[...facts.values()].filter(({f})=>['core_loop','feedback'].includes(f.kind))
  const outline=report.loop_outline||[]
  const design=outline.map(({line,text})=>{
    const clean=text.replace(/\*\*|__/g,'')
    const parts=clean.split(/[，。；！？：,;:]/).filter(Boolean)
    const heading=parts[0].length>22?parts[0].slice(0,21)+'…':parts[0]
    const ids=[...facts.values()].filter(({f})=>f.sources.some(r=>r.line===line&&text.includes(r.excerpt))).map(({f})=>f.id)
    return {heading,body:parts[0].length>22||!parts[1]?clean:clean.slice(parts[0].length+1),key:String(line),
      detail:<article><b>原稿 · 第 {line} 行</b>{clean}
        {!!ids.length&&<details><summary>查看关联明细 · {ids.length}</summary>{sources(ids)}</details>}</article>}
  })
  const path=route.map(s=>({heading:facts.get(s.facts[0])!.group.title,
    body:s.origin+' → '+s.event+' → '+s.destination,key:s.step+'-'+s.before,detail:stepCard(s)}))
  return <>
    <div className="lg-tabs" role="group" aria-label="依赖关系层级">
      {layers.map(([id,label,Icon],i)=><button key={id} type="button" aria-pressed={layer===id}
        onClick={()=>switchTo(id)}><Icon/>{i+1} · {label}</button>)}
    </div>
    {layer==='loop'&&<section className="lg-body" aria-label="游玩路径">
      {!!design.length&&<>
        <div className="lg-bar"><strong>设计循环</strong><span>按 GDD 的核心循环章节绘制，点击节点查看原文。回路表示玩法意图。</span></div>
        <LoopChart points={design} returnLabel="下一轮"/>
      </>}
      {!!steps.length&&<>
        <strong>验证器实走路径</strong>
        <div className="lg-bar">
          <label>从这里看　<select value={current.step} onChange={e=>pick(steps.find(s=>s.step===Number(e.target.value)))}>
            {steps.map(s=><option key={s.step} value={s.step}>#{s.step} · {facts.get(s.facts[0])!.group.title} · {s.origin} → {s.event} → {s.destination}</option>)}
          </select></label>
          <span>已走通步骤 {steps.length} / {report.transition_total??steps.length}</span>
        </div>
        <LoopChart points={path} returnLabel={last?.after===current.before?'回到起始状态':undefined}/>
        <div className="lg-bar">
          {next.length?<><span>接下来</span>{next.map(s=><button key={s.step} type="button"
            onClick={()=>pick(s)}>#{s.step} · {s.event} → {s.destination}</button>)}</>:
            <span>没有更多可核实的后续步骤。</span>}
        </div>
      </>}
      {!steps.length&&<p>本版没有可展示的已走通步骤。可查看已有机制和原文，明细依赖不会自动串成玩法。</p>}
      {!!cues.length&&<details open={!steps.length&&!design.length}><summary>核心循环与反馈原文 · {cues.length}</summary>
        {sources(cues.map(e=>e.f.id))}</details>}
    </section>}
    {layer==='ability'&&<section className="lg-body" aria-label="Capability 与机制">
      <div className="lg-bar">
        <button type="button" className="lg-run" disabled={!kb.available||kb.busy} onClick={()=>{
          filter('');kb.load()
        }}>{kb.busy?'正在匹配…':kb.data?'重新匹配':'匹配本版 Capability'}</button>
        <span role="status">{kb.message||(!kb.available?'仅当前工作稿的已核实原文可匹配。':kb.data?
          'Local 04 v2.6 · '+kb.data.version+' · '+abilities.size+' 项 Capability 候选 · 涉及 '+[...byGroup.values()].filter(list=>list.some(e=>e.abilities.length)).length+' / '+report.mechanisms.length+' 项机制'+(kb.data.truncated?' · 目录每段取前 10 项，另补中文动作匹配':''):
          '按原文在本机比对 Local 04 v2.6，不调用模型，不改稿。')}</span>
      </div>
      <p>Capability 与机制可以多对多关联。仅列出候选，未匹配的独立设计仍保留。</p>
      <div className="lg-map">
        <div><b>Capability · {abilities.size}</b>
          <button type="button" aria-pressed={!eligible} onClick={()=>{filter('');search('')}}>全部机制 · {report.mechanisms.length}</button>
          {[...abilities].map(([ref,a])=><button type="button" key={ref} aria-pressed={ability===ref}
            onClick={()=>{filter(ref);search('')}}>{a.title} · {a.groups.size}<small>{ref}</small></button>)}
        </div>
        <div><b>本稿机制 · {groups.length}</b>
          <input type="search" placeholder="搜索机制" aria-label="搜索本稿机制" value={query} onChange={e=>search(e.target.value)}/>
          {groups.map(g=><button key={g.id} type="button" aria-pressed={chosen?.id===g.id} onClick={()=>choose(g.id)}>
            {g.title}{kb.data&&<small>{byGroup.has(g.id)?'标准机制候选 '+new Set(byGroup.get(g.id)?.map(e=>e.ref)).size:
              g.facts.some(f=>facts.has(f.id))?'暂无匹配':'待核实原文'}</small>}</button>)}
        </div>
        <div>{chosen?<><b>{chosen.title}</b>
          {links.map((e,i)=><div key={i} className="lg-link">
            <strong>{e.title}</strong>{e.basis==='localized'&&<small>中文动作匹配 · 候选</small>}<small>{e.ref}</small>
            {e.abilities.map(a=><button key={a.ref} type="button" onClick={()=>{filter(a.ref);search('')}}>{a.title}</button>)}
            {!e.abilities.length&&<small>尚无直接关联的 Capability</small>}
            <details><summary>匹配依据 · 引文行 {e.lines.join('、')}</summary>
              <div>{e.matched} · {e.signals.join('、')}</div><div>{e.reason}</div>
              {chosen.facts.filter(f=>facts.has(f.id)&&e.facts.includes(f.id)).flatMap(f=>f.sources)
                .filter(r=>e.lines.includes(r.line)).map((r,j)=><p key={j}>第 {r.line} 行　{r.excerpt}</p>)}
            </details>
          </div>)}
          <div className="lg-bar">{chosen.facts.map(f=><button type="button" key={f.id}
            onClick={()=>drill(f.id)}><Focus/>{role[f.kind]||f.kind} · {f.id}</button>)}</div>
        </>:'没有符合条件的机制'}</div>
      </div>
    </section>}
    <div className="lg-pane" hidden={layer!=='detail'}>
      <DependencyGraph key={target.key} report={report} active={active&&layer==='detail'} start={target.id}
        related={related}/>
    </div>
  </>
}
