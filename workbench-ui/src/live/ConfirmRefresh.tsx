// ADR-0031/32/36. Only explicit user refreshes need consent. Background reads stay independent.
import {EvidenceRefresh} from './EvidenceRefresh.tsx'
import {useContext,useRef,useState} from 'react'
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
  const cancel=useRef<HTMLButtonElement>(null)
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
    <Dialog.Portal container={inline?trigger.current?.closest('dialog'):undefined}>
      <Dialog.Overlay className="ls-shade"/>
      <Dialog.Content className="ls-prompt ls-refresh-prompt" onOpenAutoFocus={event=>{
        event.preventDefault()
        cancel.current?.focus()
      }}>
        <div className="ls-row">
          <Dialog.Title>{inline?'确认重新核验':label}？</Dialog.Title>
          <Dialog.Close aria-label="关闭" type="button"><X aria-hidden="true"/></Dialog.Close>
        </div>
        <Dialog.Description>{file&&<strong>{file}</strong>}{description}
          {inline&&'确认后将关闭本版核验，进度和结果会在页面顶部显示。'}
        </Dialog.Description>
        <div className="ls-row">
          <Dialog.Close type="button" ref={cancel}>取消</Dialog.Close>
          <button type="button" className="primary" onClick={confirm} disabled={locked}>确认刷新</button>
        </div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
