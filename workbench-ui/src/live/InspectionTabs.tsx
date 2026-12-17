// AD-8/10, ADR-0031/35. Keep all panels mounted so switching never reloads an original or loses expanded checks.
import {useId,useRef,useState,type ReactNode} from 'react'

type Props={count?:number;checks:ReactNode;mechanics:ReactNode;graph:(active:boolean)=>ReactNode;footer:ReactNode}

export function InspectionTabs({count,checks,mechanics,graph,footer}:Props){
  const id=useId()
  const [active,select]=useState(0)
  const labels=['GDD各阶段核验',count==null?'玩家操作与规则':'玩家操作与规则 · '+count+' 个机制','依赖关系图']
  const buttons=useRef<(HTMLButtonElement|null)[]>([])
  return <>
    <header className="ls-inspection-tabs">
      <div role="tablist" aria-label="本版核验内容">
        {labels.map((label,i)=><button key={i} type="button" role="tab" id={id+'-tab-'+i}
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
          }}>{label}</button>)}
      </div>
      <button type="button" aria-label="关闭" onClick={event=>event.currentTarget.closest('dialog')?.close()}>×</button>
    </header>
    {[checks,mechanics,graph(active===2)].map((content,i)=><div key={i} className="ls-inspection-body ls-evidence"
      role="tabpanel" id={id+'-panel-'+i} aria-labelledby={id+'-tab-'+i} hidden={i!==active} tabIndex={0}>
      {content}
      {footer}
    </div>)}
  </>
}
