// ADR-0031/32/36. Only explicit user refreshes need consent. Background reads stay independent.
import {useRef,useState} from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import {RefreshCw,X} from 'lucide-react'

type Props={label:string;hint?:string;disabled?:boolean;file?:string;description:string;onConfirm:()=>void}

export function ConfirmRefresh({label,hint,disabled,file,description,onConfirm}:Props){
  const [open,setOpen]=useState(false)
  const pending=useRef(false)
  const cancel=useRef<HTMLButtonElement>(null)
  function change(next:boolean){
    pending.current=next
    setOpen(next)
  }
  function confirm(){
    if(!pending.current||disabled)return
    change(false)
    onConfirm()
  }
  return <Dialog.Root open={open} onOpenChange={change}>
    <Dialog.Trigger type="button" className="ls-refresh" aria-label={label} disabled={disabled} data-hint={hint||label}>
      <RefreshCw aria-hidden="true"/>
    </Dialog.Trigger>
    <Dialog.Portal>
      <Dialog.Overlay className="ls-shade"/>
      <Dialog.Content className="ls-prompt ls-refresh-prompt" onOpenAutoFocus={event=>{
        event.preventDefault()
        cancel.current?.focus()
      }}>
        <div className="ls-row">
          <Dialog.Title>{label}？</Dialog.Title>
          <Dialog.Close aria-label="关闭" type="button"><X aria-hidden="true"/></Dialog.Close>
        </div>
        <Dialog.Description>{file&&<strong>{file}</strong>}{description}</Dialog.Description>
        <div className="ls-row">
          <Dialog.Close type="button" ref={cancel}>取消</Dialog.Close>
          <button type="button" className="primary" onClick={confirm} disabled={disabled}>确认刷新</button>
        </div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>
}
