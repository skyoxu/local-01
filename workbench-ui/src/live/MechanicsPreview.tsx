import type {Job} from './evidenceJob.ts'

const reason:Record<string,string>={
  shape:'明细字段不完整',overlap:'与其他明细重复引用同一操作',link:'依赖关系需核对',
  quantity:'数值引用需核对',citation:'引文未能与原文核实',invalid:'明细未通过校验',
  affected:'依赖或共享依据需复核',not_explicit:'推断或未决，不能当作原文'
}

export function MechanicsPreview({view}:{view:NonNullable<Job['preview']>}){
  return <details data-mechanics-preview="">
    <summary>只读预览 · 已核实原文 {view.verified.length} 条 · 隔离 {view.isolated} 条</summary>
    <p>{view.prior?'上一次修正底稿，仅供核对。':'本次提取未通过完整校验。'}这些明细不能用于选材、签认或导出。</p>
    {!!view.excluded?.length&&<section data-isolated-rows="">
      <strong>隔离明细</strong>
      <ol>{view.excluded.map(row=><li key={row.number} value={row.number}>
        {reason[row.reason]??reason.invalid}</li>)}</ol>
    </section>}
    <strong>可核实的原文</strong>
    <ol>{view.verified.map((row,i)=><li key={row.number??i} value={row.number??i+1}>
      {row.sources.map((ref,j)=><div key={j}>第 {ref.line} 行 · {ref.excerpt}</div>)}</li>)}</ol>
  </details>
}
