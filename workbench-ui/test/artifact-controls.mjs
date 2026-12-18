// Exercise Studio's handlers against an isolated, tab-local session (AD-6, ADR-0031).
import vm from 'node:vm'
import {transformSync} from 'esbuild'
import * as runtime from 'react/jsx-runtime'
import * as artifacts from '../src/live/artifacts.ts'
import {readFileSync} from 'node:fs'

export function tab(){
  const entries=new Map()
  return {entries,getItem:key=>entries.get(key)??null,setItem:(key,value)=>entries.set(key,value),
    removeItem:key=>entries.delete(key)}
}

// Mount catalog effects only when the test supplies an event target.
export function catalogControl(component,props,imports={},document){
  let cursor=0
  const slots=[]
  function useState(value){
    const i=cursor++
    if(i===slots.length)slots.push(typeof value==='function'?value():value)
    return [slots[i],next=>{slots[i]=typeof next==='function'?next(slots[i]):next}]
  }
  const useRef=value=>useState(()=>({current:value}))[0]
  function useEffect(fn,deps){
    if(component==='ArtifactLineage'){fn();return}
    if(!document)return
    const slot=useRef()
    if(slot.current&&deps?.every((value,i)=>Object.is(value,slot.current.deps[i])))return
    slot.current?.cleanup?.()
    slot.current={deps,cleanup:fn()}
  }
  function useEffectEvent(fn){
    const latest=useRef(fn)
    latest.current=fn
    return (...args)=>latest.current(...args)
  }
  const react={useContext:()=>()=>{},useState,useRef,useEffect,useEffectEvent,useCallback:fn=>useRef(fn).current}
  const modules={react,'react/jsx-runtime':runtime,'./artifacts.ts':artifacts,
    './ConfirmRefresh.tsx':{ConfirmRefresh:function ConfirmRefresh(){}},...imports}
  const source=component==='ArtifactLineage'?readFileSync('src/live/ArtifactLineage.tsx','utf8'):
    readFileSync('src/live/ArtifactCatalog.tsx','utf8')
  const {code}=transformSync(source,{loader:'tsx',format:'cjs',jsx:'automatic'})
  const module={exports:{}}
  vm.runInNewContext(code,{module,document,TextEncoder,crypto,require:name=>modules[name]??{}})
  return (type,match=()=>true)=>{
    cursor=0
    const nodes=[module.exports[component](props)]
    for(const node of nodes){
      if(!node?.props)continue
      if((node.type===type||node.type?.name===type)&&match(node.props))return node.props
      nodes.push(...[node.props.children].flat(Infinity))
    }
  }
}
