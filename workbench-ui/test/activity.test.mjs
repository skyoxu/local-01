// ADR-0035. Do not replay prior receipts, store request data, or conflate submission with task success.
import test from 'node:test'
import assert from 'node:assert/strict'
import {advance,initialFeed} from '../src/live/activity.ts'

test('only transitions are announced, scoped to the project and bounded by the verified cursor',()=>{
  const step={project:'a',key:'task:1',label:'Executor',status:'completed',cursor:7,baseline:true}
  let feed=advance(initialFeed(),step)
  assert.equal(feed.items.length,0)
  feed=advance(feed,{...step,status:'running',cursor:8,baseline:false})
  assert.equal(feed.unread,0)
  feed=advance(feed,{...step,status:'session_ready',cursor:9})
  assert.equal(feed.items.length,1)
  feed=advance(feed,{...step,cursor:10})
  assert.equal(feed.unread,1)
  assert.equal(advance(feed,step),feed)
  assert.equal(advance(feed,{...step,cursor:11}).items.length,2)
  feed=advance(feed,{...step,project:'b',status:'running',cursor:1})
  assert.equal(feed.items.length,3)
  assert.equal(feed.items[0].project,'b')
})
test('the journal keeps 100 recent entries without input text and reports uncertain outcomes separately',()=>{
  let feed=initialFeed()
  for(let n=0;n<110;n++)feed=advance(feed,{project:'a',label:'Pin',status:'completed',prompt:'PRIVATE'})
  feed=advance(feed,{label:'Save',status:'unknown'})
  assert.equal(feed.items.length,100)
  assert.equal(feed.items[0].status,'unknown')
  assert.doesNotMatch(JSON.stringify(feed),/PRIVATE/)
})
