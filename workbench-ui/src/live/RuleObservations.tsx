// ADR-0047. These observations never enter the declared prerequisite graph.
import type {RuleRow} from './mechanicRows.ts'

export type Explanations={
  cycles?:{kind:'self'|'multi';states:string[];exit:'reachable'|'no_exit'|'unknown';facts:string[]}[]
  impacts?:{variable:string;writers:string[];readers:string[]}[]
}
type Props={graph:Explanations;byId:Map<string,RuleRow>;locate?:(row:RuleRow)=>void}

export function RuleObservations({graph,byId,locate}:Props){
  function links(ids:string[]){
    return ids.map(id=>{
      const row=byId.get(id)
      return row&&<button key={id} type="button" disabled={!locate||!row.refs.length} onClick={()=>locate?.(row)}>
        明细 #{row.seq} · {row.title} · 第 {[...new Set(row.refs.map(ref=>ref.line))].join('、')} 行
      </button>
    })
  }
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
        <div>涉及状态 · {cycle.states.join('、')}</div>{links(cycle.facts)}
      </div>)}
    </details>}
  </>
}
