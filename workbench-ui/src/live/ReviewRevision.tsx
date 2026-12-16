// ADR-0031/32/35. Revision is explicit and uses the same verified parent and journal as the catalog.
import {useRef,useState,type ReactNode} from 'react'
import type {DeliveryView} from './Delivery.tsx'
import {Editor} from './ArtifactCatalog.tsx'
import {revisionJournal,sameRef,verifyOriginal,type Artifact,type Original} from './artifacts.ts'
import {current} from './navigation.ts'

export function ReviewRevision({view,disabled,children}:{view:DeliveryView;disabled:boolean;children:ReactNode}){
  const modal=useRef<HTMLDialogElement>(null)
  const [item,edit]=useState<Original>()
  const [saved,record]=useState<Artifact>()
  const [error,fail]=useState('')
  const [busy,wait]=useState(false)
  const {active,journalWorkspace,artifacts:api,generation}=current()
  const [journal]=useState(()=>revisionJournal(journalWorkspace,view.project_id))
  const root=view.root
  if(!root||root.native_name!=='gdd.md'||root.version_id!==view.root_id||view.snapshot_id||active!==view.project_id)return null
  async function begin(){
    if(!root||busy||disabled)return
    if(item||saved){modal.current?.showModal();return}
    wait(true)
    fail('')
    try{
      if(journal.read()||document.querySelector('.ls-artifacts .ls-artifact-edit')){
        fail('项目成果里有修订或保存回执待处理。请先返回项目目录核对，原内容已保留。')
        return
      }
      const {artifact}=await api('read',{version_id:root.version_id})
      if(artifact.project_id!==view.project_id||artifact.native_name!==root.native_name||
        artifact.publication==='original'||!sameRef(root,artifact))throw new Error()
      await verifyOriginal(artifact,artifact)
      if(!modal.current||current().generation!==generation||current().active!==active||
        !modal.current.closest('.ls-review-dialog')?.hasAttribute('open'))return
      edit(artifact)
      modal.current.showModal()
    }catch{
      fail('无法核实这份 GDD 的原文或版本。请刷新选材后重试。')
    }finally{wait(false)}
  }
  function done(draft:Artifact){
    record(draft)
    edit(undefined)
    document.dispatchEvent(new CustomEvent('local01-artifacts'))
  }
  const close=()=>modal.current?.close()
  return <div className="ls-review-revision">
    <button type="button" disabled={disabled||busy} aria-haspopup="dialog" className="primary" onClick={()=>void begin()}>
      {busy?'正在核对原文…':saved?'查看新版本记录':item?'继续修订本版 GDD':'对照清单修订 GDD'}</button>
    {error&&<p role="alert">{error}</p>}
    {saved&&<p>已保存「{saved.filename}」。当前预审仍是原版，请返回项目目录查看新版核验进度。</p>}
    <dialog ref={modal} className="ls-inspection ls-revision-dialog" aria-label="对照清单修订 GDD">
      <header><strong>对照清单修订 GDD</strong>
        <button type="button" aria-label="关闭修订" onClick={close}>×</button></header>
      <div className="ls-inspection-body">
        {saved?<div role="status"><h3>已另存新版本 · {saved.filename}</h3>
          <p>原版和本次预审选择未改变。返回项目目录查看新版本，待核验完成后重新选择它进行预审。</p>
          <button type="button" onClick={close}>返回原版预审</button></div>:item&&
          <div className="ls-revision-columns">
            <div><h3>本版待办</h3>
              <p>逐项核对右侧原文。属于后续版本的内容可以写明本版暂不包含，并说明原因。清单本身不会写入设计稿。</p>
              {children}
            </div>
            <div><h3>{item.filename}</h3>
              <small>关闭后可在当前选材中继续。刷新页面或切换项目、选材前请先保存。保存后会重新核验，可能使用模型额度。</small>
              <Editor item={item} api={api} journal={journal} prior={null} saved={done}
                cancel={close} reset={()=>{}} review/>
            </div>
          </div>}
      </div>
    </dialog>
  </div>
}
