// Synthetic content only. No live project, account, tool or model.
import { room, thread } from './model.ts'
import type { Project, Thread, Product, Exchange, Message } from './model.ts'
export type Chat=Thread & { pin?:boolean; archived?:boolean; note?:string }
export type Space=Omit<Project,"threads"> & {threads:Chat[]}
export const pair=(q:string,a:string,part?:string):Message[]=>[
  {role:'user',text:q},{role:'assistant',text:a,part}
]
export const empty=(id:string,name:string):Space=>({
  id,name,current:'',done:[],skipped:[],threads:[thread('新聊天')],index:0
})
export const guide='京都慢行手记'
export const itinerary=[
  ['第一天 · 东山','上午从清水寺沿坡道散步到二年坂。午后去祇园，傍晚沿鸭川看日落。'],
  ['第二天 · 左京','从出町柳步行到惠文社一乘寺店。给书店留出一个下午，不再安排景点。'],
  ['第三天 · 岚山','早起走竹林小径，在渡月桥附近午餐。下午留给返程，不跨城赶车。']
]
export const textGuide=itinerary.map(([a,b])=>a+'\n'+b).join('\n\n')
function seed(){
  const home=empty('home','个人空间'),trip=empty('trip','旅行计划'),studio=empty('studio','创意工坊')
  const t:Chat=thread('京都三日慢游计划',pair('京都三天两夜，想逛独立书店，也想看日落。帮我排个不赶路的行程。',
    '建议每天只逛一个街区。第一天在东山散步，傍晚去鸭川看日落。第二天留给左京的书店，最后一天从岚山轻松返程。','guide'))
  t.children.research=room(pair('比较适合慢游的街区。','东山适合步行，鸭川河畔视野开阔。把这两处放在同一天，日落前就不用再换车。'))
  t.children.write=room(pair('帮我整理书店和散步路线。','把惠文社一乘寺店放在第二天下午。上午从出町柳出发，沿高野川散步，中途可以找家咖啡店休息。'))
  t.selected='research'
  trip.threads=[t,thread('随身行李清单',pair('三天的行李怎么精简？','带两套换洗衣物、轻便雨伞、充电线和舒适的鞋。'))]
  home.threads=[thread('每周阅读计划',pair('怎么安排每天的阅读时间？','先从睡前二十分钟开始。周日重读一周的笔记。')),
    thread('周末咖啡地图',pair('帮我做个咖啡店记录模板。','记录店名、风味、座位、光线和最喜欢的角落。'))]
  studio.threads=[thread('春季展览提案',pair('小展览怎么取名？','可以叫「风经过的房间」。让观众沿着光线感受四季。'))]
  return [trip,studio,home]
}
export const preview:Product={id:'demo',title:'Studio',steps:[],seed,create:name=>empty(crypto.randomUUID(),name),skills:[
  {id:'research',name:'调研助手',hint:'搜集并比较资料',icon:'search',txt:true},
  {id:'write',name:'写作助手',hint:'组织内容与草稿',icon:'pen',txt:true}
]}
export const answer:Exchange=({skill,text})=>({role:'assistant',text:
  (skill==='research'?'我会从范围、来源和差异三个角度整理这项调研。':
    skill==='write'?'我会保留主要观点，按引言、正文和结尾整理草稿。':
    '这条消息已加入当前对话。你可以继续追问、查看摘要，或在下方创建分支。')
  +'\n\n示例回复 · '+(text.slice(0,42)||'附件已选中')})
export const filters=['全部','聊天','项目','文件','子智能体'] as const
export type Hit={p:number;i:number;label:string;kind:string;excerpt:string;agent?:string;at?:number}
export function search(data:Space[],query:string,filter:string,product=preview) {
  const result:Hit[]=[]
  const q=query.toLocaleLowerCase().trim()
  function add(h:Hit) {
    if(filter!=='全部'&&h.kind!==filter)return
    const index=h.excerpt.toLocaleLowerCase().indexOf(q)
    if(index<0&&!h.label.toLocaleLowerCase().includes(q))return
    result.push({...h,excerpt:(index>16?'…':'')+h.excerpt.slice(Math.max(0,index-16),Math.max(0,index)+60)})
  }
  data.forEach((s,p)=>{
    s.threads.forEach((t:Chat,i)=>{
      const locate=(msgs:Message[])=>msgs.findIndex(m=>q&&m.text.toLocaleLowerCase().includes(q))
      const at=locate(t.main.messages)
      add({p,i,kind:'聊天',label:t.title,excerpt:t.main.messages[at>=0?at:0]?.text||s.name,at:at<0?undefined:at})
      for(const [agent,r] of Object.entries(t.children)){
        const pos=locate(r.messages)
        add({p,i,agent,kind:'子智能体',label:product.skills.find(a=>a.id===agent)!.name+' · '+t.title,
          excerpt:r.messages[pos>=0?pos:0]?.text||'',at:pos<0?undefined:pos})
      }
      if(t.main.messages.some(m=>m.part==='guide'))add({p,i,kind:'文件',label:guide,excerpt:t.note??textGuide})
      for(const [k,r] of [['',t.main],...Object.entries(t.children)] as const)
        r.messages.forEach((m,j)=>{if(m.file)add({p,i,at:j,agent:k||undefined,kind:'文件',label:m.file,excerpt:t.title})})
    })
    if(s.id!=='home')add({p,i:s.index,kind:'项目',label:s.name,excerpt:'项目 · '+s.threads.length+' 个聊天'})
  })
  return result
}
