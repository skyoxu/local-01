import { useEffect, useRef, useState } from 'react'
import { AssistantRuntimeProvider, useExternalStoreRuntime, ThreadPrimitive as T, MessagePrimitive as M } from '@assistant-ui/react'
import { ArrowDown, ArrowUp, Check, ChevronRight, Copy, FileText, GitBranch, Paperclip, Pencil, Plus, X, ArrowUpRight, Square, RotateCcw } from 'lucide-react'
import type { Playback } from './playback.ts'
import { Cover, Icon, Menu } from './Parts.tsx'
import { guide, type Chat } from './examples.ts'
import { getRoom,validateTxt,type Product, type Room } from './model.ts'

export type View={
  play:Playback;chat:Chat;product:Product;agent?:string;refresh:()=>void;send:(key?:string)=>void
  panel:(id:string)=>void;branch:(at:number)=>void;jump?:{at:number;key?:string};identity:string
}
export function CopyButton({text}:{text:string}){
  const [ok,set]=useState(false)
  return <button aria-label={ok?'已复制':'复制'} title="复制" onClick={async()=>{
    try{await navigator.clipboard.writeText(text);set(true);setTimeout(()=>set(false),1400)}
    catch{window.prompt('请手动复制',text)}
  }}>{ok?<Check/>:<Copy/>}</button>
}
export function Composer({view}:{view:View}){
  const {agent,chat,product,send,refresh}=view
  const r=getRoom(chat,agent),input=useRef<HTMLTextAreaElement>(null),file=useRef<HTMLInputElement>(null)
  const busy=view.play.busy(r)
  const mode=product.skills.find(s=>s.id===r.mode)
  const patch=(data:Partial<Room>)=>{Object.assign(r,data);refresh()}
  const focus=()=>requestAnimationFrame(()=>input.current?.focus())
  const name=agent?product.skills.find(s=>s.id===agent)!.name:'主会话'
  return <div className="entry">
    {r.error&&<div className="error" role="alert">{r.error}<button onClick={()=>patch({error:undefined})}><X/></button></div>}
    <div className="composer">
      {r.file&&<button className="chip" title="移除附件" onClick={()=>patch({file:undefined})}><FileText/>{r.file}<X/></button>}
      <textarea aria-label={name+'输入'} ref={input} rows={1} value={r.draft} placeholder={agent?'继续追问'+name+'…':'有什么想法？'}
        onChange={e=>patch({draft:e.target.value})} onKeyDown={e=>{
          if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&e.keyCode!==229){e.preventDefault();if(!busy)send(agent)}
        }}/>
      <div className="line">
        <input ref={file} type="file" hidden accept=".txt" onChange={e=>{
          const f=e.target.files?.[0];if(!f)return
          const error=validateTxt(f)
          patch(error?{error}:{file:f.name,error:undefined});e.target.value=''
        }}/>
        <Menu label={name+'添加内容'} up trigger={<Plus/>} items={[
          [<Paperclip/>,'添加 TXT 文件',()=>file.current?.click()],
          ...(agent?[]:product.skills.map(s=>[<Icon id={s.id}/>,s.name,()=>{patch({mode:s.id});focus()}] as [React.ReactNode,string,()=>void]))
        ]}/>
        {mode&&<button className="chip" aria-label={'退出'+mode.name} onClick={()=>{patch({mode:undefined});focus()}}><Icon id={mode.id}/>{mode.name}<X/></button>}
        {busy?<button className="send" aria-label={'停止'+name} onClick={()=>{view.play.stop(r);refresh();focus()}}><Square size={12} fill="currentColor"/></button>:
        <button className="send" aria-label={'发送到'+name} disabled={!r.draft.trim()&&!r.file} onClick={()=>{send(agent);focus()}}><ArrowUp/></button>}
      </div>
    </div><small className="hint">本地预览 · 示例回复，刷新后重置</small>
  </div>
}
export function AgentRows({view}:{view:View}){
  const list=view.product.skills.filter(s=>view.chat.children[s.id])
  return <div className="tasks">{list.map(s=>{
    const msgs=view.chat.children[s.id].messages
    return <button key={s.id} onClick={()=>view.panel(s.id)}><Icon id={s.id}/><span>{s.name}<small>{msgs.at(-1)?.text||s.hint}</small></span>
      <ChevronRight/></button>
  })}</div>
}
function Artifact({view}:{view:View}){
  const [open,set]=useState(false)
  const agents=Object.keys(view.chat.children).filter(k=>view.chat.children[k].messages.length)
  return <>{!!agents.length&&<><button className="progress" aria-expanded={open} onClick={()=>set(!open)}>
    {agents.map(k=><Icon key={k} id={k}/>)}<span>{agents.length} 个子智能体</span><ChevronRight className={open?'rot':''}/></button>
    {open&&<AgentRows view={view}/>}</>}
  </>
}
function Row({view,index}:{view:View;index:number}){
  const r=getRoom(view.chat,view.agent),m=r.messages[index]
  if(!m)return null
  const last=index===r.messages.length-1,busy=last&&view.play.busy(r)
  const notice=m.role==='notice',user=m.role==='user'
  return <M.Root className={'row '+m.role} data-row={index}>
    {m.part==='guide'&&<Artifact view={view}/>}
    {m.file&&<div className="filename"><FileText/>{m.file}</div>}
    {notice?<button className="notice" onClick={()=>view.panel(view.product.skills.find(s=>m.text.includes(s.name))?.id??'agents')}>{m.text}<ChevronRight/></button>:
      <div className="words"><M.Parts/></div>}
    {m.part==='guide'&&<button className="paper" onClick={()=>view.panel('doc')}>
      <Cover/><span><b>{guide}</b><small>行程文档 · 3 天 2 夜</small></span><ArrowUpRight/>
    </button>}
    {view.play.interrupted(m)&&<small>已停止生成</small>}
    {!notice&&!busy&&<div className="actions"><CopyButton text={m.text}/>
      {user?<button title="放回输入框编辑" aria-label="放回输入框编辑" onClick={e=>{
        r.draft=m.text+(r.draft?'\n'+r.draft:'');view.refresh()
        e.currentTarget.closest('.conversation')?.querySelector('textarea')?.focus()
      }}><Pencil/></button>:!view.agent&&<button title="在新聊天中创建分支" aria-label="在新聊天中创建分支" onClick={()=>view.branch(index)}><GitBranch/></button>}
      {!user&&last&&!m.part&&<button aria-label="重新生成" title="重新生成示例回复" onClick={()=>{view.play.start(r);view.refresh()}}><RotateCcw/></button>}
    </div>}
  </M.Root>
}
export function Conversation({view}:{view:View}){
  const r=getRoom(view.chat,view.agent)
  const root=useRef<HTMLDivElement>(null)
  const messages=r.messages.map((m,i)=>({id:String(i),role:m.role==='user'?'user' as const:'assistant' as const,content:m.text||'附件'}))
  const runtime=useExternalStoreRuntime({messages,convertMessage:m=>m,isRunning:view.play.busy(r),onNew:async()=>{}})
  useEffect(()=>{
    const hit=view.jump
    if(!hit||hit.key!==view.agent)return
    const id=requestAnimationFrame(()=>{
      const node=root.current?.querySelector('[data-row="'+hit.at+'"]')
      node?.scrollIntoView({block:'center'})
      node?.animate([{backgroundColor:'#f7db8780'},{backgroundColor:'transparent'}],{duration:1750})
    })
    return ()=>cancelAnimationFrame(id)
  },[view.jump,view.agent])
  return <AssistantRuntimeProvider runtime={runtime}><T.Root ref={root} className={'conversation '+(!messages.length?'blank':'')}>
    {!messages.length?<h1>{view.agent?'给助手一项任务':'今天想做什么？'}</h1>:<T.Viewport className="scroll">
      <div className="feed"><T.Messages>{({message})=><Row view={view} index={Number(message.id)}/>}</T.Messages></div>
      <T.ScrollToBottom className="down" aria-label="回到最新消息"><ArrowDown/></T.ScrollToBottom>
    </T.Viewport>}
    <Composer view={view}/>
  </T.Root></AssistantRuntimeProvider>
}
