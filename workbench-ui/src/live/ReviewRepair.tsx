// AD-11, ADR-0037. Only explicit clicks start a revision. Status follows the selected delivery tree.
import {useEffect,useState} from 'react'
import {Sparkles,LoaderCircle} from 'lucide-react'
import {revisionJournal} from './artifacts.ts'
import {current} from './navigation.ts'
import type {DeliveryView} from './Delivery.tsx'

export type Repair={phase:string;available:boolean;root_id?:string;version_id?:string;filename?:string;note?:string;reason?:string}
export const repairing=(v?:DeliveryView)=>['writing','checking'].includes(v?.repair?.phase||'')
const blocked:Record<string,string>={direction:'需为新版补齐视觉与交互依据',narrative:'需为新版准备叙事材料',
  brief:'请确认新版的来源简报',mechanics:'机制证据不足',evidence:'请核对新版的后台核验任务'}
const failures:Record<string,string>={repair_invalid:'建议内容无法安全应用到原稿',evidence_changed:'选材或原文已改变',
  repair_invalid_G1:'文档结构或引用未通过',repair_invalid_G2:'参数与数值仍不一致',
  repair_invalid_G3:'规则分支仍未通过',repair_invalid_G4:'结算示例仍未通过',
  provider_free_limit:'模型额度不足',opencode_chat_login_required:'请先登录模型账户'}

export function ReviewRepair({view,disabled,submit}:{view:DeliveryView;disabled:boolean;submit:()=>void}){
  const [warning,warn]=useState('')
  const r=view.repair
  useEffect(()=>{
    if(r?.version_id)document.dispatchEvent(new CustomEvent('local01-artifacts'))
  },[r?.version_id])
  if(!r)return view.preflight?.status==='passed'?null:<small>工作台服务更新后可使用 AI 修订。</small>
  if(!r.available&&r.phase==='idle')return null
  const active=repairing(view)
  function start(){
    const nav=current()
    if(nav.active!==view.project_id||revisionJournal(nav.journalWorkspace,view.project_id).read()||
      document.querySelector('.ls-artifacts .ls-artifact-edit,.ls-review-revision .ls-artifact-edit')){
      warn('另有手动修订或保存回执待处理，请先完成或取消。')
      return
    }
    warn('')
    submit()
  }
  return <div className="ls-ai-repair" data-repair={r.phase}>
    {r.filename&&<p>已另存「{r.filename}」 · {r.note}</p>}
    {r.phase==='blocked'&&<p>{blocked[r.reason||'']||'新版暂时不能预审'}。已保留原版选材，请从项目目录查看新版。</p>}
    {r.phase==='question'&&<p>需要你决定 · {r.note} 请先把决定写入设计稿，原稿未改动。</p>}
    {r.phase==='failed'&&<p>{failures[r.reason||'']||'本轮未取得可用的修订结果'}。未改动原稿，未自动重发。</p>}
    {(r.available||active)&&<button className="primary" type="button" onClick={start} disabled={disabled||active}>
      {active?<LoaderCircle aria-hidden/>:<Sparkles aria-hidden/>}
      {active?r.phase==='writing'?'正在按本版问题修订…':'正在核验新版并匹配材料…':'AI 一键修订并预审'}
    </button>}
    {r.available&&<small>依据当前问题另存一版 GDD，重新核验。材料齐备时跳过可选访谈，自动预审一次。会使用模型额度，不签认、不导出。</small>}
    {warning&&<p role="alert">{warning}</p>}
  </div>
}
