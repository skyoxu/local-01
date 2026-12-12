// Local 01 reference shell, ADR-0031. Keep instance details and provider credentials out of the view.
export type Step = { id: string; name: string; required?: boolean; skill?: string }
export type Skill = { id: string; name: string; hint: string; icon: 'pen' | 'search'; txt: boolean }
export type Message = { role: 'user' | 'assistant' | 'notice'; text: string; part?: string; file?: string }
export type Room = { messages: Message[]; draft: string; file?: string; mode?: string; error?: string }
export type Thread = { title: string; main: Room; children: Record<string, Room>; selected?: string; open: boolean }
export type Project = {
  id: string; name: string; current: string; done: string[]; skipped: string[]
  threads: Thread[]; index: number
}
export type Product = {
  id: string; title: string; steps: Step[]; skills: Skill[]
  seed: () => Project[]; create: (name: string, research: string) => Project
  researchChoice?: boolean
}
export type Request = {
  project: string; thread: number; skill?: string; text: string; file?: string
  history: readonly Message[]
}
// A preview exchange has no network or mutation authority. A live adapter must use server IDs and receipts.
export type Exchange = (request: Request) => Message
export const room = (messages: Message[] = []): Room => ({ messages, draft: '' })
export function thread(title: string, messages: Message[] = []): Thread {
  return { title, main: room(messages), children: {}, open: false }
}
export const active = (p: Project) => p.threads[p.index]
export const getRoom = (t: Thread, key?: string) => key ? t.children[key] : t.main
export function fork(p: Project, at: number) {
  const msgs = active(p).main.messages
  if (msgs[at]?.role !== 'assistant') return false
  p.index = p.threads.length
  p.threads.push(thread('分支 ' + p.index, structuredClone(msgs.slice(0, at + 1))))
  return true
}
export function show(t: Thread, key: string) {
  t.children[key] ??= room()
  t.selected = key
  t.open = true
}
export function deliver(p: Project, product: Product, exchange: Exchange, key?: string) {
  const t = active(p)
  const input = getRoom(t, key)
  const text = input.draft.trim()
  if (!text && !input.file) return false
  const target = key ?? input.mode
  const skill = product.skills.find(s => s.id === target)
  if (target && !skill) return false
  if (input.file && skill && !skill.txt) {
    input.error = '此模式仅支持文字，请先移除附件。'
    return false
  }
  // Preserve the draft and attachment on a rejected hand-off.
  const prior = target ? t.children[target]?.messages ?? [] : t.main.messages
  const req = { project: p.id, thread: p.index, skill: target, text, file: input.file, history: structuredClone(prior) }
  let response: Message
  try {
    response = exchange(req)
  } catch {
    input.error = '这次发送没有完成，草稿已保留。'
    return false
  }
  const msg: Message = { role: 'user', text, file: input.file }
  if (target && !key) {
    show(t, target)
    t.main.messages.push(msg, { role: 'notice', text: '已交给「' + skill!.name + '」，在子会话中继续。' })
  }
  getRoom(t, target).messages.push(msg, response)
  input.draft = ''
  delete input.file
  delete input.mode
  delete input.error
  return true
}
export function validateTxt(file: Pick<File, 'name' | 'size'>) {
  if (!/^[^\\/]+\.txt$/i.test(file.name)) return '仅支持 .txt 文本文件。'
  if (!file.size || file.size > 1024 * 1024) return '请选择非空、大小不超过 1 MiB 的 TXT 文件。'
  return ''
}
