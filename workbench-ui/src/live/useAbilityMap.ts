// ADR-0035/53. No catalog access until requested. Never merge pages from different revisions.
import {useLayoutEffect,useRef,useState} from 'react'
import {current} from './navigation.ts'
import type {Link,sourceIndex} from './graphLayers.ts'

export type Pin={version:string;sha:string;result:string}
const errors:Record<string,string>={
  not_configured:'本机尚未配置 Local 04 知识库。',no_catalog:'未找到 v2.6 创作包。',
  busy:'知识库正在使用中，请稍后重试。',timeout:'知识库查询超时。'
}
type Result={edges:Link[];valid:()=>boolean;truncated:boolean;version:string}

export function useAbilityMap(index:ReturnType<typeof sourceIndex>,pin?:Pin){
  const [data,set]=useState<Result>()
  const [message,say]=useState('')
  const [busy,wait]=useState(false)
  const pending=useRef<AbortController|undefined>(undefined)
  useLayoutEffect(()=>()=>pending.current?.abort(),[])
  const anchor=index.facts.values().next().value
  const stale='当前项目或原稿已变化，请重新打开本版核验。'
  async function load(){
    if(!pin||!anchor||pending.current)return
    const controller=new AbortController()
    const {signal}=controller
    pending.current=controller
    wait(true);say('');set(undefined)
    try{
      const {f,group}=anchor
      const focus={group:group.id,fact:f.id,kind:f.kind,line:f.sources[0].line,
        version_id:pin.version,sha256:pin.sha,result_id:pin.result}
      const {artifacts}=current()
      const edges:Link[]=[]
      const checks:Array<()=>boolean>=[]
      const pinned=()=>checks.every(check=>check())
      let offset=0,total=0,truncated=false
      do{
        const response=await artifacts('kb',{action:'graph',focus,offset,request_id:crypto.randomUUID()},{signal})
        if(signal.aborted)return
        const {result:r,valid}=response
        checks.push(valid)
        if(!pinned()){say(stale);return}
        if(r.status!=='ok'){say(errors[r.status]||'无法核实 v2.6 创作包或查询结果。');return}
        if(r.snapshot_id!=='kbc-365d668d7e98551589fe43b8'||r.catalog_version!=='2026.12.6'||
          !r.edges||r.offset!==offset||!r.scanned||r.scanned<1||r.scanned>32||
          !r.total||offset+r.scanned>r.total||(offset&&r.total!==total)){
          say(stale);return
        }
        edges.push(...r.edges)
        total=r.total;offset+=r.scanned;truncated ||= !!r.truncated
        if(offset===total)set({edges,valid:pinned,version:r.catalog_version,truncated})
        else say('正在比对原文 · '+offset+' / '+total)
      }while(offset<total)
      say('')
    }catch{
      if(!signal.aborted)say('未能核对当前稿的 Capability 候选，请确认操作权限和原稿版本后重试。')
    }finally{
      if(!signal.aborted){wait(false);pending.current=undefined}
    }
  }
  const expired=data&&!data.valid()
  return {load,busy,available:!!(anchor&&pin),data:expired?undefined:data,message:expired?stale:message}
}
