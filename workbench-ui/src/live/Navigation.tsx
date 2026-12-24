// ADR-0031, ADR-0035. The desktop owns project selection, receipts and all persistent changes.
import { useEffect,useRef,useState } from 'react'
import * as Menu from '@radix-ui/react-dropdown-menu'
import * as Dialog from '@radix-ui/react-dialog'
import {Ellipsis,Folder,FolderOpen,FolderPlus,GitFork,MessageCircle,Pencil,Pin,PinOff,SquarePen,Trash2,X} from 'lucide-react'
import {NewEdition} from './WorkingVersions.tsx'
import {useUnread} from './useUnread.ts'
import {buttons,id} from './native.ts'
import {current,projects,children,recent,label,title,type Project,type Thread} from './navigation.ts'

type Target={project:Project;thread?:Thread}
type Prompt={kind:'pick'}|{kind:'edition';project:Project}|({kind:'rename'|'hide'}&Target)
const key=(p:Project)=>p.navigation?.project_id||p.directory_id||p.name
const name=({project,thread}:Target)=>thread?title(project,thread):label(project)
const pinned=({project,thread}:Target)=>!!(thread?thread.pinned:project.navigation?.pinned)
const pinText=(target:Target)=>pinned(target)?'取消置顶':'置顶'

function Actions({target,toggle,ask,remove}:{target:Target;toggle:()=>void;ask:(p:Prompt)=>void;remove:()=>void}){
  const noun=target.thread?'会话':'项目'
  const enabled=!!target.project.navigation
  const PinIcon=pinned(target)?PinOff:Pin
  return <Menu.Root>
    <Menu.Trigger title="更多操作" aria-label={noun+'菜单 · '+name(target)}><Ellipsis/></Menu.Trigger>
    <Menu.Portal><Menu.Content className="ls-pop" sideOffset={4} align="start" collisionPadding={8}
      onCloseAutoFocus={event=>{if(document.querySelector('dialog[open],.ls-prompt'))event.preventDefault()}}>
      <Menu.Item disabled={!enabled} onSelect={toggle}><PinIcon/>{pinText(target)}</Menu.Item>
      <Menu.Item disabled={!enabled} onSelect={()=>ask({...target,kind:'rename'})}><Pencil/>重命名</Menu.Item>
      <Menu.Item className="ls-danger" disabled={!target.thread&&!target.project.directory_id} onSelect={remove}>
        <Trash2/>删除</Menu.Item>
    </Menu.Content></Menu.Portal>
  </Menu.Root>
}

export function useNavigation(closeDrawer:()=>void,create:()=>void){
  const nav=current()
  const rows=projects(nav.projects)
  const active=nav.active?rows.find(p=>p.navigation?p.navigation.project_id===nav.active:p.name===nav.selectedName):undefined
  const activeKey=active&&key(active)
  const [expanded,setExpanded]=useState<Set<string>>(new Set())
  const [prompt,show]=useState<Prompt|null>(null)
  const [busy,wait]=useState(false),[error,report]=useState('')
  const [limit,more]=useState(8)
  const createAfterPick=useRef(false)
  const pending=useRef<{next?:()=>void;superseded?:boolean}|null>(null)
  useEffect(()=>()=>{pending.current=null},[])
  useEffect(()=>{if(activeKey)setExpanded(prev=>new Set(prev).add(activeKey))},[activeKey])
  function ask(value:Prompt|null){report('');show(value)}
  async function run(job:()=>Promise<void>,kind:'edit'|'folder'|'thread'='edit'){
    // The selected project renders before its list refresh finishes. Keep the most recent
    // navigation click in that window, but never queue or repeat a mutation.
    if(pending.current){
      if(kind!=='edit')pending.current.next=()=>void run(job,kind)
      return
    }
    pending.current={}
    report('');wait(true)
    try{
      await job()
      if(!pending.current.superseded){
        show(null)
        if(kind==='thread')closeDrawer()
      }
    }catch(e){report(e instanceof Error?e.message:'操作未完成，请刷新重试。')}
    finally{
      const next=pending.current?.next
      pending.current=null
      if(next)next()
      else wait(false)
    }
  }
  function open(p:Project,t?:string|null){
    setExpanded(prev=>new Set(prev).add(key(p)))
    void run(()=>nav.open(p,t),'thread')
  }
  function newEdition(project:Project){
    if(!project.navigation){open(project);return}
    setExpanded(prev=>new Set(prev).add(key(project)))
    if(active===project&&!pending.current){ask({kind:'edition',project});return}
    void run(async()=>{
      await nav.open(project)
      if(current().active!==project.navigation?.project_id||!pending.current||pending.current.superseded)return
      pending.current.superseded=true
      ask({kind:'edition',project})
    },'folder')
  }
  function start(){
    // A late response from an earlier navigation must not dismiss the new picker.
    if(pending.current){
      pending.current.next=undefined
      pending.current.superseded=true
    }
    nav.clearSelection()
    ask({kind:'pick'})
  }
  function finishPicker(event:Event){
    if(!createAfterPick.current)return
    createAfterPick.current=false
    event.preventDefault()
    // Release the picker focus trap before opening the desktop form.
    id('new-project-dialog').addEventListener('close',()=>{
      if(!current().active&&!id('workspace').hidden)ask({kind:'pick'})
    },{once:true})
    create()
  }
  function toggle(target:Target){
    void run(()=>nav.edit(target.project,target.thread?.thread_id||null,'pin',!pinned(target)))
  }
  function menu(target:Target){
    return <Actions target={target} ask={ask} toggle={()=>toggle(target)} remove={()=>{
      if(target.thread)ask({...target,kind:'hide'})
      else {
        const button=buttons('#projects .project-row').find(b=>b.dataset.project===target.project.name)
        button?.parentElement?.querySelector<HTMLButtonElement>('.project-remove')?.click()
      }
    }}/>
  }
  function selected(p:Project,t:Thread){
    return active===p&&(nav.thread===undefined?p.navigation?.main_thread_id:nav.thread)===t.thread_id
  }
  function threadName(p:Project,t:Thread,inRecent=false){
    return <>{t.parent_thread_id?<GitFork aria-label="分支会话"/>:inRecent&&<MessageCircle/>}
      <span>V{t.sequence} · {title(p,t)}</span></>
  }
  const unread=useUnread(nav)
  function indicator(p:Project,t:Thread){
    if(selected(p,t)) return null
    const status=t.running?'running':unread.has(t)?'unread':null
    if(!status) return null
    const label=status==='running'?'正在运行':'有新消息'
    return <span className="ls-thread-status" data-status={status} role="img" aria-label={label} title={label}/>
  }
  const latest=recent(rows)
  const tree=<div className="ls-tree">
    <section aria-label="近期会话">
      <button className="ls-add-recent" aria-label="最近会话 · 新建版本" title="新建版本" onClick={start}><SquarePen/></button>
      <details open><summary className="ls-section">近期会话</summary>
      {!latest.length&&<small>暂无回复</small>}
      {latest.slice(0,limit).map(({project:p,thread:t})=>
        <div key={key(p)+t.thread_id} className="ls-item ls-recent" aria-current={selected(p,t)}>
          <button title={label(p)+' · '+title(p,t)} onClick={()=>open(p,t.thread_id)}>
            {threadName(p,t,true)}
          </button>
          {indicator(p,t)}
        </div>)}
      {latest.length>8&&<button className="ls-more" onClick={()=>more(limit>=latest.length?8:limit+12)}>
        {limit>=latest.length?'收起':'显示更多'}</button>}
      </details>
    </section>
    <section aria-label="项目列表">
      <details open><summary className="ls-section">项目列表</summary>
      {rows.map(p=>{
        const folder=expanded.has(key(p)),FolderIcon=folder?FolderOpen:Folder
        const items=children(p)
        return <div key={key(p)}>
          <div className="ls-item ls-folder" aria-current={active===p}>
            <button title={p.navigation?.title?label(p)+' · '+p.name:p.name} aria-expanded={folder} onClick={()=>{
              if(folder)setExpanded(prev=>{const next=new Set(prev);next.delete(key(p));return next})
              else {
                setExpanded(prev=>new Set(prev).add(key(p)))
                if(active!==p)void run(()=>nav.open(p),'folder')
              }
            }}>
              <FolderIcon/><span>{label(p)}</span>{p.navigation?.pinned&&<Pin className="ls-mark"/>}
            </button>
            {menu({project:p})}
            <button title="新建版本" aria-label={'新建版本 · '+label(p)} onClick={()=>newEdition(p)}><SquarePen/></button>
          </div>
          {folder&&<div className="ls-inside" role="group" aria-label={label(p)+' 的会话'}>
            {!items.length&&<small>{p.navigation_error?'暂时无法读取会话':p.status==='ready'?'暂无会话':'请先打开项目'}</small>}
            {items.map(t=>{
              const target={project:p,thread:t}
              return <div key={t.thread_id} data-thread-id={t.thread_id} className="ls-item" aria-current={selected(p,t)}>
                <button title={title(p,t)} onClick={()=>open(p,t.thread_id)}>
                  {threadName(p,t)}
                </button>
                {indicator(p,t)}
                <button title={'在项目内'+pinText(target)} aria-label={'项目内'+pinText(target)+' · '+name(target)}
                  aria-pressed={!!t.pinned} onClick={()=>toggle(target)}><Pin/></button>
                {menu(target)}
              </div>
            })}
          </div>}
        </div>
      })}
      </details>
    </section>
    {error&&!prompt&&<p role="alert">{error}</p>}
  </div>
  const dialog=prompt?.kind==='edition'?<NewEdition project={prompt.project}
    close={created=>{ask(null);if(created)closeDrawer()}}/>:prompt&&<Dialog.Root open onOpenChange={open=>{if(!open&&!busy)ask(null)}}><Dialog.Portal>
    <Dialog.Overlay className="ls-shade"/><Dialog.Content className="ls-prompt" aria-describedby={undefined} onCloseAutoFocus={finishPicker}>
      <div className="ls-row"><Dialog.Title>{prompt.kind==='pick'?'选择已有项目':
        (prompt.kind==='rename'?'重命名':'删除')+(prompt.thread?'会话':'项目')}</Dialog.Title>
        <Dialog.Close disabled={busy} aria-label="关闭"><X/></Dialog.Close></div>
      {prompt.kind==='pick'?<div className="ls-pick">
        {!rows.length&&<p>暂无项目，请先新建项目。</p>}
        <div className="ls-pick-list">{rows.map(p=>
          <button key={key(p)} title={label(p)} disabled={busy} onClick={()=>newEdition(p)}><Folder/><span>{label(p)}</span></button>)}
        </div>
        <div className="ls-pick-footer">
          <Dialog.Close disabled={busy} onClick={()=>{createAfterPick.current=true}}><FolderPlus/>新建项目</Dialog.Close>
        </div>
      </div>:
        <form onSubmit={event=>{
          event.preventDefault()
          const value=prompt.kind==='hide'?true:String(new FormData(event.currentTarget).get('label')).trim()
          if(!value){report('请输入名称。');return}
          void run(()=>nav.edit(prompt.project,prompt.thread?.thread_id||null,prompt.kind,value))
        }}>
          {prompt.kind==='rename'?<>
            <input aria-label="新名称" name="label" maxLength={100} required defaultValue={name(prompt)}
              onFocus={event=>event.currentTarget.select()}/>
            {!prompt.thread&&<p>只更改显示名称，保留原项目目录。</p>}</>:<p>从列表移除「{name(prompt)}」？对话记录和项目文件会保留。</p>}
          <div className="ls-row"><Dialog.Close type="button" disabled={busy}>取消</Dialog.Close>
            <button disabled={busy} type="submit" className={prompt.kind==='rename'?'primary':'danger'}>{prompt.kind==='rename'?'保存':'删除'}</button></div>
        </form>}
      {error&&<p role="alert">{error}</p>}
    </Dialog.Content>
  </Dialog.Portal></Dialog.Root>
  const owner=active?.navigation?.threads.find(t=>t.thread_id===nav.thread)
  const heading=active?label(active)+(owner?' · V'+owner.sequence+' · '+title(active,owner):''):id('active-title').textContent
  return {tree,dialog,start,heading}
}
