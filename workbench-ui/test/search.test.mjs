import { test } from 'node:test'
import assert from 'node:assert/strict'
import {preview,search} from '../src/examples.ts'
test('search locates exact task and message and includes archived threads',()=>{
  const data=preview.seed()
  data[0].threads[0].archived=true
  const hits=search(data,'高野川','全部')
  assert.equal(hits.length,1)
  assert.deepEqual([hits[0].p,hits[0].i,hits[0].agent,hits[0].at],[0,0,'write',1])
  assert.equal(search(data,'雨伞','聊天')[0].at,1)
  assert.equal(search(data,'高野川','项目').length,0)
})
test('search covers edits, projects and attachment names',()=>{
  const data=preview.seed()
  data[0].threads[0].note='自定义画布文本'
  data[1].threads[0].main.messages[0].file='Plan.TXT'
  assert.equal(search(data,'画布','文件').length,1)
  assert.equal(search(data,'plan.txt','文件')[0].p,1)
  assert.equal(search(data,'工坊','项目')[0].p,1)
})
