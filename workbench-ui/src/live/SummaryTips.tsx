// ADR-0031/35. Keep notifications independent of the currently open side panel.
import {createContext,useCallback,useEffect,useLayoutEffect,useRef,useState} from 'react'
import {createPortal} from 'react-dom'
import {CircleCheck,CircleX,LoaderCircle} from 'lucide-react'

type Channel='action'|'catalog'|'evidence'|'preflight'
type Tone='error'|'success'|'running'
type Tip={channel:Channel;id:number;text:string;tone:Tone;scope:string}
type Signal=(channel:Channel,text?:string,tone?:Tone)=>void
export const SummaryTips=createContext<Signal>(()=>{})

export function useSummaryTips(scope:string,preflight:string){
  // A modal is in the browser top layer. Keep the fixed status above it and return it to the page on close.
  const [modal,host]=useState<HTMLDialogElement|null>(null)
  useLayoutEffect(()=>{
    if(!preflight){host(null);return}
    const sync=()=>host(document.querySelector<HTMLDialogElement>('dialog.ls-review-dialog:modal'))
    sync()
    // showModal moves focus synchronously, before the deferred toggle event.
    const focus=()=>{if(!modal?.open)sync()}
    document.addEventListener('focusin',focus,true)
    document.addEventListener('toggle',sync,true)
    document.addEventListener('close',sync,true)
    return ()=>{
      document.removeEventListener('focusin',focus,true)
      document.removeEventListener('toggle',sync,true)
      document.removeEventListener('close',sync,true)
    }
  },[scope,preflight,modal])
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
  if(preflight)visible.unshift({scope,channel:'preflight',id:0,text:preflight,tone:'running'})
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
  </div>,preflight&&modal?.isConnected&&modal.open?modal:document.body)
  return {signal,layer}
}
