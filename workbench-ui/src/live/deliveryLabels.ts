// ADR-0035. Labels shared by selection, review and the material list.
import type {DeliveryView} from './Delivery.tsx'

const short=(id:string)=>id?.slice(0,12)
const words:Record<string,string>={
  conflicting_extractions:'有多份可用的提取结果，请选择一份',
  gdd:'设计稿',brief:'简报',supporting:'设计拆分与决定记录',mechanics:'机制与规则',pillars:'支柱评审',narrative:'叙事设计',ux:'视觉与交互',
  draft:'设计稿正文',direction:'视觉与交互',unverified:'所选版本',source:'引用来源',decision:'退回项',unavailable:'缺少可用版本',ambiguous:'有多版，请选一版',unselected:'待选',
  missing_members:'缺件或内容变化',selection_changed:'失效或组别不符',root_changed:'原稿失效',historical:'历史版本',
  loop:'核心循环',experience:'目标体验',incomplete:'未写全',verified_version:'本稿的有效材料',one_version:'一个版本',
  reuse_unverified:'复用关系未核实',mechanics_required:'须先核对机制',insufficient_direction:'证据不足',
  interaction_evidence_required:'交互反馈',visual_evidence_required:'视觉方向',mechanic:'机制原文',
  applicable_pass_or_exclusion:'适用层通过或有依据地排除',pillar:'设计支柱',premise:'设计前提',
  pillar_source_insufficient:'缺少支柱评审原文',mechanic_fact_pending:'未决事实',mechanic_evidence_required:'缺少机制出处',
  full_extraction_required:'缺少完整机制提取',pass:'通过',not_applicable:'有据排除',stale:'待复查',issue:'存在问题',pending:'待判定',
}
export const label=(value:string)=>words[value]||(/^[a-f0-9]{64}$/.test(value)?short(value):value)
export const describe=(file:DeliveryView['files'][number])=>file.filename+' · '+short(file.version_id)
// ADR-0031/32/35. Show evidence gaps before comparison. The service alone grants clearance.
export const layers:Record<string,string>={
  G1:'文档结构与引用',G2:'数值与单位一致性',G3:'规则分支与场景',G4:'数值叠加与复算'}
export const guidance:Record<string,string>={
  G1:'核对正文、附件和章节引用。',G2:'补充数值来源、单位及使用位置，或注明不适用的理由。',
  G3:'补充场景、条件及预期结果，或注明不适用的理由。',G4:'补充起始值、计算顺序与取整方式，或注明不适用的理由。'}
