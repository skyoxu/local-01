// ADR-0031/35. Retry one read after a lost response, never the command that produced it.
import {useEffect,useRef} from 'react'

export function useDeliveryReadback(scope:object,read:()=>void){
  const latest=useRef(read)
  latest.current=read
  const retry=useRef<number|undefined>(undefined)
  const unresolved=useRef(false)
  function clear(){
    window.clearTimeout(retry.current)
    retry.current=undefined
    unresolved.current=false
  }
  function check(){
    if(!unresolved.current)return
    window.clearTimeout(retry.current)
    retry.current=undefined
    latest.current()
  }
  useEffect(()=>{
    window.addEventListener('online',check)
    return ()=>{window.removeEventListener('online',check);clear()}
  },[scope])
  return {clear,failed(afterWrite:boolean){
    unresolved.current=true
    if(afterWrite&&retry.current===undefined)retry.current=window.setTimeout(check,1500)
  }}
}
