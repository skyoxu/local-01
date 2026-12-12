// ADR-0031. Local playback only. Production cancellation must use server receipts.
import type { Message, Room } from './model.ts'
export class Playback {
  private runs=new Map<Room,{msg:Message;chars:string[];pos:number}>()
  private originals=new WeakMap<Message,string>()
  private stopped=new WeakSet<Message>()
  busy(room?:Room){return !!room&&this.runs.has(room)}
  interrupted(msg:Message){return this.stopped.has(msg)}
  start(room:Room){
    const msg=room.messages.at(-1)
    if(this.busy(room)||msg?.role!=='assistant'||msg.part||!msg.text)return false
    const original=this.originals.get(msg)??msg.text
    this.originals.set(msg,original)
    this.stopped.delete(msg)
    const chars=Array.from(original)
    msg.text=chars[0]
    this.runs.set(room,{msg,chars,pos:1})
    return true
  }
  tick(){
    if(!this.runs.size)return false
    for(const [room,job] of this.runs){
      job.pos+=2
      job.msg.text=job.chars.slice(0,job.pos).join('')
      if(job.pos>=job.chars.length)this.runs.delete(room)
    }
    return true
  }
  stop(room:Room){
    const job=this.runs.get(room)
    if(!job)return
    this.stopped.add(job.msg)
    this.runs.delete(room)
  }
}
export function excerpt(text:string){
  const first=text.split(/(?<=[。！？])|\n/u)[0]
  return first.length>60?first.slice(0,60)+'…':first
}
