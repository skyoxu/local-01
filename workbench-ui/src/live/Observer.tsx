// ADR-0035. This view only keeps navigation in React state. No editor or storage bindings.
import {useEffect,useState} from 'react'
import {Folder, MessagesSquare, RefreshCw} from 'lucide-react'
import {children,label,projects,title,type Project} from './navigation.ts'
import {ObserverDelivery} from './ObserverDelivery.tsx'
import type {DeliveryView} from './Delivery.tsx'
import './observer.css'

declare const api:{<T>(route:string,body?:object):Promise<T>;pairedWorkspace:string}
type Listing={root_id:string;projects:Project[]}
type Selection={project:Project;root:string;thread?:string}
type Message={sequence:number;text:string;reply?:string;attachment?:{filename:string;byte_count:number}}
type Child={activity?:{workflow_id:string;status:string;question?:string;replies:string[]};discussion?:Message[]}
type Turn=Message&Child&{kind:string}
type History={turns:Turn[];before:number|null;thread_id?:string}
type Progress={tasks:(Child&{role:string;status:string;updated_utc:string;base_revision:number})[]}
type Artifact={version_id:string;filename:string;markdown?:string}
type Summary={project:{revision:number;choices:Record<string,{choice:string}>}}
const status:Record<string,string>={queued:'等待中',starting:'准备中',session_ready:'已就绪',running:'生成中',
  completed:'已完成',paused:'已暂停',stopping:'停止中',awaiting_answer:'等待答复',retryable:'可重试',
  invalid_result:'结果待核对',unavailable:'暂不可用',missing_session:'会话失效'}
const roles:Record<string,string>={project_chat:'主对话',design:'设计',design_flow:'设计流程'}
const reason='观察期间可以签认 H1 和导出，编辑与预审由主操作人完成。'
const message=(err:unknown)=>err instanceof Error?err.message:'无法读取已发布的内容。'

function Sent({row}:{row:Message}){
  return <>{row.text&&<p>{row.text}</p>}{row.attachment&&
    <p>TXT · <bdi>{row.attachment.filename}</bdi> · {row.attachment.byte_count} 字节</p>}</>
}
function Pair({row}:{row:Message}){
  return <article><small>已发送</small><Sent row={row}/>{row.reply&&<><small>答复</small><p>{row.reply}</p></>}</article>
}
function ReadProject({selection}:{selection:Selection}){
  const {project,thread,root}=selection
  const scope={name:project.name,project_id:project.navigation!.project_id}
  const [data,set]=useState<{summary:Summary;history:History;progress:Progress;artifacts:Artifact[];delivery?:DeliveryView}>()
  const [error,fail]=useState(''),[child,select]=useState<number|Child>(),[version,preview]=useState('')
  const [original,show]=useState<Artifact>(),[page,change]=useState<number>()
  useEffect(()=>{
    let current=true
    async function read(){
      try {
        const [summary,history,progress,catalog,delivery]=await Promise.all([
          api<Summary>('/api/projects/open',{...scope,root_id:root}),
          api<History>('/api/projects/chat/history',{...scope,thread_id:thread,before:page}),
          api<Progress>('/api/projects/execution/events',scope),
          api<{artifacts:Artifact[]}>('/api/projects/artifacts/list',scope),
          api<DeliveryView>('/api/projects/delivery/tree',{...scope,thread_id:thread??project.navigation?.main_thread_id??null}).then(row=>
            row.project_id===scope.project_id&&row.workspace_id===api.pairedWorkspace&&row.owner?row:undefined
          ).catch(()=>undefined)
        ])
        if(current)set({summary,history,progress,delivery,artifacts:catalog.artifacts})
      } catch(err){if(current)fail(message(err))}
    }
    void read()
    return ()=>{current=false}
  },[page])
  useEffect(()=>{
    if(!version)return
    let current=true
    api<{artifact:Artifact}>('/api/projects/artifacts/read',{...scope,version_id:version})
      .then(({artifact})=>{if(current&&artifact.version_id===version)show(artifact)})
      .catch(err=>{if(current)fail(message(err))})
    return ()=>{current=false}
  },[version])
  if(error)return <p role="alert">{error}</p>
  if(!data)return <p role="status">正在读取…</p>
  const {summary,history,progress,artifacts}=data
  const linked=history.turns.find(turn=>turn.sequence===child)
  const active=typeof child==='object'?child:linked
  return <>
    <main aria-label="已发送的对话">
      <h2>{label(project)} · 主会话</h2>
      {history.before&&<button onClick={()=>{select(undefined);change(history.before!)}}>更早的消息</button>}
      {page&&<button onClick={()=>{select(undefined);change(undefined)}}>最近的消息</button>}
      {!history.turns.length&&<p>暂无已发送的消息。</p>}
      {history.turns.map(row=><div key={row.sequence}>
        <Pair row={row}/>
        {(row.kind==='design'||row.kind==='research')&&<button aria-pressed={child===row.sequence}
          onClick={()=>select(previous=>previous===row.sequence?undefined:row.sequence)}><MessagesSquare/>{child===row.sequence?"关闭":"查看"}子会话 · {row.kind==='research'?'研究':'设计'}</button>}
      </div>)}
      <footer><small>{reason}</small><div className="ls-row">
        {['上传','发送','停止','重试'].map(name=><button key={name} title={reason} disabled>{name}</button>)}
      </div></footer>
    </main>
    <aside aria-label="项目进度和成果">
      {active?<><button onClick={()=>select(undefined)}>返回项目摘要</button><h2>子会话</h2>
        {linked&&<Sent row={linked}/>}
        {active.activity&&<>
          <small>{active.activity.workflow_id} · {status[active.activity.status]||active.activity.status}</small>
          {active.activity.replies.map((reply,n)=><p key={n}>{reply}</p>)}
          {active.activity.question&&<p>{active.activity.question}</p>}
        </>}
        {active.discussion?.map(row=><Pair key={row.sequence} row={row}/>)}
        <button disabled title={reason}>发送到子会话</button>
      </>:<>
        <h2>项目摘要 · v{summary.project.revision}</h2>
        <h3>生成进度</h3>
        {!progress.tasks.length&&<p>暂无任务。</p>}
        {progress.tasks.map((task,i)=><div key={i}>
          <p>{roles[task.role]||task.role} · v{task.base_revision} · {status[task.status]||task.status}</p>
          {task.activity&&<button onClick={()=>select(task)}><MessagesSquare/>查看子会话 · {task.activity.workflow_id}</button>}
        </div>)}
        <h3>项目成果</h3>
        {!artifacts.length&&<p>暂无已公布的成果。</p>}
        {artifacts.map(item=><button key={item.version_id} aria-pressed={item.version_id===version}
          onClick={()=>preview(previous=>previous===item.version_id?'':item.version_id)}>{item.filename} · {item.version_id.slice(0,8)}</button>)}
        {version&&original&&original.version_id===version&&<pre>{original.markdown}</pre>}
        <h3>交付</h3>
        <small>{reason}</small>
        {data.delivery?<ObserverDelivery thread={thread??project.navigation?.main_thread_id} name={project.name} initial={data.delivery}/>:<p>交付进度暂不可用。请刷新进度。</p>}
      </>}
    </aside>
  </>
}

export function Observer(){
  const [listing,set]=useState<Listing>(),[selection,open]=useState<Selection>()
  const [error,fail]=useState(''),[generation,refresh]=useState(0)
  useEffect(()=>{
    let current=true
    api<Listing>('/api/projects').then(rows=>{
      if(!current)return
      set(rows)
      open(old=>{
        const project=rows.projects.find(p=>p.navigation?.project_id===old?.project.navigation?.project_id)
        return old&&old.root===rows.root_id&&project?.navigation?{...old,project}:undefined
      })
    }).catch(err=>{if(current){fail(message(err));open(undefined);set(undefined)}})
    return ()=>{current=false}
  },[generation])
  return <div className="ls-observe">
    <nav aria-label="只读项目与会话">
      <div className="ls-row"><strong>项目与会话</strong>
        <button aria-label="刷新进度" data-hint="刷新进度" onClick={()=>{fail('');set(undefined);refresh(generation+1)}}><RefreshCw/></button>
      </div>
      {error&&<p role="alert">{error}</p>}
      {listing&&!listing.projects.length&&<p>暂无项目。</p>}
      {listing&&projects(listing.projects).map(project=><section key={project.name}>
        <button disabled={!project.navigation} title={project.navigation?label(project):'请等待主操作人初始化项目'}
          aria-current={selection?.project.name===project.name}
          onClick={()=>open({project,root:listing.root_id})}><Folder/>{label(project)}</button>
        {children(project).map(t=><button key={t.thread_id} className="ls-observe-thread"
          aria-current={selection?.project===project&&selection.thread===t.thread_id}
          onClick={()=>open({project,root:listing.root_id,thread:t.thread_id})}>{title(project,t)}</button>)}
      </section>)}
    </nav>
    {listing&&selection?<ReadProject key={JSON.stringify([selection.project.navigation!.project_id,selection.thread,generation])}
      selection={selection}/>:<main><h2>只读观察</h2><p>请选择项目或会话。{reason}</p></main>}
  </div>
}
