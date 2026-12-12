// ADR-0031. Re-parent the real controls, retaining their listeners, drafts and recovery state.
import { useEffect,useLayoutEffect,useRef,useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Group,Panel,Separator,usePanelRef } from 'react-resizable-panels'
import { Bot,ChevronRight,FolderPlus,Layers,NotebookText,PanelLeft,Search,SquarePen,X } from 'lucide-react'
import { id,chat,childTabs,ready,childrenOpen,messages,content,author,jump,keyboard,observe } from './native.ts'
import { Finder } from './Search.tsx'
import { excerpt } from '../playback.ts'
import { useNavigation } from './Navigation.tsx'
import './studio.css'

declare const projectChatDiagnostics: Record<string,string>
const workspace=id('workspace')
const canvas=document.querySelector<HTMLElement>('main.canvas')!
const bar=document.querySelector<HTMLElement>('.app-identity')!
const shell=document.createElement('div')
const toggle=document.createElement('button')
const root=createRoot(shell)
const modeKey='local01.studio.v1'
function Slot({node}:{node:HTMLElement}){
  const anchor=useRef<HTMLDivElement>(null)
  useLayoutEffect(()=>{
    const marker=document.createComment('studio')
    node.before(marker)
    anchor.current!.append(node)
    if(node===chat('-children')){
      const log=chat('-child-timeline')
      log.scrollTop=log.scrollHeight
    }
    return ()=>{marker.replaceWith(node)}
  },[node])
  return <div className="ls-slot" ref={anchor}/>
}
function Summary({close}:{close:()=>void}){
  const rows=messages().filter(r=>r.dataset.role!=='status'&&content(r))
  return <section className="ls-summary"><div className="ls-row"><NotebookText/>对话摘要
    <button aria-label="关闭摘要" onClick={close}><X/></button></div>
    <h2>{id('active-title').textContent}</h2>
    <small>当前对话 · 已加载消息摘录</small>
    {!rows.length&&<p>还没有消息。</p>}
    {rows.map((r,i)=><button key={i} onClick={()=>{if(innerWidth<850)close();jump(r)}}>
      <small>{author(r)}<ChevronRight/></small>{excerpt(content(r))}</button>)}
    {!!childTabs().length&&<><h3>子会话</h3>{childTabs().map((t,i)=>
      <button key={i} onClick={()=>{if(t.isConnected)t.click()}}><Bot/>{t.textContent}</button>)}</>}
  </section>
}
function Studio(){
  const [summary,setSummary]=useState(false),[search,find]=useState(false)
  const [mini,collapse]=useState(false),[narrow,mobile]=useState(innerWidth<850),[drawer,slide]=useState(false)
  const [,redraw]=useState(0),left=usePanelRef()
  const child=childrenOpen(),right=child||summary&&ready(),small=mini&&!narrow
  function createProject(){
    if(small){left.current?.expand();requestAnimationFrame(()=>id('new-project').click())}
    else id('new-project').click()
  }
  const navigation=useNavigation(()=>slide(false),createProject)
  function hideRight(){
    setSummary(false)
    if(childrenOpen())chat('-children-close').click()
  }
  useLayoutEffect(()=>observe(()=>redraw(old=>old+1)),[])
  useEffect(()=>{if(child||!ready())setSummary(false)},[child,ready()])
  useEffect(()=>{
    function resize(){mobile(innerWidth<850);slide(false)}
    function key(e:KeyboardEvent){
      if(e.defaultPrevented||document.querySelector('dialog[open],.ls-pop,.ls-prompt')||search)return
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();find(true);return}
      if(e.key==='Escape'&&chat('-mode-options').hidden){
        if(drawer)slide(false)
        else if(right)hideRight()
      }
      keyboard(e)
    }
    window.addEventListener('keydown',key)
    window.addEventListener('resize',resize)
    return ()=>{window.removeEventListener('keydown',key);window.removeEventListener('resize',resize)}
  })
  useEffect(()=>{
    if(!narrow||!drawer)return
    const closeOnCreate=new MutationObserver(()=>{
      if(!id('new-project-dialog').hasAttribute('open'))slide(false)
    })
    closeOnCreate.observe(id('new-project-dialog'),{attributes:true,attributeFilter:['open']})
    return ()=>closeOnCreate.disconnect()
  },[drawer,narrow])
  function switchNav(){
    if(narrow)slide(!drawer)
    else if(small)left.current?.expand()
    else left.current?.collapse()
  }
  const nav=<div className={'ls-nav'+(small?' thin':'')} onClick={e=>{
    if((e.target as Element).closest('.project-row'))slide(false)
  }}>
    <div className="ls-row">{!small&&<><Layers/><b>Local 01</b></>}
      <button aria-label={small?'展开侧栏':'收起侧栏'} title="切换侧栏" onClick={switchNav}><PanelLeft/></button></div>
    <button onClick={navigation.start} title="新聊天" aria-label="新聊天"><SquarePen/>{!small&&'新聊天'}</button>
    <button title="搜索 (Ctrl+K)" aria-label="搜索工作区" onClick={()=>{slide(false);find(true)}}><Search/>{!small&&<>搜索<kbd>Ctrl K</kbd></>}</button>
    <button title="新建项目" aria-label="新建项目" onClick={createProject}>
      <FolderPlus/>{!small&&'新建项目'}</button>
    <div className="ls-navbody">
      {navigation.tree}
      <Slot node={id('sidebar')}/>
    </div>
  </div>
  const detail=child?<Slot node={chat('-children')}/>:<Summary close={hideRight}/>
  return <>
    <Group orientation="horizontal" className="ls-frame">
      {!narrow&&<Panel id="nav" panelRef={left} collapsible defaultSize={260} collapsedSize={54} minSize={190}
        maxSize={320} groupResizeBehavior="preserve-pixel-size" onResize={s=>collapse(s.inPixels<125)}>{nav}</Panel>}
      {!narrow&&<Separator className="ls-split" aria-label="调整侧栏宽度"/>}
      <Panel id="body" minSize={narrow?0:610}><Group orientation="horizontal">
        <Panel minSize={narrow?0:306} id="main">
          <div className="ls-main" inert={drawer||narrow&&right}>
            <div className="ls-top ls-row">
              {narrow&&<button aria-label="展开侧栏" onClick={switchNav}><PanelLeft/></button>}
              <strong>{navigation.heading}</strong>
              {ready()&&<>
                <button aria-label="对话摘要" title="对话摘要" aria-pressed={summary} onClick={()=>{
                  if(child)hideRight()
                  setSummary(!summary)
                }}><NotebookText/><span>摘要</span></button>
                {!!childTabs().length&&<button aria-label="子智能体" title="子智能体" aria-pressed={child}
                  onClick={()=>{setSummary(false);chat('-children-toggle').click()}}><Bot/><span>子智能体</span></button>}
              </>}
            </div>
            <Slot node={canvas}/>
          </div>
        </Panel>
        {right&&!narrow&&<Separator className="ls-split" aria-label="调整详情宽度"/>}
        {right&&!narrow&&<Panel id="details" minSize={300} defaultSize="42%">{detail}</Panel>}
      </Group></Panel>
    </Group>
    {narrow&&<><div className="ls-drawer" hidden={!drawer}>{nav}</div>
      {drawer&&<button className="ls-dim" aria-label="收起导航" onClick={()=>slide(false)}/>}
      {right&&<div className="ls-drawer ls-full">{detail}</div>}</>}
    {navigation.dialog}
    {search&&<Finder close={()=>find(false)}/>}
  </>
}
function activate(on:boolean){
  document.body.classList.toggle('ls',on)
  toggle.textContent=on?'切回原版':'打开 Studio'
  toggle.setAttribute('aria-pressed',String(on))
  root.render(on?<Studio/>:null)
  sessionStorage.setItem(modeKey,on?'on':'off')
}
function start(){
  if(workspace.hidden)return
  connected.disconnect()
  projectChatDiagnostics.model_call_failed ??= '模型服务未能完成这条消息。记录已保留，可稍后在原对话继续。'
  shell.id='live-studio'
  workspace.append(shell)
  toggle.type='button'
  toggle.className='quiet'
  bar.append(toggle)
  toggle.onclick=()=>activate(!document.body.classList.contains('ls'))
  activate(sessionStorage.getItem(modeKey)!=='off')
}
const connected=new MutationObserver(start)
connected.observe(workspace,{attributes:true,attributeFilter:['hidden']})
start()
