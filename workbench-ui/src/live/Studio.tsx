// ADR-0031. Re-parent the real controls, retaining their listeners, drafts and recovery state.
import {MechanicsConfirmation} from './ConfirmRefresh.tsx'
import { EvidenceRefresh,useEvidenceRefresh } from './EvidenceRefresh.tsx'
import { SummaryTips,useSummaryTips } from './SummaryTips.tsx'
import { useContext,useEffect,useLayoutEffect,useRef,useState } from 'react'
import { createRoot } from 'react-dom/client'
import { createPortal } from 'react-dom'
import { Group,Panel,Separator,usePanelRef,type LayoutChangedMeta } from 'react-resizable-panels'
import { Bot,ChevronDown,ClipboardCheck,PackageOpen,Signature,FolderPlus,Layers,NotebookText,PanelLeft,Search,SquarePen,X } from 'lucide-react'
import { id,chat,childTabs,ready,childrenOpen,keyboard,observe } from './native.ts'
import { PillarShortcut,PrototypeQuestions,ScopedEvidence,useEvidence,VersionInspection } from './Evidence.tsx'
import { Observer } from './Observer.tsx'
import { Finder } from './Search.tsx'
import {OwnerDialog} from './OwnerDialog.tsx'
import { Delivery,useDelivery } from './Delivery.tsx'
import {EditionSummary} from './WorkingVersions.tsx'
import { ArtifactCatalog } from './ArtifactCatalog.tsx'
import { guardArtifactCommands } from './artifacts.ts'
import { current } from './navigation.ts'
import { useActivity } from './ActivityPanel.tsx'
import { useNavigation } from './Navigation.tsx'
import './studio.css'
import {WorkspaceHints} from './WorkspaceHints.tsx'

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
    // Reparenting a restored pane can reset scrollTop after navigation has already rendered.
    if(node===chat('-children')||node===canvas){
      const log=chat(node===canvas?'-timeline':'-child-timeline')
      log.scrollTop=log.scrollHeight
    }
    return ()=>{marker.replaceWith(node)}
  },[node])
  return <div className="ls-slot" ref={anchor}/>
}
// ADR-0031/35. Only the three inert summary shortcuts may explain a missing prerequisite.
// The review, signature and export controls keep their own authorization checks.
const actionIcons=new Map([['review',ClipboardCheck],['sign',Signature],['export',PackageOpen]])
function SummaryIcons(){
  const [actions,setActions]=useState<HTMLButtonElement[]>([])
  useLayoutEffect(()=>{
    const flow=id('flow-summary')
    const sync=()=>{
      const rows=Array.from(flow.querySelectorAll<HTMLButtonElement>('button[data-action]'))
      for(const row of rows)if(row.disabled&&actionIcons.has(row.dataset.action!)){
        row.dataset.reason=row.title
        row.disabled=false
      }
      setActions(rows)
    }
    const observer=new MutationObserver(sync)
    observer.observe(flow,{childList:true})
    sync()
    return ()=>{
      observer.disconnect()
      for(const row of flow.querySelectorAll<HTMLButtonElement>('button[data-reason]')){
        row.disabled=true
        delete row.dataset.reason
      }
    }
  },[])
  return actions.map(button=>{
    const key=button.dataset.action!
    const Icon=actionIcons.get(key)
    return Icon?createPortal(<Icon aria-hidden="true"/>,button,key):null
  })
}
function ChildSessions(){
  const tabs=childTabs(),more=chat('-more-children')
  return <details className="ls-child-sessions" open>
    <summary><Bot aria-hidden="true"/>子会话<ChevronDown aria-hidden="true"/></summary>
    <div className="ls-child-list" onScroll={event=>{
      const list=event.currentTarget
      if(!more.hidden && list.scrollTop+list.clientHeight>=list.scrollHeight-24)more.click()
    }}>
      {!tabs.length&&<small>暂无子会话</small>}
      {tabs.map((tab,index)=><button key={index} type="button" data-hint={tab.title||tab.textContent}
        onClick={()=>{if(tab.isConnected)tab.click()}}>{tab.textContent}</button>)}
      {!more.hidden&&<button type="button" onClick={()=>more.click()}>更多子会话</button>}
    </div>
  </details>
}
function Summary({close,view,delivery,activity}:{activity:ReturnType<typeof useActivity>;close:()=>void;delivery:ReturnType<typeof useDelivery>;view:ReturnType<typeof useEvidence>["view"]}){
  const nav=current()
  const signal=useContext(SummaryTips)
  return <section className="ls-summary" onClickCapture={event=>{
    const button=(event.target as Element).closest<HTMLButtonElement>('button.delivery-action')
    if(!button)return
    const reason=button.dataset.reason
    if(!reason){ signal('action');return }
    event.preventDefault()
    event.stopPropagation()
    signal('action',reason)
  }}>
    <div className="ls-row"><NotebookText/>对话摘要
    <button aria-label="关闭摘要" onClick={close}><X/></button></div>
    <h2>{id('active-title').textContent}</h2>
    {nav.active&&nav.thread&&<EditionSummary key={JSON.stringify([nav.workspace,nav.active,nav.generation,nav.thread])}
      thread={nav.thread}/>}
    <PrototypeQuestions tree={delivery.view} view={view}/>
    {nav.active&&<PillarShortcut tree={delivery.view} view={view}/>}
    <Slot node={id("flow-summary")}/>
    <SummaryIcons/>
    {nav.active&&<ChildSessions key={nav.active+":"+nav.thread}/>}
    {nav.active&&<>
      <Delivery controller={delivery} evidence={view} key={JSON.stringify([nav.active,nav.generation,nav.thread])}/>
      <ScopedEvidence tree={delivery.view} view={view}><Slot node={id("rule-checks")}/></ScopedEvidence>
      <div>
        <ArtifactCatalog key={JSON.stringify([nav.active,nav.generation,nav.thread])} thread={nav.thread} prepared={()=>{if(innerWidth<850)close()}}/>
      </div>
    </>}
    {activity.panel}
  </section>
}
// ADR-0031. Persist only deliberate desktop resizes, never collapse or viewport constraints.
function usePanelWidth(name:'nav'|'details',mounted:boolean,min:number,max=Number.MAX_SAFE_INTEGER){
  const ref=usePanelRef()
  const key='local01.studio.width.v1.'+name
  const valid=(value:number)=>Number.isSafeInteger(value)&&value>=min&&value<=max
  const [width,setWidth]=useState(()=>{
    try{
      const saved=Number(localStorage.getItem(key))
      if(valid(saved))return saved
    }catch{ /* Browser storage is optional. */ }
    return 300
  })
  // A remounted nested group can reuse its last percentage at a different viewport width.
  useLayoutEffect(()=>{
    if(!mounted)return
    let frame=0
    function restore(){
      cancelAnimationFrame(frame)
      frame=requestAnimationFrame(()=>{
        const panel=ref.current
        if(panel&&!panel.isCollapsed()&&Math.abs(panel.getSize().inPixels-width)>0.5)panel.resize(width)
      })
    }
    restore()
    window.addEventListener('resize',restore)
    return ()=>{cancelAnimationFrame(frame);window.removeEventListener('resize',restore)}
  },[mounted,ref,width])
  function save(_:unknown,{isUserInteraction}:LayoutChangedMeta){
    const panel=ref.current
    if(!isUserInteraction||!panel||panel.isCollapsed())return
    const pixels=Math.round(panel.getSize().inPixels)
    if(!valid(pixels))return
    setWidth(pixels)
    try{localStorage.setItem(key,String(pixels))}catch{ /* Keep the width for this page. */ }
  }
  return {ref,width,save,min,max}
}
function Studio(){
  const summary=ready()&&chat('').dataset.right==='summary'
  const [search,find]=useState(false)
  const [mini,collapse]=useState(false),[narrow,mobile]=useState(innerWidth<850),[drawer,slide]=useState(false)
  const [,redraw]=useState(0)
  const child=childrenOpen(),right=child||summary&&ready(),small=mini&&!narrow
  const menu=usePanelWidth('nav',!narrow,190,320),details=usePanelWidth('details',right&&!narrow,300)
  const left=menu.ref
  function createProject(){
    if(small){left.current?.expand();requestAnimationFrame(()=>id('new-project').click())}
    else id('new-project').click()
  }
  const activity=useActivity(summary)
  const delivery=useDelivery(summary&&!child)
  const tips=useSummaryTips(current().active+':'+current().generation,delivery.preflightProgress)
  const evidence=useEvidence(delivery.view)
  const refreshing=useEvidenceRefresh(evidence.view,tips.signal)
  const navigation=useNavigation(()=>slide(false),createProject)
  function hideRight(){
    current().setRight(false)
    id('studio-summary-toggle')?.focus({preventScroll:true})
  }
  useLayoutEffect(()=>observe(()=>redraw(old=>old+1)),[])
  useEffect(()=>{
    let delayed:MutationObserver|undefined
    function resize(){
      // Changing the summary host unmounts its open review and loses selection.
      if(document.querySelector('dialog.ls-review-dialog[open]'))return
      if(narrow!==(innerWidth<850)&&document.querySelector('.ls-edition-editor,.ls-artifact-edit')){
        // Preserve the summary component and its unsaved editor until close.
        delayed??=new MutationObserver(resize)
        delayed.observe(document.body,{childList:true,subtree:true})
        return
      }
      delayed?.disconnect()
      mobile(innerWidth<850);slide(false)
    }
    function afterReview(e:Event){
      if(e.target instanceof HTMLDialogElement&&e.target.classList.contains('ls-review-dialog')&&narrow!==(innerWidth<850))resize()
    }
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
    document.addEventListener('close',afterReview,true)
    if(narrow!==(innerWidth<850))resize()
    return ()=>{
      delayed?.disconnect()
      document.removeEventListener('close',afterReview,true)
      window.removeEventListener('keydown',key);window.removeEventListener('resize',resize)
    }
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
    <button onClick={navigation.start} title="新建版本" aria-label="新建版本"><SquarePen/>{!small&&'新建版本'}</button>
    <button title="搜索 (Ctrl+K)" aria-label="搜索工作区" onClick={()=>{slide(false);find(true)}}><Search/>{!small&&<>搜索<kbd>Ctrl K</kbd></>}</button>
    <button title="新建项目" aria-label="新建项目" onClick={createProject}>
      <FolderPlus/>{!small&&'新建项目'}</button>
    <div className="ls-navbody">
      {navigation.tree}
      <Slot node={id('sidebar')}/>
    </div>
  </div>
  const detail=child?<Slot node={chat('-children')}/>:<Summary activity={activity} close={hideRight} view={evidence.view} delivery={delivery}/>
  return <SummaryTips.Provider value={tips.signal}><EvidenceRefresh.Provider value={refreshing}>
    {tips.layer}
    <OwnerDialog key={JSON.stringify([current().active,current().generation,current().thread])} controller={delivery}/>
    <MechanicsConfirmation/>
    <Group orientation="horizontal" className="ls-frame" onLayoutChanged={menu.save}>
      {!narrow&&<Panel id="nav" panelRef={left} collapsible defaultSize={menu.width} collapsedSize={54} minSize={menu.min}
        maxSize={menu.max} groupResizeBehavior="preserve-pixel-size" onResize={s=>collapse(s.inPixels<125)}>{nav}</Panel>}
      {!narrow&&<Separator className="ls-split" aria-label="调整侧栏宽度"/>}
      <Panel id="body" minSize={narrow?0:610}><Group orientation="horizontal" onLayoutChanged={details.save}>
        <Panel minSize={narrow?0:306} id="main">
          <div className="ls-main" inert={drawer||narrow&&right}>
            <div className="ls-top ls-row">
              {narrow&&<button aria-label="展开侧栏" onClick={switchNav}><PanelLeft/></button>}
              <strong>{navigation.heading}</strong>
              {ready()&&<>
                {evidence.notice&&evidence.notice===evidence.view?.save_evidence?.version_id&&
                  <button className="ls-evidence-note" data-result={evidence.notice} onClick={evidence.reveal}>
                    {delivery.view?.root_id&&delivery.view.root_id!==evidence.notice?'其他稿有新核验 · 返回项目目录查看':'查看新核验'}</button>}
                {activity.notice}
                <button id="studio-summary-toggle" aria-label="对话摘要" title="对话摘要" aria-pressed={summary} onClick={()=>{
                  current().setRight(!summary)
                }}><NotebookText/><span>摘要</span></button>
                {childTabs().some(tab=>!tab.hidden)&&<button id="studio-children-toggle" aria-label="子智能体" title="子智能体" aria-pressed={child}
                  onClick={()=>chat('-children-toggle').click()}><Bot/><span>子智能体</span></button>}
              </>}
            </div>
            <Slot node={canvas}/>
          </div>
        </Panel>
        {right&&!narrow&&<Separator className="ls-split" aria-label="调整详情宽度"/>}
        {right&&!narrow&&<Panel id="details" panelRef={details.ref} minSize={details.min}
          defaultSize={details.width} groupResizeBehavior="preserve-pixel-size">{detail}</Panel>}
      </Group></Panel>
    </Group>
    {narrow&&<><div className="ls-drawer" hidden={!drawer}>{nav}</div>
      {drawer&&<button className="ls-dim" aria-label="收起导航" onClick={()=>slide(false)}/>}
      {right&&<div className="ls-drawer ls-full">{detail}</div>}</>}
    <VersionInspection key={JSON.stringify([current().active,current().generation,current().thread])} view={evidence.view} delivery={delivery}/>
    {navigation.dialog}
    {search&&<Finder close={()=>find(false)}/>}
  </EvidenceRefresh.Provider></SummaryTips.Provider>
}
function activate(on:boolean){
  document.body.classList.toggle('ls',on)
  toggle.textContent=on?'切回原版':'打开 Studio'
  toggle.setAttribute('aria-pressed',String(on))
  root.render(on?<><Studio/><WorkspaceHints/></>:null)
  sessionStorage.setItem(modeKey,on?'on':'off')
}
function start(){
  if(workspace.hidden)return
  connected.disconnect()
  // A retired page must also dismiss portalled dialogs and keyboard actions.
  const retired=new MutationObserver(()=>{
    if(!workspace.hidden)return
    retired.disconnect()
    toggle.remove()
    root.unmount()
  })
  retired.observe(workspace,{attributes:true,attributeFilter:['hidden']})
  if(workspace.dataset.operation==='observer'){
    document.body.classList.toggle('ls',true)
    shell.id='live-studio'
    workspace.replaceChildren(shell)
    root.render(<><Observer/><WorkspaceHints/></>)
    return
  }
  // Both modes share these same native forms for the lifetime of the page.
  guardArtifactCommands()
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
