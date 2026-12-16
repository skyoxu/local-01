// ADR-0031/32/35. Checklist rows are explanations, never review evidence or decisions.
import type {DeliveryView} from './Delivery.tsx'
import type {useEvidence} from './Evidence.tsx'

export type EvidenceView=ReturnType<typeof useEvidence>['view']
type Gap=DeliveryView['gaps'][number]
const samples:Record<string,[string,string]>={
  G2:['找出重复使用的参数。写清在哪个范围定义、哪里使用，核对两个地方的数值和单位。',`## DBT
| 参数 | 作用域 | 类型 | 数值 | 单位 |
| --- | --- | --- | --- | --- |
| 背包容量 | 拾取 | 权威 | 10 | 件 |
| 背包容量 | 拾取 | 消费 | 10 | 件 |`],
  G3:['写清先判断什么、条件不满足时怎么办，再给出两个不同初始状态及预期分支。',`## RT
| 流程 | 编号 | 类型 | 条件 | 动作 | 初始状态 | 预期分支 |
| --- | --- | --- | --- | --- | --- | --- |
| 拾取 | accept | 分支 | 空位 > 0 | 收取 | | |
| 拾取 | full | 兜底 | 否则 | 提示已满 | | |
| 拾取 | test1 | 场景 | | | 空位=1 | accept |
| 拾取 | test2 | 场景 | | | 空位=0 | full |`],
  G4:['从一个起始值开始，按实际顺序列出每一步运算，再写下预期结果和单位。',`## LED
| 案例 | 编号 | 类型 | 操作 | 输入 | 数值 | 单位 |
| --- | --- | --- | --- | --- | --- | --- |
| 奖励 | 开始 | 初始 | | | 2 | 枚 |
| 奖励 | 获得 | 步骤 | 加 | | 3 | 枚 |
| 奖励 | 到账 | 原稿 | | | 5 | 枚 |`],
}
const kinds:Record<string,string>={trigger:'触发时机',condition:'生效条件',result:'结算结果',constraint:'数值限制',
  exception:'特殊情况',feedback:'操作反馈',scope:'原型范围',pillar:'设计支柱',core_loop:'核心循环'}
export function ReviewItem({gap,text,view,evidence}:{gap:Gap;text:string;view:DeliveryView;evidence?:EvidenceView}){
  const example=samples[gap.location]
  if(example&&gap.actual==='pending')return <>
    <b>{text}</b>
    <details className="ls-review-example">
      <summary>如何补充 · 查看格式示例</summary>
      <p>{example[0]}</p>
      <small>以下仅演示核验器能读取的格式，请使用自己游戏的规则和数值。</small>
      <pre>{example[1]}</pre>
      <small>本版确实不涉及该规则时，可在原文单独写「{gap.location}：不适用：具体原因」。仅写“暂未决定”不能作为排除依据。</small>
    </details>
  </>
  const d=gap.detail
  if(gap.actual!=='mechanic_fact_pending'||!d)return <>{text}</>
  const saved=evidence?.save_evidence
  const data=saved?.mechanics
  const same=view.root_id&&view.source?.id&&evidence?.project_id===view.project_id&&
    evidence.source?.id===view.source.id&&saved?.version_id===view.root_id&&data?.result_id===gap.expected
  const mechanism=same?data?.mechanisms.find(m=>m.id===d.mechanic_id):undefined
  const fact=mechanism?.facts.find(f=>f.id===d.fact_id)
  const refs=fact?.sources||[]
  const related=!refs.length&&fact&&mechanism?mechanism.facts.filter(f=>f.status==='explicit'&&
    !['needs_review','withdrawn','discarded','historical'].includes(f.evidence_status)&&
    (!fact.depends_on.length||fact.depends_on.includes(f.id))).flatMap(f=>f.sources).slice(0,2):[]
  return <>
    <b>{mechanism?.title||d.mechanic_id||'待核对机制'}{fact&&kinds[fact.kind]?' · '+kinds[fact.kind]:''}</b>
    <span className="ls-fact-state">{d.status==='inferred'?'推断待确认':d.status==='open'?'未决':'待复核'}</span>
    <div>{text}</div>
    <details className="ls-review-example">
      <summary>{refs.length?'查看原文':related.length?'查看同机制的相关原文':'查看条目标识'}</summary>
      {!refs.length&&<small>本条缺少直接引文。相关原文仅供定位。</small>}
      {(refs.length?refs:related).map((ref,i)=><blockquote key={i}>{ref.name} · 第 {ref.line} 行　{ref.excerpt}</blockquote>)}
      <small>机制 {d.mechanic_id} · 条目 {d.fact_id}</small>
    </details>
  </>
}
