import {useLayoutEffect,useRef,useState} from 'react'
import {InterviewChoices,validAnswer,type Interview} from './Preflight.tsx'
import {current} from './navigation.ts'

// ADR-0031/35/46. Only explicit entry/next commands can dispatch. Reloads only read the saved window.
export type Focus={result_id:string;group:string;fact:string;kind:string}
type Props={focus:Focus&{version_id:string;sha256:string;line:number};locked:boolean
  opened:()=>void;close:()=>void;preview:(token:string)=>void}
const pending=(s:Interview)=>s.asked?.find(q=>q.status==='awaiting_answer')
const running=(s:Interview)=>['queued','starting','session_ready','running','stopping'].includes(s.in_flight?.status||'')

export function MechanicInterview({focus,locked,opened,close,preview}:Props){
  const [session,set]=useState<Interview>()
  const [error,fail]=useState('')
  const [text,write]=useState('')
  const [busy,wait]=useState(false)
  const live=useRef(true),sending=useRef(false),enabled=useRef(!locked)
  useLayoutEffect(()=>{live.current=true;return ()=>{live.current=false}},[])
  useLayoutEffect(()=>{enabled.current=!locked},[locked])
  const show=(s:Interview)=>preview('mechanic-interview:'+s.id+':'+s.version)
  async function run(action:string,answer?:string){
    if(locked||sending.current)return
    const api=current().artifacts
    const base={stage_task:'mechanic',focus}
    const read=async()=>await api('grill',base) as Interview
    const change=async(s:Interview,action:string,fields={})=>await api('grill',{...base,action,...fields,
      operation_id:crypto.randomUUID(),interview_id:s.id,version:s.version,revision:s.project_revision}) as Interview
    if(action==='next'||action==='enter')opened()
    sending.current=true;wait(true);fail('')
    try{
      let s=action==='enter'||action==='read'?await read():session!
      if(!live.current)return
      if(!enabled.current){set(s);return}
      let ask=action==='next'
      if(action==='enter'&&s.status==='offered'){
        s=await change(s,'accept',{version_id:focus.version_id})
        ask=true
      }else if(action==='enter'&&s.status==='paused')s=await change(s,'resume')
      else if(action==='pause'){
        await change(s,'pause')
        if(live.current)close()
        return
      }else if(action==='answer'){
        s=await change(s,'answer',{question_id:pending(s)!.id,answer})
        if(!live.current)return
        write('')
        ask=!!s.dialogue&&s.status==='active'
      }
      if(!live.current)return
      if(!enabled.current){set(s);return}
      const flight=s.in_flight
      const request={operation_id:crypto.randomUUID(),interview_id:s.id,version:s.version,base_revision:s.project_revision}
      if(ask){
        await api('question',request)
        s=await read()
      }else if(flight&&action==='check'){
        await api('reconcile',{operation_id:flight.operation_id,task_id:flight.task_id,generation:flight.generation,action:'reconcile'})
        s=await read()
      }else if(flight&&(action==='retry'||action==='close')){
        await api('grill-recovery',{...request,task_id:flight.task_id,generation:flight.generation,
          ...(action==='retry'?{action:'retry_dispatch'}:{action:'close_attempt',reason:'创作者选择停止核对本次机制追问'})})
        s=await read()
      }
      for(let i=0;live.current&&running(s)&&i<150;i++){
        set(s)
        await new Promise(resolve=>setTimeout(resolve,1200))
        if(!live.current)return
        s=await read()
      }
      if(live.current){
        set(s)
        if(enabled.current&&action==='answer'&&s.status==='completed'&&s.asked?.some(i=>i.status==='answered'))show(s)
      }
    }catch{
      if(live.current)fail('暂时无法核对这条机制的访谈进度。请读取原记录，若原文或提取结果已变化，请重新打开明细。')
    }finally{sending.current=false;if(live.current)wait(false)}
  }
  const s=session,q=s&&pending(s),flight=s?.in_flight
  const answered=s?.asked?.filter(i=>i.status==='answered')||[]
  const send=(value:string)=>{if(validAnswer(value))void run('answer',value.trim())}
  if(!s&&!busy&&!error)return <button type="button" className="ls-start-interview" disabled={locked}
    onClick={()=>void run('enter')}>进入访谈</button>
  return <section className="ls-mechanic-interview" aria-label="机制访谈">
    <div className="ls-row">
      <b>机制访谈 · 第 {focus.line} 行{q?' · 第 '+(answered.length+1)+' 问':''}</b>
      <button type="button" disabled={locked&&busy} onClick={close}>返回原文</button>
    </div>
    {answered.map(a=><details key={a.id}><summary>{a.decision}</summary>{a.answer}</details>)}
    {s?.stop_reason&&<p>{s.stop_reason}</p>}
    {busy?<p role="status">{s&&running(s)?'正在准备机制问题…':'正在核对访谈记录…'}</p>:
      <fieldset disabled={locked}>
        {error?<><p role="alert">{error}</p><button type="button" onClick={()=>void run('read')}>读取原记录</button></>:
        s&&<>
          {s.status==='offered'||s.status==='paused'?<button type="button" onClick={()=>void run('enter')}>继续访谈</button>:
          q?<><InterviewChoices question={q} answer={send} label="机制访谈回答"/>
            <input aria-label="自己的回答" placeholder="也可以输入自己的回答" maxLength={2000} value={text}
              onChange={e=>write(e.target.value)} onKeyDown={e=>{
                if(e.key==='Enter'&&!e.nativeEvent.isComposing){e.preventDefault();send(text)}
              }}/>
            {text.trim()&&<button type="button" disabled={!validAnswer(text)} onClick={()=>send(text)}>记录回答</button>}
            <small>回答后会判断是否还需追问。结束时只生成修订预览，原稿不变。</small>
          </>:flight?.status==='paused'?<>
            {flight.retry_allowed?<button type="button" onClick={()=>void run('retry')}>已确认未发送，重试追问</button>:<>
              <small>上次追问结果待核对，不会自动重发。</small>
              {flight.operation_id&&<button type="button" onClick={()=>void run('check')}>核对追问回执</button>}
              {flight.owned&&<button type="button" onClick={()=>void run('close')}>关闭本次追问</button>}
            </>}
          </>:running(s)?<button type="button" onClick={()=>void run('read')}>读取原记录</button>:<>
            {answered.length>0&&s.status==='active'&&<small>已保留回答，可继续判断是否还需要追问。</small>}
            {answered.length>0&&<button type="button" className="ls-start-interview" onClick={()=>show(s)}>根据访谈生成修订建议</button>}
            {s.status==='active'&&<>
              {flight&&<small>未取得可用的追问。可以重新请求，原文未变。</small>}
              <button type="button" onClick={()=>void run('next')}>{answered.length?'继续追问':'请求本轮追问'}</button>
            </>}
          </>}
          {s.status==='active'&&<button type="button" onClick={()=>void run('pause')}>暂停访谈</button>}
        </>}
      </fieldset>}
  </section>
}
