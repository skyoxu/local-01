// ADR-0031. Exercise the UI state contract without connecting to a live workspace.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { thread, active, show, deliver, fork, validateTxt } from '../src/model.ts'
const kit = {skills: [{id:'research',name:'研究',txt:false},{id:'design',name:'设计',txt:true}]}
const build = () => ({id:'a', threads:[thread('Main')],index:0})
const exchange = req => ({role:'assistant', text:req.text + ' ok'})

test('selecting a skill routes one prompt and preserves both drafts across hide and switch', () => {
  const p=build(), t=active(p)
  t.main.draft='first'
  t.main.mode='design'
  assert.ok(deliver(p,kit,exchange))
  assert.ok(t.open)
  assert.equal(t.selected,'design')
  assert.equal(t.main.mode,undefined)
  assert.equal(t.main.messages.at(-1).role,'notice')
  assert.equal(t.children.design.messages.at(-1).text,'first ok')
  t.main.draft='main draft'
  t.children.design.draft='child'
  t.open=false
  show(t,'research')
  t.children.research.draft='question'
  show(t,'design')
  assert.equal(t.children.design.draft,'child')
  assert.ok(deliver(p,kit,exchange,'design'))
  assert.equal(t.main.draft,'main draft')
  assert.equal(t.children.research.draft,'question')
  assert.equal(t.main.messages.length,2)
})
test('child exchange never receives unrelated conversation history',()=>{
  const p=build(),t=active(p)
  t.main.draft='private'
  deliver(p,kit,exchange)
  show(t,'design')
  t.children.design.draft='draft'
  deliver(p,kit,exchange,'design')
  t.main.mode='research'
  t.main.draft='start'
  let captured
  deliver(p,kit,r=>{ captured=r;return exchange(r) })
  assert.deepEqual(captured.history,[])
  assert.equal(captured.skill,'research')
  assert.equal(build().threads[0].main.messages.length,0)
})
test('a fork captures the chosen main answer only',()=>{
  const p=build(), t=active(p)
  for(const x of ['a','b']){t.main.draft=x;deliver(p,kit,exchange)}
  show(t,'research')
  assert.equal(fork(p,0),false)
  assert.equal(fork(p,1),true)
  assert.deepEqual(active(p).main.messages.map(m=>m.text),['a','a ok'])
  assert.deepEqual(active(p).children,{})
  assert.equal(t.main.messages.length,4)
})
test('reject invalid files, protect drafts on errors and allow leaving a skill',()=>{
  const p=build(), t=active(p)
  assert.ok(validateTxt({name:'test.txt.exe',size:10}))
  assert.ok(validateTxt({name:'test.txt',size:1048577}))
  assert.equal(validateTxt({name:'a.TXT',size:42}),'')
  Object.assign(t.main,{draft:'text',file:'a.txt',mode:'research'})
  assert.equal(deliver(p,kit,exchange),false)
  delete t.main.mode
  assert.equal(deliver(p,kit,()=>{throw Error()}),false)
  assert.equal(t.main.draft,'text')
  assert.ok(deliver(p,kit,exchange))
  assert.equal(t.main.messages[0].file,'a.txt')
  assert.equal(t.main.error,undefined)
})
