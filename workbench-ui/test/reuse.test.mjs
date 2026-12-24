// AD-6, ADR-0031, ADR-0035. Reopening one version must not initiate a write.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {tab,catalogControl} from './artifact-controls.mjs'
import * as artifacts from '../src/live/artifacts.ts'

const bytes='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
const source={version_id:'1'.repeat(64),artifact_id:'a'.repeat(64),filename:'brief.md',sha256:bytes,
  markdown:'abc',native_name:'brief.md',project_id:'one'}
const target={...source,version_id:'2'.repeat(64),artifact_id:'b'.repeat(64),native_name:'gdd.md',filename:'gdd.md'}
const lineage={members:[],sources:[],choices:[source.version_id],can_reuse:true,reuses:[]}
const request=()=>({operation_id:crypto.randomUUID(),target:artifacts.ref(target),source:artifacts.ref(source),verified:true})
const receipt=body=>({...body,relation_id:'d'.repeat(64),verified_utc:'2026-12-13T00:00:00Z'})
const tick=()=>new Promise(setImmediate)
const journal=(store,workspace='space',project='one',version=target.version_id)=>
  artifacts.reuseJournal(workspace,project,version,store)

test('reuse keeps exact operation and version references without saving text, credentials or unrelated fields',()=>{
  const store=tab(), first=request()
  journal(store).save({...first,source:{...source,markdown:'private material'},target,credential:'sensitive'})
  assert.deepEqual(journal(store).read(),first)
  const [[key,raw]]=[...store.entries]
  assert.doesNotMatch(raw,/markdown|credential|private material|sensitive/)
  for(const [isolated,version] of [[journal(store,'else'),target.version_id],[journal(store,'space','other'),target.version_id],
    [journal(store,'space','one',source.version_id),source.version_id]]){
    assert.equal(isolated.read(),null)
    isolated.save(version===target.version_id?request():{...request(),source:first.target,target:first.source})
    const otherKey=[...store.entries.keys()].at(-1)
    store.entries.set(otherKey,raw)
    assert.throws(()=>isolated.read())
    store.entries.delete(otherKey)
  }
  assert.throws(()=>journal(store).save(request()))
  assert.throws(()=>journal(store).clear({...first,source:first.target}))
  assert.throws(()=>journal(store).clear(request()))
  assert.deepEqual(journal(store).read(),first)
  for(const bad of ['{}','broken',raw.replace(first.operation_id,'bad'),raw.replace(source.sha256,'none')]){
    store.entries.set(key,bad)
    assert.throws(()=>journal(store).read())
    assert.throws(()=>journal(store).save(first))
    assert.equal(store.getItem(key),bad)
  }
  store.entries.set(key,raw)
  journal(store).clear(first)
  assert.equal(store.entries.size,0)
})

// ADR-0055. Working files are read-only in the old catalog. Other publications still support its editor.
for(const file of ['brief.md','gdd.md','domain-research.md'])test('refresh catalog without replacing a working file or interrupting an edit: '+file,async()=>{
  const working=file!=='domain-research.md'
  const target={...source,version_id:'2'.repeat(64),artifact_id:'b'.repeat(64),native_name:file,filename:file}
  const events=new EventTarget(),props={thread:'first'},calls=[],saved=receipt(request())
  let reuses=[],verified
  const api=async(action,body)=>{
    calls.push(action)
    if(action==='list')return {artifacts:[target,source],unverified_count:0}
    assert.equal(action,'read')
    assert.equal(body.version_id,target.version_id)
    return {artifact:{...target,lineage:{...lineage,reuses}}}
  }
  const view=catalogControl('ArtifactCatalog',props,{
    './navigation.ts':{current:()=>({active:'one',workspace:'space',artifacts:api})},
    './ArtifactLineage.tsx':{ArtifactLineage(){}},
    './artifacts.ts':{...artifacts,revisionJournal:()=>({read:()=>null}),
      async verifyOriginal(...args){await artifacts.verifyOriginal(...args);verified.resolve()}},
  },events)
  const notify=()=>events.dispatchEvent(new Event('local01-artifacts'))
  async function read(run,expected){
    verified=Promise.withResolvers()
    run()
    assert.deepEqual(calls.splice(0),expected)
    await verified.promise
    await tick()
    if(working){
      assert.equal(view('ArtifactLineage'),undefined)
      assert.equal(view('button',p=>p.children==='修订此版本'),undefined)
      assert.equal(view('pre',p=>p['aria-label']==='版本原文').children,target.markdown)
      assert.ok(view('button',p=>p.children==='下载此版本'))
    }else assert.deepEqual(view('ArtifactLineage').item.lineage.reuses,reuses)
  }
  view('section')
  await tick()
  await read(()=>view('button',p=>p['data-version']===target.version_id).onClick(),['list','read'])
  reuses=[saved]
  await read(notify,['list','read'])
  reuses=[]
  props.thread='second'
  await read(()=>view('section'),['list','read'])
  if(working){
    assert.deepEqual(calls,[])
    return
  }
  view('button',p=>p.children==='修订此版本').onClick()
  const editor=view('Editor')
  reuses=[saved]
  notify()
  props.thread='third'
  assert.equal(view('Editor').item,editor.item)
  await tick()
  assert.equal(view('Editor').item,editor.item)
  assert.deepEqual(calls.splice(0),['list','list'])
  await read(()=>editor.cancel(),['read'])
})

function mount(store,rows,api){
  const item={...target,lineage:{...lineage,reuses:rows,choices:rows.length?[]:lineage.choices}}
  const ready=Promise.withResolvers()
  const view=catalogControl('ArtifactLineage',{item,items:[item,source],journal:journal(store),api,linked(){}},
    {'./artifacts.ts':{...artifacts,async verifyOriginal(...args){await artifacts.verifyOriginal(...args);ready.resolve()}}})
  return {view,button:label=>view('button',p=>p.children===label),async submit(){
    view('select').onChange({target:{value:source.version_id}})
    await ready.promise
    await tick()
    view('input').onChange({target:{checked:true}})
    view('button',p=>p.children==='确认复用').onClick()
    await tick()
  }}
}

test('record the operation before dispatch and confirm the exact saved relation after remount without a write',async()=>{
  const store=tab(), writes=[]
  const api=async(action,body)=>{
    if(action==='read')return {artifact:source}
    writes.push(body)
    assert.equal(journal(store).read().operation_id,body.operation_id)
    throw new Error('response interrupted')
  }
  const page=mount(store,[],api)
  await page.submit()
  assert.equal(writes.length,1)
  const first=journal(store).read()
  assert.equal(first.operation_id,writes[0].operation_id)
  assert.deepEqual(first.target,artifacts.ref(target))
  const saved=receipt(first)
  for(const invalid of [{operation_id:'wrong'},{target:first.source},{source:first.target},{relation_id:'bad'}]){
    const reopened=mount(store,[{...saved,...invalid}],api)
    assert.ok(reopened.button('核对原操作'))
    assert.equal(writes.length,1)
    assert.deepEqual(journal(store).read(),first)
  }
  const checked=mount(store,[saved],api)
  checked.view('select')
  assert.equal(checked.button('核对原操作'),undefined)
  assert.equal(checked.view('select').disabled,false)
  assert.match(checked.view('p',p=>p.role==='status').children,/已核对原操作/)
  assert.equal(journal(store).read(),null)
  assert.equal(writes.length,1)
})

test('an unresolved operation can be checked manually or left after remount',async()=>{
  const first=request(),store=tab(),writes=[]
  journal(store).save(first)
  const page=mount(store,[],async(action,body)=>{
    if(action==='read')return {artifact:{...target,lineage}}
    writes.push(body)
    throw new Error('unavailable')
  })
  page.view('select')
  await tick()
  assert.equal(writes.length,0)
  assert.equal(page.view('select').disabled,true)
  page.button('核对原操作').onClick()
  await tick()
  assert.deepEqual(writes,[first])
  page.button('离开核对').onClick()
  assert.equal(journal(store).read(),null)
  assert.equal(page.view('select').disabled,false)
  assert.equal(writes.length,1)
})

test('a storage failure blocks dispatch and a definite rejection clears only the matching operation',async()=>{
  const store=tab(),writes=[]
  const api=async(action,body)=>{
    if(action==='read')return {artifact:source}
    writes.push(body)
    throw {status:409,code:'artifact_already_linked'}
  }
  const denied=mount({...store,setItem(){throw new Error('storage denied')}},[],api)
  await denied.submit()
  assert.equal(writes.length,0)
  assert.ok(denied.view('p',p=>p.role==='alert'))
  const rejected=mount(store,[],api)
  await rejected.submit()
  assert.equal(writes.length,1)
  assert.equal(journal(store).read(),null)
  assert.equal(rejected.view('select').disabled,false)
})

test('a missing revision parent permits text recovery and explicit local exit without a write',async()=>{
  const store=tab(),journal=artifacts.revisionJournal('space','one',store),calls=[]
  const operation_id=crypto.randomUUID()
  journal.save({artifact_id:target.artifact_id,request:{operation_id,filename:target.filename,
    version_id:target.version_id,sha256:target.sha256,markdown:'Keep this exact text'}})
  const api=async action=>{calls.push(action);return {artifacts:[],unverified_count:1}}
  const view=catalogControl('ArtifactCatalog',{thread:'main'},{
    './navigation.ts':{current:()=>({active:'one',workspace:'space',artifacts:api})},
    './artifacts.ts':{...artifacts,revisionJournal:()=>journal},
  },new EventTarget())
  const leave=()=>view('button',p=>p.children==='退出本次核对')
  view('section')
  await tick()
  assert.equal(view('textarea').value,'Keep this exact text')
  assert.equal(leave().disabled,true)
  leave().onClick()
  assert.equal(journal.read().request.operation_id,operation_id)
  view('input',p=>p.type==='checkbox').onChange({target:{checked:true}})
  assert.equal(leave().disabled,false)
  leave().onClick()
  assert.equal(journal.read(),null)
  assert.deepEqual(calls,['list'])
})
