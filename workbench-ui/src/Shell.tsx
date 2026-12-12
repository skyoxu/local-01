import { useState,useEffect,type ReactNode } from 'react'
import { Group,Panel,Separator,usePanelRef } from 'react-resizable-panels'
import { Archive,ArchiveRestore,Bot,Check,ChevronDown,ChevronRight,Ellipsis,FileText,Folder,FolderPlus,
  Maximize2,Minimize2,PanelLeft,PenLine,Pin,PinOff,Plus,Search,SquarePen,X,Moon,Sun,Layers,NotebookText } from 'lucide-react'
import { Finder,Modal,NameForm,Menu,Icon } from './Parts.tsx'
import { AgentRows,Conversation,CopyButton,type View } from './Chat.tsx'
import { Playback,excerpt } from './playback.ts'
import { deliver,fork,show,thread,getRoom,type Product,type Exchange } from './model.ts'
import { type Chat,type Hit,type Space,guide,textGuide } from './examples.ts'

type Link={p:number;i:number;t:Chat}
type Dialog='search'|'project'|'archive'|Link
type Props={product:Product;exchange:Exchange}
function Section({name,extra,children}:{name:string;extra?:ReactNode;children:ReactNode}){
  const [open,set]=useState(true)
  return <section><div className="heading"><button aria-expanded={open} onClick={()=>set(!open)}>{name}<ChevronRight className={open?'rot':''}/></button>{extra}</div>
    {open&&children}</section>
}
function Document({view}:{view:View}){
  const t=view.chat
  const [edit,set]=useState(false)
  const content=t.note??textGuide
  return <div className="read"><div className="line"><FileText/>行程文档<span className="grow"/>
    <CopyButton text={content}/><button onClick={()=>set(!edit)}>{edit?<Check/>:<PenLine/>}{edit?'完成':'编辑'}</button></div>
    <h2>{guide}</h2>
    {edit?<textarea className="edit" aria-label="编辑文档" value={content} onChange={e=>{t.note=e.target.value;view.refresh()}}/>:
      content.split('\n\n').map((v,i)=><div className="para" key={i}><b>{v.split('\n')[0]}</b><p>{v.split('\n').slice(1).join('\n')}</p></div>)}
  </div>
}
function Summary({view,locate}:{view:View;locate:(at:number)=>void}){
  const messages=view.chat.main.messages
  return <div className="read"><h2>{view.chat.title}</h2>
    <h3>对话摘要</h3>
    {messages.length?messages.map((m,i)=>m.role!=='notice'&&<button className="extract" key={i} onClick={()=>locate(i)}>
      <small>{m.role==='user'?'你的问题':'回复要点'}<ChevronRight/></small>{excerpt(m.text)||m.file}</button>):<p>发送第一条消息后，在这里查看对话要点。</p>}
    {messages.some(m=>m.part==='guide')&&<><h3>相关文件</h3><button className="file" onClick={()=>view.panel('doc')}><FileText/>{guide}<ChevronRight/></button></>}
    {!!Object.keys(view.chat.children).length&&<><h3>子智能体</h3><AgentRows view={view}/></>}
  </div>
}
function Detail({view,page,full,toggle,close,locate}:{view:View;page:string;full:boolean;toggle:()=>void;close:()=>void;locate:(at:number)=>void}){
  const {product,chat}=view
  const docs=chat.main.messages.some(m=>m.part==='guide')
  const agents=product.skills.filter(s=>chat.children[s.id])
  const group=page==='agents'||agents.some(s=>s.id===page)
  return <div className="pane detail">
    <header><div className="tabs">
      <button aria-pressed={page==='summary'} onClick={()=>view.panel('summary')}>摘要</button>
      <button aria-pressed={group} onClick={()=>view.panel('agents')}>子智能体</button>
      {docs&&<button aria-pressed={page==='doc'} onClick={()=>view.panel('doc')}>文档</button>}
    </div><span className="grow"/>
      <button className="maximize" title={full?'还原':'放大'} aria-label={full?'还原':'放大'} onClick={toggle}>{full?<Minimize2/>:<Maximize2/>}</button>
      <button title="关闭面板" aria-label="关闭面板" onClick={close}><X/></button>
    </header>
    {page==='summary'?<Summary view={view} locate={locate}/>:page==='doc'?<Document view={view}/>:page==='agents'?
      <div className="read"><h2>子智能体</h2><AgentRows view={view}/>
        {product.skills.filter(s=>!chat.children[s.id]).map(s=><button className="file" key={s.id} onClick={()=>view.panel(s.id)}>
          <Icon id={s.id}/>打开{s.name}<Plus/></button>)}</div>:
      <><div className="tabs sub">{agents.map(s=><button key={s.id} aria-pressed={s.id===page} onClick={()=>view.panel(s.id)}>
        <Icon id={s.id}/>{s.name}</button>)}</div>
        <Conversation key={view.identity+page} view={{...view,agent:page}}/></>}
  </div>
}
export function Workbench({product,exchange}:Props){
  const [data]=useState<Space[]>(product.seed)
  const [,render]=useState(0),refresh=()=>render(v=>v+1)
  const [project,select]=useState(0), [dialog,modal]=useState<Dialog>()
  const [page,setPage]=useState(''),[full,max]=useState(false),[dark,theme]=useState(false)
  const [narrow,mobile]=useState(innerWidth<850),[drawer,slide]=useState(false)
  const [mini,shrink]=useState(false),left=usePanelRef()
  const [jump,target]=useState<View['jump']>()
  const [recent,order]=useState<Chat[]>([])
  const [opened,expand]=useState<string[]>([])
  const space=data[project],chat=space.threads[space.index]
  const links=data.flatMap((s,p)=>s.threads.map((t,i)=>({p,i,t})))
  const archived=links.filter(l=>l.t.archived)
  const active=links.find(l=>l.t===chat)!
  const close=()=>{target(undefined);setPage('');max(false);chat.open=false}
  function go(p:number,i:number){
    const next=data[p].threads[i];order(list=>[next,...list.filter(t=>t!==next)])
    close();select(p);data[p].index=i;modal(undefined);slide(false);target(undefined);refresh()
  }
  function fresh(p=project){
    const s=data[p],last=s.threads.findIndex(t=>!t.main.messages.length&&!t.main.draft&&!t.main.file&&!t.main.mode&&!t.archived&&!Object.keys(t.children).length)
    if(last<0)s.threads.push(thread('新聊天'))
    go(p,last<0?s.threads.length-1:last)
  }
  function panel(id:string,t=chat){
    if(product.skills.some(s=>s.id===id))show(t,id)
    setPage(id);slide(false);refresh()
  }
  function find(h:Hit){
    go(h.p,h.i)
    if(h.agent)panel(h.agent,data[h.p].threads[h.i])
    else if(h.kind==='文件'&&h.at==null)panel('doc')
    if(h.at!=null)target({at:h.at,key:h.agent})
  }
  useEffect(()=>{
    const onResize=()=>{mobile(innerWidth<850);slide(false)}
    const onKey=(e:KeyboardEvent)=>{
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){
        e.preventDefault();modal('search');return
      }
      if(e.defaultPrevented||dialog||document.querySelector('[role="menu"]'))return
      if(e.key==='Escape'){if(drawer)slide(false);else if(full)max(false);else if(page)close()}
      if(e.ctrlKey&&e.shiftKey&&e.key.toLowerCase()==='o'){e.preventDefault();fresh()}
    }
    addEventListener('resize',onResize);addEventListener('keydown',onKey)
    return ()=>{removeEventListener('resize',onResize);removeEventListener('keydown',onKey)}
  })
  const [play]=useState(()=>new Playback())
  useEffect(()=>{
    const timer=setInterval(()=>{if(play.tick())refresh()},105)
    return ()=>clearInterval(timer)
  },[play])
  const view:View={product,chat,panel,refresh,play,identity:project+'-'+space.index,jump,
    branch:at=>{if(fork(space,at)){space.threads[space.index].note=chat.note;space.threads[space.index].title='分支 · '+chat.title;go(project,space.index)}},
    send:key=>{
      const mode=chat.main.mode,first=!chat.main.messages.length
      const roomId=key??mode
      if(play.busy(chat.main)&&!key||play.busy(roomId?chat.children[roomId]:chat.main)){
        getRoom(chat,key).error='该会话正在回复，请先停止或等回复结束。'
        refresh();return
      }
      if(deliver(space,product,exchange,key)){
        play.start(getRoom(chat,roomId))
        if(!key&&first)chat.title=(chat.main.messages[0].text||'附件对话').slice(0,26)
        if(!key&&mode)panel(mode)
        target(undefined)
      }
      refresh()
    }}
  function options(l:Link):[ReactNode,string,()=>void][]{
    const {t,p}=l
    return [[<PenLine/>,'重命名',()=>modal(l)],[t.pin?<PinOff/>:<Pin/>,t.pin?'取消置顶':'置顶',()=>{t.pin=!t.pin;refresh()}],
      [t.archived?<ArchiveRestore/>:<Archive/>,t.archived?'取消归档':'归档',()=>{
        t.archived=!t.archived;if(t===chat&&t.archived)fresh(p);refresh()
      }]]
  }
  function item(l:Link){
    const {p,i,t}=l
    return <div key={p+'-'+i} className={'listitem '+(t===chat?'selected':'')}>
      <button title={t.title} onClick={()=>go(p,i)}><span>{t.title}</span></button>
      <Menu label={t.title+'更多操作'} trigger={<Ellipsis/>} items={options(l)}/>
    </div>
  }
  const compact=mini&&!narrow
  const nav=<aside className={compact?'mini':''}>
    <div className="brand">{!compact&&<><Layers/>{product.title}</>}
      <button aria-label={compact?'展开侧栏':'收起侧栏'} title={compact?'展开侧栏':'收起侧栏'}
        onClick={()=>narrow?slide(false):compact?left.current?.expand():left.current?.collapse()}><PanelLeft/></button></div>
    <button title="新聊天" aria-label="新聊天" onClick={()=>fresh()}><SquarePen/>{!compact&&'新聊天'}</button>
    <button aria-label="全局搜索" title="全局搜索 (Ctrl+K)" onClick={()=>modal('search')}><Search/>{!compact&&<>搜索<kbd>Ctrl K</kbd></>}</button>
    <button title="新建项目" aria-label="新建项目" onClick={()=>modal('project')}><FolderPlus/>{!compact&&'新建项目'}</button>
    <div className="navscroll">{!compact&&<>
      <Section name="项目">{data.map((s,p)=>s.id!=='home'&&<div key={s.id}>
        <div className="folder"><button aria-expanded={opened.includes(s.id)} onClick={()=>expand(opened.includes(s.id)?opened.filter(k=>k!==s.id):[...opened,s.id])}>
          <Folder/><span>{s.name}</span><ChevronRight className={opened.includes(s.id)?'rot':''}/></button>
          <button title={'在'+s.name+'中新建聊天'} aria-label={'在'+s.name+'中新建聊天'} onClick={()=>fresh(p)}><Plus/></button></div>
        {opened.includes(s.id)&&<div className="nested">{links.filter(l=>l.p===p&&!l.t.archived).map(item)}</div>}
      </div>)}</Section>
      {links.some(l=>l.t.pin&&!l.t.archived)&&<Section name="置顶">{links.filter(l=>l.t.pin&&!l.t.archived).map(item)}</Section>}
      <Section name="最近聊天">{links.filter(l=>!l.t.pin&&!l.t.archived).sort((a,b)=>(recent.indexOf(a.t)<0?Infinity:recent.indexOf(a.t))-(recent.indexOf(b.t)<0?Infinity:recent.indexOf(b.t))).map(item)}</Section>
    </>}</div>
    <Menu label="工作区选项" up trigger={<><span className="avatar">S</span>{!compact&&<>本地工作区<Ellipsis/></>}</>}
      items={[[dark?<Sun/>:<Moon/>,dark?'浅色外观':'深色外观',()=>theme(!dark)],[<Archive/>,'已归档的聊天',()=>modal('archive')]]}/>
  </aside>
  useEffect(()=>{document.documentElement.dataset.theme=dark?'dark':'light'},[dark])
  const detail=<Detail view={view} page={page} full={full} close={close} toggle={()=>max(!full)}
    locate={at=>{max(false);if(narrow)close();target({at})}}/>
  return <><Group orientation="horizontal" className="work" resizeTargetMinimumSize={{fine:8,coarse:18}}>
    {!narrow&&<Panel id="left" panelRef={left} collapsible collapsedSize={54} defaultSize={238} minSize={185} maxSize={325}
      groupResizeBehavior="preserve-pixel-size" onResize={s=>shrink(s.inPixels<125)}>{nav}</Panel>}
    {!narrow&&<Separator className="split" aria-label="调整侧栏宽度"/>}
    <Panel id="content" minSize={narrow?0:600}><Group orientation="horizontal">
    <Panel id="center" minSize={narrow?0:295}>
      <main className="pane" inert={drawer||!!(page&&(narrow||full))}>
        <header>{narrow&&<button aria-label="展开侧栏" onClick={()=>slide(true)}><PanelLeft/></button>}
          <Menu label="当前聊天选项" trigger={<><span>{space.id!=='home'&&<small className="trail">{space.name}　/　</small>}{chat.title}</span><ChevronDown/></>} items={options(active)}/>
          <span className="grow"/>
          <button aria-label="对话摘要" title="对话摘要" aria-pressed={page==='summary'} onClick={()=>page==='summary'?close():panel('summary')}><NotebookText/><span>摘要</span></button>
          <button aria-label="子智能体" title="子智能体" aria-pressed={!!page&&!['doc','summary'].includes(page)}
            onClick={()=>page==='agents'?close():panel('agents')}><Bot/><span>子智能体</span></button>
        </header>
        <Conversation key={view.identity} view={view}/>
      </main>
    </Panel>
    {!!page&&!narrow&&!full&&<Separator className="split" aria-label="调整详情宽度"/>}
    {!!page&&!narrow&&!full&&<Panel id="right" minSize={300} defaultSize="42%">{detail}</Panel>}
    </Group></Panel>
  </Group>
  {page&&(narrow||full)&&<div className="fullscreen">{detail}</div>}
  {drawer&&<Modal title="导航" kind="drawer" close={()=>slide(false)}>{nav}</Modal>}
  {dialog==='search'?<Finder data={data} product={product} go={find} close={()=>modal(undefined)}/>:
    dialog==='archive'?<Modal title="已归档的聊天" close={()=>modal(undefined)}>{archived.length?archived.map(item):'暂无归档聊天'}</Modal>:
    dialog&&<Modal title={dialog==='project'?'新建项目':'重命名聊天'} close={()=>modal(undefined)}>
      <NameForm initial={dialog==='project'?'':dialog.t.title} save={name=>{
        if(dialog==='project'){data.push(product.create(name,''));go(data.length-1,0);expand([...opened,data.at(-1)!.id])}
        else {dialog.t.title=name;modal(undefined)}
      }}/>
    </Modal>}</>
}
