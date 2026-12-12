import { test } from 'node:test'
import assert from 'node:assert/strict'
import { room } from '../src/model.ts'
import { Playback,excerpt } from '../src/playback.ts'
test('stop and replay are per room and never duplicate the original prompt',()=>{
  const stream=new Playback()
  const a=room([{role:'assistant',text:'🎨春季提案'}])
  const b=room([{role:'assistant',text:'保留这条信息'}])
  stream.start(a);stream.start(b)
  assert.equal(a.messages[0].text,'🎨')
  stream.stop(a)
  for(let i=0;i<5;i++)stream.tick()
  assert.equal(b.messages[0].text,'保留这条信息')
  assert.equal(a.messages[0].text,'🎨')
  assert.ok(stream.interrupted(a.messages[0]))
  stream.start(a)
  assert.equal(stream.start(a),false)
  for(let i=0;i<5;i++)stream.tick()
  assert.deepEqual(a.messages,[{role:'assistant',text:'🎨春季提案'}])
  assert.equal(stream.busy(a),false)
  assert.equal(stream.interrupted(a.messages[0]),false)
})
test('summary keeps the lead sentence and avoids repeating long replies',()=>{
  assert.equal(excerpt('看日落。搜书店。'),'看日落。')
  assert.equal(excerpt('a'.repeat(100)).length,61)
})
