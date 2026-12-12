import {test} from 'node:test'
import assert from 'node:assert/strict'
import {projects,children,recent,title,label} from '../src/live/navigation.ts'
const thread=(thread_id,sequence,last_reply,pinned=false)=>({thread_id,sequence,last_reply,pinned})
const a={name:'Alpha',navigation:{title:'Project A',main_thread_id:'a',threads:[
  thread('a',1,'2026-01-01T00:30:00Z'),thread('b',2,'2026-01-01T00:10:00Z',true),thread('draft',3)]}}
const b={name:'Beta',navigation:{pinned:true,threads:[thread('c',1,'2026-01-01T08:20:00+08:00')]}}
test('project pins and conversation pins do not affect recency across all projects',()=>{
  assert.deepEqual(projects([a,b]),[b,a])
  assert.deepEqual(children(a).map(t=>t.thread_id),['b','a','draft'])
  assert.deepEqual(recent([b,a]).map(row=>row.thread.thread_id),['a','c','b'])
  assert.deepEqual(recent([b]).map(row=>row.thread.thread_id),['c'])
  assert.deepEqual(recent([]),[])
  assert.equal(label(a),'Project A')
  assert.equal(title(a,a.navigation.threads[0]),'项目主对话')
})
