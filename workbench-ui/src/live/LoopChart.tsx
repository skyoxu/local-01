// The numbered section documents design intent. Only a witnessed state ID can prove a return.
import {useState} from 'react'
import {ArrowDown,ArrowLeft,ArrowRight,ArrowUp,Repeat2} from 'lucide-react'
import type {ReactNode} from 'react'
import './loopChart.css'

type Point={heading:string;body:string;detail:ReactNode;key:string}
export function LoopChart({points,returnLabel}:{points:Point[];returnLabel?:string}){
  const [selected,select]=useState('')
  const current=points.find(p=>p.key===selected)||points[0]
  const cols=Math.ceil(points.length/2)
  const multi=points.length>2
  return <div className="lc-chart">
    <div className="lc-scroll">
      <div className="lc-grid" style={{gridTemplateColumns:'repeat('+(multi?cols:points.length)+', minmax(164px, 1fr))'}}>
        {points.map((p,i)=>{
          const first=i===0,last=i===points.length-1
          const corner=multi&&i===cols-1
          const lower=multi&&i>=cols
          const dir=lower?'left':corner?'down':'right'
          const Arrow=lower?ArrowLeft:corner?ArrowDown:ArrowRight
          const span=lower&&i===cols&&points.length%2?2:1
          const col=lower?points.length-i:i+1
          return <div key={p.key} className="lc-node" style={{gridColumn:col+' / span '+span,gridRow:lower?2:1}}>
            <button type="button" aria-pressed={p===current} onClick={()=>select(p.key)}>
              <b><i>{i+1}</i>{p.heading}</b><span>{p.body}</span>
            </button>
            {!last&&<div className={'lc-arrow lc-'+dir}><Arrow aria-hidden/></div>}
            {first&&multi&&returnLabel&&<div className="lc-arrow lc-back"><ArrowUp aria-hidden/>{returnLabel}</div>}
          </div>
        })}
      </div>
    </div>
    {!multi&&returnLabel&&<div className="lc-repeat"><Repeat2/>{returnLabel}</div>}
    <div className="lc-detail">{current.detail}</div>
  </div>
}
