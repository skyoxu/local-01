// AD-12. A failed read-back after generation cannot establish refusal.
import type {Navigation} from './navigation.ts'
type Scope=Pick<Navigation,'workspace'|'journalWorkspace'|'active'|'generation'>
export type ExportNotice=Scope&{snapshot:string;operation:string;message?:string}
const unknown='未能确认下载。请核对导出记录及下载列表，未自动重试。'
const reasons=new Map([
  ['owner_unverified','请重新登录并核对签认快照后导出。'],
  ['observer_only','当前服务未允许导出，请刷新并检查工作台版本。'],
  ['delivery_changed','选材已变更，请刷新选材并重新核对签认版本。'],
  ['unknown_confirmation','未找到签认记录，请从本项目的签认历史选择版本。'],
  ['invalid_confirmation_snapshot','签认快照缺件或校验失败，请核对该版本的签认历史和原件。'],
  ['delivery_unverified','导出记录校验失败，请核对该快照的历史记录。'],
  ['operation_conflict','操作号与其他导出冲突，请核对导出记录。'],
])
export function exportFailure(error:unknown){
  const code=(error as {exportDenial?:string}|null)?.exportDenial
  if(!code)return unknown
  return '导出已拒绝。'+(reasons.get(code)||'请求未通过校验，请刷新项目并核对签认版本。')
}
export function exportNotice(saved:ExportNotice|undefined,nav:Scope,current?:string){
  if(!saved||!nav.active||saved.workspace!==nav.workspace||saved.journalWorkspace!==nav.journalWorkspace||
     saved.active!==nav.active)return {inline:'',summary:''}
  const message=saved.message||(saved.generation===nav.generation?'正在核对快照并生成交付包…':unknown)
  const text=message+' 操作 '+saved.operation
  return current===saved.snapshot?{inline:text,summary:''}:{inline:'',summary:'快照 '+saved.snapshot.slice(0,12)+' · '+text}
}
