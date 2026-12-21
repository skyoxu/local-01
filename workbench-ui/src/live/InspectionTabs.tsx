// AD-8/10, ADR-0031/35. Keep all panels mounted so switching never reloads an original or loses expanded checks.
import {useEffect,useId,useRef,useState,type ReactNode} from 'react'

import {FileCheck2,Table2,Workflow,X} from 'lucide-react'
const symbols=[FileCheck2,Table2,Workflow]

type Props={message:string;jump?:number;count?:number;checks:ReactNode;mechanics:ReactNode;graph:(active:boolean)=>ReactNode;footer:ReactNode}

export function InspectionTabs({message,jump,count,checks,mechanics,graph,footer}:Props){
  const id=useId()
  const [active,select]=useState(0)
  useEffect(()=>{if(jump){select(2);document.getElementById(id+'-tab-2')?.focus()}},[jump,id])
  const labels=['GDD各阶段核验',count==null?'玩家操作与规则':'玩家操作与规则 · '+count+' 个机制','依赖关系图']
  return <>
    <InspectionHeader {...{id,labels,active,select}} withIcons name="本版核验内容" close="关闭"/>
    {[checks,mechanics,graph(active===2)].map((content,i)=><div key={i} className="ls-inspection-body ls-evidence"
      role="tabpanel" id={id+'-panel-'+i} aria-labelledby={id+'-tab-'+i} hidden={i!==active} tabIndex={0}>
      {message&&active===i&&<p role="status">{message}</p>}
      {content}
      {footer}
    </div>)}
  </>
}

type HeaderProps={id:string;labels:string[];active:number;select:(index:number)=>void;name:string;close:string;withIcons?:boolean}
export function InspectionHeader({id,labels,active,select,name,close,withIcons}:HeaderProps){
  const buttons=useRef<(HTMLButtonElement|null)[]>([])
  return <header className="ls-inspection-tabs">
      <div role="tablist" aria-label={name}>
        {labels.map((label,i)=>{const Symbol=symbols[i];return <button key={i} type="button" role="tab" id={id+'-tab-'+i}
          ref={node=>{buttons.current[i]=node}} aria-selected={active===i} tabIndex={active===i?0:-1}
          aria-controls={id+'-panel-'+i} onClick={()=>select(i)}
          onKeyDown={event=>{
            const target=event.key==='Home'?0:event.key==='End'?labels.length-1:
              ['ArrowRight','ArrowLeft'].includes(event.key)?
                (i+labels.length+(event.key==='ArrowRight'?1:-1))%labels.length:null
            if(target==null)return
            event.preventDefault()
            select(target)
            buttons.current[target]?.focus()
          }}>{withIcons&&Symbol&&<Symbol aria-hidden="true" size={17}/>}{label}</button>})}
      </div>
      <button type="button" aria-label={close} onClick={event=>event.currentTarget.closest('dialog')?.close()}>{withIcons?<X size={19} aria-hidden="true"/>:'×'}</button>
    </header>
}
