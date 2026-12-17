// AD-8/10, ADR-0035. Never refresh the source or ask an executor during download.
import {useRef,useState} from 'react'
import {Download} from 'lucide-react'
import {columns,citation,dependencyLabel,rowName,type RuleRow,type MechanicReport} from './mechanicRows.ts'
import {workbook} from './evidenceXlsx.ts'

export type VersionInfo={filename:string;version:string;hash:string}
type Props={all:RuleRow[];visible:RuleRow[];report:MechanicReport;source:VersionInfo}

function makeBook(rows:RuleRow[],report:MechanicReport,source:VersionInfo,scope:string,now:Date){
  const links=new Map<string,string[]>()
  for(const row of rows){
    if(!row.quantity)continue
    if(!links.has(row.quantity))links.set(row.quantity,[])
    links.get(row.quantity)!.push(row.id)
  }
  const parameters=(report.quantities||[]).filter(p=>links.has(p.id))
  const metadata=[['来源文件',source.filename],['版本',source.version],['SHA-256',source.hash],
    ['机制结果 ID',report.result_id],['下载范围',scope],['导出时间 (UTC)',now.toISOString()],
    ['机制数',new Set(rows.map(r=>r.group)).size],['提取明细数',rows.filter(r=>r.id).length],
    ['未提取项数',rows.filter(r=>!r.id).length]]
  return workbook([
    {name:'机制与明细',widths:[9,28,32,21,16,58,32,40],columns,rows:rows.map(r=>({
      status:r.status,values:[r.seq,r.title+'\n'+r.group,rowName(r),r.type,
        r.refs.map((_,i)=>citation(r,i)).join('\n'),r.refs.map((_,i)=>citation(r,i,true)).join('\n'),
        r.dependencies.map(d=>dependencyLabel(r,d)).join('\n'),r.notes]
    }))},
    {name:'数值参数',columns:['参数 ID','名称','关联明细'],widths:[30,32,56],
      rows:parameters.map(q=>({values:[q.id,q.label,(links.get(q.id)||[]).join('\n')]}))},
    {name:'版本信息',columns:['项目','内容'],widths:[26,80],rows:metadata.map(values=>({values}))}
  ])
}

export function DownloadRules({all,visible,report,source}:Props){
  const dialog=useRef<HTMLDialogElement>(null)
  const [error,setError]=useState('')
  function save(filtered:boolean){
    const now=new Date(),scope=filtered?'当前筛选结果':'全部'
    try{
      const blob=makeBook(filtered?visible:all,report,source,scope,now)
      const a=document.createElement('a')
      a.href=URL.createObjectURL(blob)
      a.download='玩家操作与规则-'+scope+'-'+now.toISOString().replace(/\D/g,'').slice(0,17)+'.xlsx'
      document.body.append(a)
      try{a.click()}finally{a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000)}
      dialog.current?.close()
    }catch(e){setError(e instanceof Error?e.message:'生成 Excel 失败，请重试。')}
  }
  return <>
    <button type="button" className="download-rules" onClick={()=>{setError('');dialog.current?.showModal()}}>
      <Download size={16}/> 下载 Excel</button>
    <dialog className="rule-peek" aria-label="选择下载范围" ref={dialog} onClose={e=>e.stopPropagation()}>
      <h3>选择下载范围</h3>
      <p>本版机制与明细、数值参数和版本信息将一起保存。行数包含未提取项。</p>
      <div className="rule-tools">
        <button type="button" onClick={()=>save(false)}>全部下载 · {all.length} 行</button>
        <button type="button" disabled={!visible.length} onClick={()=>save(true)}>下载当前筛选结果 · {visible.length} 行</button>
        <button type="button" onClick={()=>dialog.current?.close()}>取消</button>
      </div>
      {error&&<p role="alert">{error}</p>}
    </dialog>
  </>
}
