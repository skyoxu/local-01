import { test } from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import {readFileSync} from 'node:fs'
const script=readFileSync('../workbench/web/workspace-request.js','utf8')
test('pages without the desktop chat form retain the classic client',()=>{
  for(const hostname of ['example.invalid','127.0.0.1']){
    const context={location:{protocol:hostname==='127.0.0.1'?'http:':'https:',hostname},document:{getElementById:()=>null}}
    vm.runInNewContext(script,context)
    assert.equal(typeof context.bindWorkbenchRequest,'function')
  }
})
test('desktop build does not ship preview chat or reply playback',()=>{
  assert.ok(script.includes('127.0.0.1'))
  assert.ok(!script.includes('京都慢行手记'))
  const code=readFileSync('src/live/Studio.tsx','utf8')
  assert.doesNotMatch(code,/api\/|local01\.session|fetch\(|Playback|\.\/examples/)
})

// Exercise the actual entry guard with the bundle body replaced by a sentinel.
test('Studio is limited to the desktop and the named HTTPS invitation page',()=>{
  const marker='/* Generated from workbench-ui/src/live by npm run build. */'
  const guard=script.split(marker)[1].trimStart().split('\n')[0]
  assert.match(guard,/^if .*\{$/)
  function mounts(url,{access=true,chat=true}={}){
    const context={location:new URL(url),mounted:false,document:{
      getElementById:id=>chat&&id==='project-chat-form',
      querySelector:s=>access&&s==='script[src="/local01-access.js"]'
    }}
    vm.runInNewContext(guard+' mounted=true; }',context)
    return context.mounted
  }
  const invited='https://local01.example.invalid'
  assert.equal(mounts('http://127.0.0.1:8765/',{access:false}),true)
  assert.equal(mounts(invited+'/'),true)
  const alias='https://gdd.example.invalid'
  assert.equal(mounts(alias+'/'),true)
  assert.equal(mounts(alias,{access:false}),false)
  assert.equal(mounts(alias,{chat:false}),false)
  for (const other of ['http://gdd.example.invalid',alias.replace('gdd.',''),alias+':8443',alias+'.example.org'])
    assert.equal(mounts(other),false)
  assert.equal(mounts(invited,{access:false}),false)
  assert.equal(mounts(invited,{chat:false}),false)
  assert.equal(mounts(invited.replace('https:', 'http:')),false)
  assert.equal(mounts(invited+':8443'),false)
  assert.equal(mounts(invited+'.example.invalid'),false)
})
