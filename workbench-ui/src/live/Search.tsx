import { useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { Command } from 'cmdk'
import { Bot,Folder,MessageCircle,Search,X } from 'lucide-react'
import {entries} from './native.ts'

export function Finder({close}:{close:()=>void}){
  const [q,set]=useState(''),[kind,filter]=useState('全部')
  const term=q.trim().toLowerCase()
  const rows=entries().filter(e=>(kind==='全部'||kind===e.kind)&&(e.title+' '+e.text).toLowerCase().includes(term))
  return <Dialog.Root open onOpenChange={open=>{if(!open)close()}}><Dialog.Portal>
    <Dialog.Overlay className="ls-shade"/><Dialog.Content className="ls-find">
      <Dialog.Title className="project-chat-input-label">搜索工作区</Dialog.Title>
      <Command loop shouldFilter={false} label="搜索工作区">
        <div className="ls-row"><Search/><Command.Input placeholder="搜索项目、对话、消息和子会话" value={q} onValueChange={set}/>
          <Dialog.Close aria-label="关闭搜索"><X/></Dialog.Close></div>
        <div className="ls-chips">{['全部','项目','对话','消息','子会话'].map(k=><button key={k} aria-pressed={kind===k}
          onClick={()=>filter(k)}>{k}</button>)}</div>
        <Command.List>
          <Command.Empty>未找到匹配内容</Command.Empty>
          {rows.map((e,i)=>{
            const pos=e.text.toLowerCase().indexOf(term),start=Math.max(0,pos-16)
            return <Command.Item key={kind+i} value={String(i)} onSelect={()=>{close();requestAnimationFrame(e.open)}}>
              {e.kind==='项目'?<Folder/>:e.kind==='子会话'?<Bot/>:<MessageCircle/>}
              <div><b>{e.title}</b><small>{start?'…':''}{e.text.slice(start,start+80)}</small></div><small>{e.kind}</small>
            </Command.Item>
          })}
        </Command.List>
      </Command>
      <Dialog.Description>所有项目和会话名称、当前已加载的消息　 ↑ ↓ 选择　Enter 打开</Dialog.Description>
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
}
