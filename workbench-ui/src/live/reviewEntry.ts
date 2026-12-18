// ADR-0046. A complete workflow can still have a blocked prototype.
// Never infer review readiness from the number of versions or from another draft.
import type {DeliveryView} from './Delivery.tsx'
import type {Snapshot} from './Evidence.tsx'

type Action={text:string;hint:string;gate?:string;disabled?:boolean
  inspect?:{project:string;source:string;version:string}}

export function hasUsableExtraction(gate?:{state:string;usable_extractions?:number}){
  return gate?.state==='choice'||(!!gate?.usable_extractions&&['ready','warning'].includes(gate.state))
}

export function rematchMechanics(tree:DeliveryView){
  const layers=tree.prototype?.layers
  return !!tree.match_mechanics&&layers?.G1==='pass'&&
    ['G2','G3','G4'].every(k=>['pass','not_applicable','warning'].includes(layers[k]))
}

export function reviewEntry(tree:DeliveryView,checks?:Snapshot):Action|undefined{
  if(tree.snapshot_id)return
  const pinned=!!tree.root_id
  const roots=pinned?[]:tree.roots
  const usable=roots.filter(r=>r.pending_stage===null)
  const live=!pinned&&checks?.project_id===tree.project_id&&checks.source_status==='current'&&checks.source?.id
    ?checks.save_evidence:undefined
  const current=roots.find(r=>r.version_id===live?.version_id)
  const choices=usable.filter(r=>['ready','warning','choice'].includes(r.prototype?.state??''))
  const blocked=live?.prototype?.state==='blocked'&&!hasUsableExtraction(current?.prototype)
  const other=choices.some(r=>r!==current)
  if(blocked&&checks?.source){
    if(other)return {text:'选择其他 GDD',hint:'当前稿仍有阻塞。可选择其他版本，或在「查看核验」中修订当前稿。'}
    return {text:'查看阻塞问题 · '+live.prototype!.blockers,gate:'blocked',
      hint:'在「查看核验」中处理当前稿的问题，不启动预审。',
      inspect:{project:tree.project_id,source:checks.source.id,version:live.version_id}}
  }
  if(!pinned&&!usable.length)return
  if(roots.length>1){
    if(!choices.length){
      if(usable.some(r=>r.prototype?.state==='blocked'))
        return {text:'查看各版阻塞问题',hint:'选择要核对的版本，不启动预审。',gate:'blocked'}
      return {text:'需要重新核验',hint:'请先完成本版核验和机制提取。',gate:'waiting',disabled:true}
    }
    if(!choices.some(r=>r.prototype?.state!=='choice'))
      return {text:'核对机制提取依据',hint:'请选择版本并确认机制依据。',gate:'choice'}
    return {text:current&&!choices.includes(current)?'选择其他 GDD':'选择预审 GDD',hint:'仅可用符合条件的版本进行预审。'}
  }
  if(pinned&&rematchMechanics(tree))return {text:'交付预审',hint:'打开时自动采用本版唯一可用的机制提取结果。'}
  const gate=pinned?tree.prototype:usable[0]?.prototype
  if(gate?.state==='blocked')return {text:'查看阻塞问题 · '+gate.blockers,gate:'blocked',
    hint:'在「查看核验」中定位并修改原文，不启动预审。'}
  if(gate?.state==='choice')return {text:'核对机制提取依据',gate:'choice',hint:'有多份可用的机制提取结果，请选择一份。'}
  if(gate?.state==='waiting'&&!tree.options?.mechanics?.length)
    return {text:'需要重新核验',gate:'waiting',disabled:true,hint:'请先完成本版核验和机制提取。'}
  if(gate?.state==='warning')return {text:'交付预审 · '+gate.warnings+' 项待验证',gate:'warning',
    hint:'可进行预审，待验证事项会随交付包保留。'}
  return {text:'交付预审',gate:gate?.state,hint:pinned?'查看交付预审与下一步':'匹配这份 GDD 的预审材料'}
}
