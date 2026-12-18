// ADR-0031/32/36. Only explicit user refreshes need consent. Background reads stay independent.
import {EvidenceRefresh} from './EvidenceRefresh.tsx'
import {useContext,useLayoutEffect,useRef,useState} from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import {RefreshCw,X} from 'lucide-react'

type Props={inline?:boolean;kind?:'focus'|'check';label:string;hint?:string;disabled?:boolean;file?:string;description:string;onConfirm:()=>void|Promise<unknown>}

export function ConfirmRefresh({inline,kind,label,hint,disabled,file,description,onConfirm}:Props){
  const refresh=useContext(EvidenceRefresh).kind
  const [loading,wait]=useState(false)
  const busy=kind?refresh===kind:loading
  const locked=disabled||(kind?!!refresh:loading)
  const [open,setOpen]=useState(false)
  const trigger=useRef<HTMLButtonElement>(null)
  const pending=useRef(false)
  function change(next:boolean){
    pending.current=next
    setOpen(next)
  }
  async function confirm(){
    if(!pending.current||locked)return
    change(false)
    if(kind){onConfirm();return}
    wait(true)
    try{await onConfirm()}finally{wait(false)}
  }
  return <Dialog.Root open={open} onOpenChange={change}>
    <Dialog.Trigger ref={trigger} type="button" className={inline?"ls-recheck":"ls-refresh"} aria-label={label} disabled={locked} aria-busy={busy} data-hint={hint||label}>
      <RefreshCw aria-hidden="true"/>{inline&&(busy?"核验刷新中…":label)}
    </Dialog.Trigger>
    {/* Keep confirmation in the native dialog's top layer. */}
    <RefreshDialog title={inline?'确认重新核验':label} description={<>{file&&<strong>{file}</strong>}{description}</>}
      accept="确认刷新" onAccept={confirm} disabled={locked} container={inline?trigger.current?.closest('dialog'):undefined}/>
  </Dialog.Root>
}
// The same Radix surface is available to the summary, the top-layer inspector and the child task.
type Question={title:string;description:string;confirm:string;container?:HTMLElement;resolve:(value:boolean)=>void}
type Ask=(title:string,description:string,confirm:string)=>Promise<boolean>
export function MechanicsConfirmation(){
  const [question,set]=useState<Question>()
  const pending=useRef<Question|undefined>(undefined)
  const busy=useContext(EvidenceRefresh).kind
  useLayoutEffect(()=>{
    const panel=document.getElementById('rule-checks') as HTMLElement & {askMechanics?:Ask;assessmentBusy?:()=>boolean}
    panel.askMechanics=(title,description,confirm)=>new Promise(resolve=>{
      if(pending.current||panel.assessmentBusy?.())return resolve(false)
      const container=document.querySelector<HTMLElement>('dialog.ls-inspection[open]')??undefined
      pending.current={title,description,confirm,resolve,container}
      set(pending.current)
    })
    return ()=>{delete panel.askMechanics;pending.current?.resolve(false);pending.current=undefined}
  },[])
  function finish(accepted:boolean){
    if(!question||pending.current!==question)return
    pending.current=undefined
    set(undefined)
    question.resolve(accepted)
  }
  if(!question)return null
  return <Dialog.Root open onOpenChange={value=>{if(!value)finish(false)}}>
    <RefreshDialog title={question.title} description={question.description} container={question.container}
      accept={question.confirm} onAccept={()=>finish(true)} disabled={!!busy} mechanics/>
  </Dialog.Root>
}

function RefreshDialog({title,description,container,accept,onAccept,disabled,mechanics}:{
  title:string;description:React.ReactNode;container?:HTMLElement|null;accept:string
  onAccept:()=>void;disabled?:boolean;mechanics?:boolean
}){
  const cancel=useRef<HTMLButtonElement>(null)
  return (
    <Dialog.Portal container={container}>
      <Dialog.Overlay className="ls-shade"/>
      <Dialog.Content className="ls-prompt ls-refresh-prompt" data-mechanics-prompt={mechanics?"":undefined} onOpenAutoFocus={event=>{
        event.preventDefault()
        cancel.current?.focus()
      }}>
        <div className="ls-row">
          <Dialog.Title>{title}？</Dialog.Title>
          <Dialog.Close aria-label="关闭" type="button"><X aria-hidden="true"/></Dialog.Close>
        </div>
        <Dialog.Description>{description}
          {container&&'确认后将关闭本版核验，进度和结果会在页面顶部显示。'}
        </Dialog.Description>
        <div className="ls-row">
          <Dialog.Close type="button" ref={cancel}>取消</Dialog.Close>
          <button type="button" className="primary" onClick={onAccept} disabled={disabled}>{accept}</button>
        </div>
      </Dialog.Content>
    </Dialog.Portal>
  )
}
