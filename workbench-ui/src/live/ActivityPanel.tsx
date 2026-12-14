// ADR-0035. The journal is local to this tab, pairing and workspace. No message bodies or paths.
import { useLayoutEffect,useRef,useState } from 'react'
import { Bell } from 'lucide-react'
import { current,label } from './navigation.ts'
import { advance,captions,initialFeed,type Change } from './activity.ts'

function restore(key:string){
  try{
    const data=JSON.parse(sessionStorage.getItem(key)||'null')
    if(Array.isArray(data?.items)&&Array.isArray(data?.marks)&&Number.isInteger(data.unread)&&
      data.items.every((i:any)=>i&&typeof i.label==='string'&&Number.isFinite(i.time)&&Object.hasOwn(captions,i.status))&&
      data.marks.every((m:any)=>Array.isArray(m)&&typeof m[0]==='string'&&m[1]?.status))return data as ReturnType<typeof initialFeed>
  }catch{ /* Storage can be disabled. */ }
  return initialFeed()
}
export function useActivity(summary:boolean){
  const key='local01.activity.'+current().journalWorkspace
  const [feed,update]=useState(()=>restore(key))
  const reveal=useRef(false)
  useLayoutEffect(()=>{
    function receive(event:Event){
      const change=(event as CustomEvent<Change>).detail
      if(change&&typeof change.label==='string')update(old=>advance(old,change))
    }
    document.addEventListener('local01-activity',receive)
    return ()=>document.removeEventListener('local01-activity',receive)
  },[])
  useLayoutEffect(()=>{
    try{sessionStorage.setItem(key,JSON.stringify(feed))}catch{ /* Retain the in-memory window. */ }
  },[key,feed])
  function seen(){update(old=>old.unread?{...old,unread:0}:old)}
  function show(){
    const list=document.getElementById('studio-activity')
    if(!list)return
    list.scrollTop=0
    list.scrollIntoView({block:'nearest'})
    list.focus({preventScroll:true})
    seen()
  }
  useLayoutEffect(()=>{if(summary&&reveal.current){reveal.current=false;show()}},[summary])
  const count=feed.unread
  const notice=count>0&&<button className="ls-activity-alert" title="查看最新活动" aria-label={'查看活动记录，'+count+' 条新结果'}
    onClick={()=>{if(summary)show();else{reveal.current=true;current().setRight(true)}}}>
    <Bell/><span>{count}</span></button>
  const nav=current()
  const panel=<section className="ls-activity" aria-label="活动记录">
    <div className="ls-row"><b>活动记录</b>
      {count>0&&<button onClick={show}>查看 {count} 条新结果</button>}</div>
    <div role="log" aria-label="工作台活动" aria-live="polite" aria-relevant="additions" tabIndex={0}
      id="studio-activity" onFocus={seen} onClick={seen} onScroll={e=>{if(!e.currentTarget.scrollTop)seen()}}>
      {!feed.items.length&&<p>暂无活动</p>}
      {feed.items.map((item,i)=>{
        const project=item.project&&nav.projects.find(p=>p.navigation?.project_id===item.project)
        return <div key={item.time+'-'+(feed.items.length-i)} data-state={item.status}>
          <time>{new Date(item.time).toLocaleTimeString('zh-CN',{hour12:false})}</time>
          <span>{project?label(project)+' · ':''}{item.label}</span>
          <strong>{captions[item.status]}</strong>
        </div>
      })}
    </div>
  </section>
  return {panel,notice}
}
