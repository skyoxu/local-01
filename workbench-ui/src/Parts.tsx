import { useState, type ReactNode } from 'react'
import * as D from '@radix-ui/react-dialog'
import * as M from '@radix-ui/react-dropdown-menu'
import { Command } from 'cmdk'
import { Check, CornerDownLeft, FileText, Folder, MessageCircle, Search, X, Bot, Globe, Feather } from 'lucide-react'
import { filters, search, type Hit, type Space } from './examples.ts'
import type { Product } from './model.ts'

export const Icon=({id}:{id:string})=><span className={'badge '+id}>{id==='research'?<Globe/>:<Feather/>}</span>
export function Menu({label,trigger,items,up=false}:{label:string;trigger:ReactNode;items:[ReactNode,string,()=>void][];up?:boolean}){
  return <M.Root><M.Trigger className="trigger" title={label} aria-label={label}>{trigger}</M.Trigger>
    <M.Portal><M.Content className="pop" side={up?'top':'bottom'} align="start" sideOffset={5} collisionPadding={8}
      onCloseAutoFocus={e=>{if(document.querySelector('[role="dialog"]'))e.preventDefault()}}>
      {items.map(([icon,name,action])=><M.Item key={name} onSelect={action}>{icon}{name}</M.Item>)}
    </M.Content></M.Portal></M.Root>
}
export function Modal({close,title,children,kind=''}:{close:()=>void;title:string;children:ReactNode;kind?:string}){
  return <D.Root open onOpenChange={v=>{if(!v)close()}}><D.Portal>
    <D.Overlay className="overlay"/><D.Content className={'modal '+kind} aria-describedby={undefined}>
      <D.Title className={kind?'sr':''}>{title}</D.Title>{children}
      <D.Close className="close" aria-label="关闭弹窗"><X/></D.Close>
    </D.Content></D.Portal></D.Root>
}
export function NameForm({initial,save}:{initial:string;save:(name:string)=>void}){
  const [name,set]=useState(initial)
  return <form onSubmit={e=>{e.preventDefault();if(name.trim())save(name.trim())}}>
    <input value={name} maxLength={72} aria-label="名称" placeholder="输入名称" onChange={e=>set(e.target.value)}/>
    <footer><D.Close type="button">取消</D.Close><button className="solid" disabled={!name.trim()}><Check/>确定</button></footer>
  </form>
}
function match(s:string,q:string){
  const i=s.toLowerCase().indexOf(q.trim().toLowerCase())
  if(i<0||!q.trim())return s
  return <>{s.slice(0,i)}<mark>{s.slice(i,i+q.trim().length)}</mark>{s.slice(i+q.trim().length)}</>
}
export function Finder({data,go,close,product}:{data:Space[];go:(h:Hit)=>void;close:()=>void;product:Product}){
  const [q,set]=useState(''),[filter,setFilter]=useState('全部')
  const hits=search(data,q,filter,product)
  return <Modal close={close} title="全局搜索" kind="finder">
    <Command label="搜索工作区" shouldFilter={false} loop>
      <div className="query"><Search/><Command.Input placeholder="搜索聊天、项目、文件和子智能体" value={q} onValueChange={set}/></div>
      <div className="chips">{filters.map(f=><button key={f} aria-pressed={filter===f} onClick={()=>setFilter(f)}>{f}</button>)}</div>
      <Command.List>
        <Command.Empty>没有找到匹配的内容</Command.Empty>
        <Command.Group heading={q?'搜索结果':'工作区'}>
          {hits.map(({kind,label,excerpt,p,i},j)=><Command.Item key={[filter,p,i,kind,j].join('/')} value={String(j)} onSelect={()=>go(hits[j])}>
            {kind==='文件'?<FileText/>:kind==='项目'?<Folder/>:kind==='聊天'?<MessageCircle/>:<Bot/>}
            <div><strong>{match(label,q)}</strong><small>{match(excerpt,q)}</small></div>
            <span>{data[p].threads[i].archived&&kind==='聊天'?'已归档':kind}</span><CornerDownLeft/>
          </Command.Item>)}
        </Command.Group>
      </Command.List><footer>↑ ↓ 选择　 Enter 打开　 Esc 关闭</footer>
    </Command>
  </Modal>
}
export function Cover(){
  return <svg className="cover" viewBox="0 0 150 100" aria-hidden preserveAspectRatio="xMidYMid slice">
    <rect width="150" height="100" fill="#f7ecd5"/><circle cx="100" cy="33" r="20" fill="#df6642"/>
    <path d="M0 53 19 48 29 52 67 15 113 55 150 32V100H0" fill="#adbcb5"/>
    <path d="M47 35 67 15 90 35 74 28 71 31 66 27 56 34 57 30Z" fill="#fff8e8"/>
    <path d="M0 37Q42 42 66 66Q113 54 150 48V100H0" fill="#668992"/>
    <path d="M0 75 39 79 Q105 76 150 59V100H0" fill="#335865"/>
    <path d="M0 65Q52 75 150 94V100H0" fill="#163743"/>
    <g fill="#25373c">{[0,1,2,3].map(i=><g key={i} transform={'translate(36 '+(36+i*10)+') scale('+(0.76+i*.12)+')'}>
      <rect x="-10" y="0" width="20" height="11"/><path d="M-22 2Q-11 1 0-9Q11 1 22 2L14 5H-14Z"/>
      <path stroke="#f6b673" d="M-6 6v3m6-3v3m6-3v3"/></g>)}<path d="M34 30 36 10 38 30Z"/></g>
    <path d="M115 17q4-2 6 1q2-4 6-4M87 42q4-2 6 1q2-4 6-4" fill="none" stroke="#153947"/>
  </svg>
}
