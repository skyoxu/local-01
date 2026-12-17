// ADR-0031. One floating layer for React and the mounted native workspace controls.
import {autoUpdate,flip,offset,shift,useFloating} from '@floating-ui/react-dom'
import {useEffect,useId,useLayoutEffect,useState} from 'react'
import {createPortal} from 'react-dom'
import './hints.css'

type Hint={target:HTMLElement;text:string}
const selector='[data-hint],button[title],span[title],time[title],summary[title],a[title]'
const read=(node:HTMLElement)=>node.dataset.hint||node.title

function Bubble({target,text}:Hint){
  const id=useId()
  const {refs,floatingStyles,isPositioned}=useFloating({
    elements:{reference:target},strategy:'fixed',placement:'top',open:true,
    middleware:[offset(8),flip({padding:10}),shift({padding:10})],
    whileElementsMounted:autoUpdate,
  })
  useLayoutEffect(()=>{
    const previous=target.getAttribute('aria-describedby')
    target.setAttribute('aria-describedby',[previous,id].filter(Boolean).join(' '))
    return ()=>{
      const rest=target.getAttribute('aria-describedby')?.split(' ').filter(value=>value!==id).join(' ')
      if(rest)target.setAttribute('aria-describedby',rest)
      else target.removeAttribute('aria-describedby')
    }
  },[id,target])
  return createPortal(<div id={id} ref={refs.setFloating} role="tooltip" className="ls-hint"
    style={{...floatingStyles,visibility:isPositioned?'visible':'hidden'}}>
    <div>{text}</div>
  </div>,target.closest('dialog[open]')??document.body)
}

export function WorkspaceHints(){
  const [hint,set]=useState<Hint>()
  useEffect(()=>{
    let anchor:HTMLElement|undefined, timer:number|undefined, restore:(()=>void)|undefined
    let touch:HTMLElement|undefined
    const events=new AbortController()
    const options={capture:true,signal:events.signal}
    function dismiss(){
      if(!anchor)return
      window.clearTimeout(timer)
      restore?.()
      restore=anchor=undefined
      set(undefined)
    }
    function find(e:Event){
      if(!(e.target instanceof Element))return
      const node=e.target.closest<HTMLElement>(selector)
      if(node&&read(node)?.trim()&&!node.closest('[hidden],[inert]'))return node
    }
    function show(node:HTMLElement,delay:number){
      dismiss()
      anchor=node
      timer=window.setTimeout(()=>{
        if(!node.isConnected||!node.getClientRects().length||!read(node))return dismiss()
        // Older controls also run outside Studio. Suppress only their native hover hint while ours is open.
        const title=node.getAttribute('title')
        const text=read(node)
        if(title)node.removeAttribute('title')
        const changes=new MutationObserver(dismiss)
        changes.observe(node,{attributes:true,attributeFilter:['title','data-hint','hidden','disabled']})
        const visibility=new IntersectionObserver(([item])=>{if(!item.isIntersecting)dismiss()})
        visibility.observe(node)
        restore=()=>{
          changes.disconnect()
          visibility.disconnect()
          if(title&&!node.hasAttribute('title'))node.title=title
        }
        set({target:node,text})
      },delay)
    }
    function leave(e:MouseEvent|FocusEvent){
      if(anchor?.contains(e.target as Node)&&(!(e.relatedTarget instanceof Node)||!anchor.contains(e.relatedTarget)))dismiss()
    }
    document.addEventListener('pointerover',e=>{
      if(e.pointerType==='touch'||e.buttons||anchor?.contains(e.target as Node))return
      const node=find(e)
      if(node)show(node,110)
    },options)
    document.addEventListener('pointerout',e=>{if(e.pointerType!=='touch')leave(e)},options)
    document.addEventListener('focusin',e=>{
      const node=find(e)
      if(node?.matches(':focus-visible'))show(node,0)
    },options)
    document.addEventListener('focusout',leave,options)
    document.addEventListener('pointerdown',e=>{
      dismiss()
      touch=undefined
      const node=e.pointerType==='touch'?find(e):undefined
      if(node){
        show(node,470)
        touch=node
      }
    },options)
    document.addEventListener('pointerup',e=>{
      if(e.pointerType!=='touch')return
      if(!restore)dismiss()
      else timer=window.setTimeout(dismiss,2400)
    },options)
    document.addEventListener('click',e=>{
      if(touch&&touch===anchor&&restore&&touch.contains(e.target as Node)){
        e.preventDefault()
        e.stopPropagation()
      }else dismiss()
      touch=undefined
    },options)
    document.addEventListener('keydown',e=>{
      if(e.key==='Escape'&&restore){
        e.preventDefault()
        e.stopPropagation()
      }
      dismiss()
    },options)
    for(const event of ['pointercancel','close'])document.addEventListener(event,dismiss,options)
    window.addEventListener('blur',dismiss,options)
    return ()=>{events.abort();dismiss()}
  },[])
  return hint?<Bubble {...hint}/>:null
}
