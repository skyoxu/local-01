// ADR-0031. Project, thread and task identity remain owned by the paired desktop.
import { current,label,title } from './navigation.ts'
export const id=(name:string)=>document.getElementById(name)!
export const chat=(suffix:string)=>id('project-chat'+suffix)
export const threads=()=>chat('-threads') as HTMLSelectElement
export const ready=()=>!chat('').hidden
export const childrenOpen=()=>ready()&&!chat('-children').hidden
export const buttons=(selector:string)=>Array.from(document.querySelectorAll<HTMLButtonElement>(selector))
export const childTabs=()=>ready()?buttons('#project-chat-children-list button[role=tab]'):[]
export const messages=(child=false)=>Array.from(chat(child?'-child-timeline':'-timeline')
  .querySelectorAll<HTMLElement>('.project-chat-message'))
export const content=(row:HTMLElement)=>row.querySelector('.project-chat-content')?.textContent||''
export const author=(row:HTMLElement)=>row.querySelector('.project-chat-author')?.textContent||''
export function jump(node:HTMLElement){
  if(!node.isConnected)return
  node.scrollIntoView({block:'center'})
  node.animate([{backgroundColor:'#ffe8a8'},{backgroundColor:'transparent'}],{duration:1400})
}
export function choose(option:HTMLOptionElement){
  const select=threads()
  if(!ready()||select.disabled||!select.contains(option))return
  if(select.value!==option.value){
    select.value=option.value
    select.dispatchEvent(new Event('change',{bubbles:true}))
  }
}
export function keyboard(e:KeyboardEvent){
  if(e.key!=='Enter'||e.shiftKey||e.altKey||e.ctrlKey||e.metaKey||e.repeat||e.isComposing||
    e.keyCode===229||e.defaultPrevented)return
  const target=e.target
  if(!(target instanceof HTMLTextAreaElement)||target.readOnly||target.disabled)return
  const child=target===chat('-child-text')
  if(!child&&target!==chat('-text'))return
  const button=chat(child?'-child-send':'-send') as HTMLButtonElement
  e.preventDefault()
  if(!button.disabled&&button.form===target.form&&target.form)target.form.requestSubmit(button)
}
export type Entry={kind:string;title:string;text:string;open:()=>void}
export function entries(){
  const rows:Entry[]=[]
  const nav=current()
  for(const p of nav.projects){
    rows.push({kind:'项目',title:label(p),text:p.navigation?.title?p.name:'',open:()=>void nav.open(p)})
    for(const t of p.navigation?.threads||[])rows.push({kind:'对话',title:title(p,t),text:label(p),
      open:()=>void nav.open(p,t.thread_id)})
  }
  if(!ready())return rows
  for(const b of childTabs())rows.push({kind:'子会话',title:b.textContent||'',text:'打开子会话',open:()=>{if(b.isConnected)b.click()}})
  for(const child of childrenOpen()?[false,true]:[false]){
    for(const node of messages(child)){
      const body=content(node)
      if(body)rows.push({kind:'消息',title:(child?'子会话 · ':'')+author(node),text:body,open:()=>jump(node)})
    }
  }
  return rows
}
// ADR-0031/35. Navigation and late layout changes share one independent anchor per pane.
function followLatest(log:HTMLElement){
  let identity='',frame=0,pinned=false
  const align=()=>{
    if(pinned&&log.clientHeight)log.scrollTop=log.scrollHeight
  }
  const scrolled=()=>{
    if(identity&&log.clientHeight&&log.closest('.ls-slot'))pinned=log.scrollHeight-log.scrollTop-log.clientHeight<=2
  }
  const layout=new ResizeObserver(align)
  layout.observe(log)
  log.addEventListener('scroll',scrolled,{passive:true})
  return {
    select(key:string){
      const next=log.childElementCount?key:''
      if(next===identity)return
      identity=next
      cancelAnimationFrame(frame)
      pinned=Boolean(next)
      if(pinned){
        align()
        frame=requestAnimationFrame(align)
      }
    },
    close(){
      cancelAnimationFrame(frame)
      layout.disconnect()
      log.removeEventListener('scroll',scrolled)
    }
  }
}
export function observe(refresh:()=>void){
  const main=followLatest(chat('-timeline')),child=followLatest(chat('-child-timeline'))
  const sync=()=>{
    const nav=current()
    const thread=ready()&&nav.active&&nav.thread?JSON.stringify([nav.active,nav.thread]):''
    main.select(thread)
    const tab=childrenOpen()&&chat('-children-list').querySelector<HTMLElement>('[aria-selected=true]')
    child.select(thread&&tab&&tab.dataset.childId?JSON.stringify([thread,tab.dataset.childId]):'')
  }
  const observer=new MutationObserver(()=>{sync();refresh()})
  sync()
  for(const node of [id('projects'),id('active-title'),chat('-threads'),chat('-timeline'),chat('-child-timeline'),
      chat('-children-list'),chat('-more-children'),chat('-new'),chat('-children'),chat('')]){
    const detail=![chat(''),chat('-children')].includes(node)
    observer.observe(node,{subtree:detail,childList:detail,characterData:detail,attributes:true,
      attributeFilter:['hidden','disabled','aria-selected','aria-current','data-right']})
  }
  return ()=>{observer.disconnect();main.close();child.close()}
}
