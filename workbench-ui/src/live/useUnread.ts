// ADR-0031/35. Read positions stay in this browser. Never persist message text.
import {useLayoutEffect,useRef,useState} from 'react'
import type {Navigation,Thread} from './navigation.ts'

export function useUnread(nav:Navigation){
  const {journalWorkspace,projects,active,thread}=nav
  const memory=useRef(new Map<string,number>())
  const known=useRef(new Set<string>())
  const [unread,setUnread]=useState(new Set<Thread>())
  useLayoutEffect(()=>{
    const prefix='local01.seen.'+journalWorkspace+'.'
    function update(){
      const next=new Set<Thread>()
      for(const project of projects){
        const info=project.navigation
        if(!info) continue
        const scope=prefix+info.project_id+'.'
        for(const item of info.threads){
          const key=scope+item.thread_id
          const cursor=item.reply_cursor||0
          let saved=memory.current.get(key)
          if(saved===undefined){
            try {
              const raw=localStorage.getItem(key)
              if(raw!==null&&/^\d+$/.test(raw)) saved=Number(raw)
            } catch { /* Keep an in-memory position in restricted browsers. */ }
          }
          const reading=active===info.project_id&&thread===item.thread_id&&!document.hidden
          // First visit establishes a baseline, including existing historical threads.
          const value=reading?Math.max(cursor,saved??0):(saved??(known.current.has(scope)?0:cursor))
          if(cursor>value) next.add(item)
          if(saved!==value){
            try { localStorage.setItem(key,String(value)) } catch { /* Optional storage. */ }
          }
          memory.current.set(key,value)
        }
        known.current.add(scope)
      }
      setUnread(next)
    }
    function changed(event:StorageEvent){
      if(!event.key?.startsWith(prefix)||!event.newValue) return
      memory.current.set(event.key,Number(event.newValue))
      update()
    }
    update()
    window.addEventListener('storage',changed)
    document.addEventListener('visibilitychange',update)
    return ()=>{
      window.removeEventListener('storage',changed)
      document.removeEventListener('visibilitychange',update)
    }
  },[journalWorkspace,projects,active,thread])
  return unread
}
