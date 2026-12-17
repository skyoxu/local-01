// ADR-0031/35. Keep notifications independent of the currently open side panel.
import {createContext,useCallback,useEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {CircleCheck,CircleX,LoaderCircle} from 'lucide-react'

type Channel='action'|'catalog'|'evidence'
type Tone='error'|'success'|'running'
type Tip={channel:Channel;id:number;text:string;tone:Tone;scope:string}
type Signal=(channel:Channel,text?:string,tone?:Tone)=>void
export const SummaryTips=createContext<Signal>(()=>{})

export function useSummaryTips(scope:string){
  const [items,set]=useState<Tip[]>([])
  const sequence=useRef(0)
  useEffect(()=>set(old=>old.filter(item=>item.scope===scope)),[scope])
  const signal=useCallback<Signal>((channel,text,tone='error')=>{
    const item=text&&{channel,id:++sequence.current,text,tone,scope}
    set(old=>{
      const rest=old.filter(i=>i.channel!==channel||i.scope!==scope)
      return item?[...rest,item]:rest
    })
  },[scope])
  const visible=items.filter(i=>i.scope===scope)
  const layer=visible.length>0&&createPortal(<div className="ls-summary-tips">
    {visible.map(item=>{
      const Icon={success:CircleCheck,error:CircleX,running:LoaderCircle}[item.tone]
      return <div className="ls-summary-tip" key={item.id} role="status" data-tone={item.tone} data-channel={item.channel}
        onAnimationEnd={event=>{
          if(item.tone!=='running'&&event.target===event.currentTarget)set(old=>old.filter(i=>i!==item))
        }}>
        <span className="ls-tip-content"><Icon aria-hidden="true"/><span>{item.text}</span></span>
      </div>
    })}
  </div>,document.body)
  return {signal,layer}
}
