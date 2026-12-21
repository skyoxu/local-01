// ADR-0047. Keep inspection and summary notices consistent, even with an older service.
export type Job = {kind:'layers'|'mechanics'|'pillars'; mechanics_result_id?:string; focus_task_id?:string
  review?:{result_id:string;dispositions:unknown[]}; state:string; dispatches:number; retry?:boolean; can_refresh?:boolean; can_recheck?:boolean
  preview?:{isolated:number;prior?:boolean;excluded?:{number:number;reason:string}[]
    verified:{number?:number;sources:{line:number;excerpt:string}[]}[]}
  can_correct?:boolean; correction?:number; correction_limit?:number
  event_id:string; diagnostic?:string; task_id?:string; rule_hash:string; input_hash:string}

export const states:Record<string,string>={pending:'待检查',running:'进行中',completed:'已完成',unsent:'确认未派工',
  cancelled:'已取消',cancelled_unknown:'已停止，结果待核对',unknown:'结果待核对',failed:'失败',
  blocked:'原授权无效',historical:'历史记录',stale:'规约变化，待复查'}
export const reasons:Record<string,string>={invalid_prototype_focus:'回答内容或原文依据未通过核对',invalid_pillar_result:'评审内容或出处无法核实',evidence_changed:'原机制或依据已变化',
  mechanics_input_too_large:'自动分段后仍有内容超过单次 256 KiB 或所选模型的上下文预算。原稿已保留，请拆分过长的单行、精简修正内容或选择上下文更大的模型。',
  pillar_source_too_large:'原稿和机制超出评审输入上限',invalid_executor:'原执行器不可用',
  executor_unavailable:'执行器不可用',assessment_failed:'核验未完成',invalid_mechanics_result:'提取结果无法按原文核实',
  provider_free_limit:'免费额度已达上限',model_call_failed:'模型调用失败',outcome_unknown:'请先核对原任务回执',
  write_outcome_review:'原回执需要重新核对，尚未采用。',
  rules_changed:'核验规则已更新',save_interrupted:'保存后检查中断',access_expired:'原操作授权已失效'}


export const stages:Record<string,string>={G1:'文档结构与引用',G2:'数值与单位一致性',G3:'规则分支与场景',G4:'数值叠加与复算'}
export const verdicts:Record<string,string>={waiting:'需重新核验',warning:'待验证',pass:'通过',issue:'有问题',pending:'待判定',stale:'待复查',not_applicable:'不适用'}

export function oversized(job:Job){
  return job.kind==='mechanics'&&job.diagnostic==='mechanics_input_too_large'
}

export function canReadReceipt(job:Job){
  return job.kind==='mechanics'&&job.state==='unknown'&&
    (job.diagnostic==='outcome_unknown'||job.diagnostic==='write_outcome_review')
}

export function inspectionJob(job:Job){
  return job.kind==='mechanics'&&(job.can_recheck||job.state!=='completed'&&
    (canReadReceipt(job)||oversized(job)||job.retry||job.correction))
}
