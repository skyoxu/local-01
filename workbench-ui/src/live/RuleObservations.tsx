// ADR-0047. These observations never enter the declared prerequisite graph.
import type {RuleRow} from './mechanicRows.ts'

export type Explanations={
  coverage?:{id:string;kind:string;first:number;last:number;status:'cited'|'partial'|'context'|'uncovered';
    pending:number[];excerpt:string}[]
  boundary_hints?:{mechanism:string;normal:string[];boundary:string[];persistent:string[]}[]
  cycles?:{kind:'self'|'multi';states:string[];exit:'reachable'|'no_exit'|'unknown';facts:string[]
    observations?:{state:string;values:Record<string,string|number>}[]}[]
  impacts?:{variable:string;writers:string[];readers:string[]}[]
}
type Props={graph:Explanations;byId:Map<string,RuleRow>;locate?:(row:RuleRow)=>void;show?:(lines:number[],issue:string)=>void}

export function RuleObservations({graph,byId,locate,show}:Props){
  function links(ids:string[]){
    return ids.map(id=>{
      const row=byId.get(id)
      return row&&<button key={id} type="button" disabled={!locate||!row.refs.length} onClick={()=>locate?.(row)}>
        明细 #{row.seq} · {row.title} · 第 {[...new Set(row.refs.map(ref=>ref.line))].join('、')} 行
      </button>
    })
  }
  const coverage={cited:'已有引用',partial:'部分引用',context:'仅作上下文',uncovered:'未覆盖'}
  const pending=graph.coverage?.filter(item=>item.pending.length).length
  const checks=[
    ['normal','正常操作','按原文触发后，能观察到预期结果吗？'],
    ['boundary','边界与例外','在临界值、资源不足或顺序变化时，结果是否明确？'],
    ['persistent','持续后果','重复操作或进入下一轮后，哪些变化保留或恢复？'],
  ] as const
  const exits={reachable:'有可达出口',no_exit:'模型内无可达出口',unknown:'出口待验证'}
  return <>
    {!!graph.impacts?.length&&<details data-rule-impacts="">
      <summary>状态变化可能影响的规则 · {graph.impacts.length} 个变量</summary>
      <p>按状态写入和条件读取关联。是否实际触发取决于运行顺序及当时的值。</p>
      {graph.impacts.map(item=><div key={item.variable}>
        <strong>{item.variable}</strong>
        <div>写入 {links(item.writers)}</div>
        <div>读取条件 {links(item.readers)}</div>
      </div>)}
    </details>}
    {!!graph.cycles?.length&&<details data-play-cycles="">
      <summary>运行循环与出口 · {graph.cycles.length} 组</summary>
      <p>按可达状态和变量值区分循环。有出口时仍需核对实际玩法能否走到出口。</p>
      {graph.cycles.map((cycle,i)=><div key={i}>
        <strong>{cycle.kind==='self'?'自环':'多节点循环'} · {exits[cycle.exit]}</strong>
        <div>涉及状态 · {cycle.states.join('、')}</div>
        {cycle.observations?.map((item,j)=><div key={j}>可达示例 · {item.state} · {
          Object.entries(item.values).map(([name,value])=>name+'='+value).join(' · ')}</div>)}
        {links(cycle.facts)}
      </div>)}
    </details>}
    {!!graph.coverage?.length&&<details data-source-coverage="">
      <summary>来源覆盖 · {graph.coverage.length} 块 · {pending} 块待查</summary>
      <p>按已核实的引文计算。未覆盖的文字可能只是说明，不代表规则缺失。</p>
      {graph.coverage.map(item=>{
        const range=item.first===item.last?item.first:item.first+'–'+item.last
        const title=coverage[item.status]+' · 第 '+range+' 行'
        return <div key={item.id} data-coverage={item.status}>
          <button type="button" disabled={!show} onClick={()=>show?.(item.pending.length?item.pending:[item.first],title)}>
            {title} · {item.pending.length?'核对原文':'查看原文'}</button>
          <div>{item.excerpt}</div>
        </div>
      })}
    </details>}
    {!!graph.boundary_hints?.length&&<details data-boundary-hints="">
      <summary>试玩核对建议 · {graph.boundary_hints.length} 个机制</summary>
      <p>仅供对照原稿，不增加设计要求或交付限制。</p>
      {graph.boundary_hints.map(item=>{
        const row=[...byId.values()].find(r=>r.group===item.mechanism)
        return <details key={item.mechanism}>
          <summary>{row?.title||item.mechanism}</summary>
          {checks.map(([key,title,question])=><div key={key}><b>{title}</b> · {question}
            {item[key].length?links(item[key]):<small> 暂无对应的已核实原文</small>}</div>)}
        </details>
      })}
    </details>}
  </>
}
