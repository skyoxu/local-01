import {test} from 'node:test'
import assert from 'node:assert/strict'
import vm from 'node:vm'
import {transformSync} from 'esbuild'
import {catalogControl,tab} from './artifact-controls.mjs'
import * as artifacts from '../src/live/artifacts.ts'
import {readFileSync} from 'node:fs'
import {needsArtifactTarget, verifyOriginal, guardArtifactCommands, revisionJournal, verifyRevision, withOriginalStatus} from '../src/live/artifacts.ts'

test('file edits require selection while design questions and stage replies still pass through',()=>{
  for(const text of ['更新简报','帮我把简报改一下吧','把简报改一下，谢谢','请把简报更新一下，补充目标玩家','更新 PRD','文件名：新稿.md\n更新 PRD','请把简报的目标玩家改成儿童','把交互设计改为键盘操作','帮我修订游戏简报','修改 brief.md','请把设计稿更新一下','更新文件','Edit the brief','revise DESIGN.md']){
    assert.equal(needsArtifactTarget(text),true,text)
  }
  for(const text of ['c','continue','请问更新 PRD 要注意什么？','介绍简报中刚刚修改的角色','我更新了设计文档。','如何修改简报？','修订简报的流程是什么？','讨论更新简报的方式','请修改第二段','新建一份简报','What would you update in the brief?']){
    assert.equal(needsArtifactTarget(text),false,text)
  }
})

test('the paired catalog bridge rejects delayed results after leaving and reselecting the same project',async()=>{
  const context={}
  vm.runInNewContext(readFileSync('src/live/workspace-request.js','utf8'),context)
  let generation=1, finish
  const api=(route,body)=>new Promise(resolve=>{
    assert.equal(route,'/api/projects/artifacts/list')
    assert.equal(body.project_id,'first')
    assert.equal(body.name,'First')
    finish=resolve
  })
  const bind=()=>context.bindArtifactCatalog(api,()=>({id:'first',name:'First'}),()=>generation,()=> 'workspace')
  const original=bind()
  const request=original('list')
  generation=3
  finish({workspace_id:'workspace',project_id:'first',artifacts:[]})
  await assert.rejects(request,/项目已切换/)
  await assert.rejects(original('list'),/项目已切换/)
  const wrong=bind()('list')
  finish({workspace_id:'other',project_id:'first',artifacts:[]})
  await assert.rejects(wrong,/项目已切换/)
  await assert.rejects(bind()('unknown'),/不支持/)
})

test('original readback verifies bytes, filename, artifact and exact version',async()=>{
  const item={filename:'brief.md',version_id:'a',artifact_id:'b',
    sha256:'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'}
  const detail={...item,markdown:'abc'}
  await verifyOriginal(item,detail)
  for(const field of ['filename','version_id','artifact_id','sha256','markdown']){
    await assert.rejects(verifyOriginal(item,{...detail,[field]:'changed'}))
  }
})

test('Studio and original mode guard both native forms and preserve bound replies',()=>{
  const controls = {}
  function node() {
    return {dataset:{},addEventListener(event,fn){this[event]=fn},removeEventListener(){},
      remove(){},setAttribute(){},before(){},focus(){},append(child){this.child=child}}
  }
  const bar=node()
  let studio=false
  globalThis.document={getElementById:id=>controls[id]??=node(),createElement:node,querySelector:()=>bar,
    body:{classList:{toggle(_,on){studio=on},contains(){return studio}}}}
  try {
    const code=transformSync(readFileSync('src/live/Studio.tsx','utf8'),{loader:'tsx',format:'cjs',jsx:'automatic'}).code
    const modules={id:document.getElementById,guardArtifactCommands,jsx(){},jsxs(){},createRoot:()=>({render(){}})}
    vm.runInNewContext(code,{document,require:()=>modules,module:{},projectChatDiagnostics:{},
      MutationObserver:class{observe(){} disconnect(){}},sessionStorage:{getItem:()=>'off',setItem(){}}})
    for(const active of [false,true,false]){
      assert.equal(studio,active)
      for(const prefix of ['project-chat','project-chat-child']){
        for(const [value,reply,blocked] of [['请把简报改一下',false,true],['更新简报需要哪些信息？',false,false],
            ['修改研究报告中的引用',false,true],['请把简报改一下',true,prefix==='project-chat']]){
          const input=controls[prefix+'-text']
          input.value=value
          input.dataset.checkpointReply=String(reply)
          let prevented=false
          controls[prefix+'-form'].submit({preventDefault(){prevented=true},stopImmediatePropagation(){}})
          assert.equal(prevented,blocked,value)
          assert.equal(input.value,value)
        }
      }
      bar.child.onclick()
    }
  } finally {delete globalThis.document}
})

const bytes='ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'
const target={version_id:'a'.repeat(64),filename:'brief.md',sha256:bytes}
const request={...target,operation_id:crypto.randomUUID(),markdown:'abc',new_filename:'Draft.md'}
const original={...target,artifact_id:'b'.repeat(64),status:'candidate',markdown:'abc'}
const draft={...original,version_id:'c'.repeat(64),parent:target,operation_id:request.operation_id,
  filename:request.new_filename,status:'draft',publication:'manual'}

test('the tab preserves only the scoped pending revision until an exact receipt is checked',async()=>{
  const storage=new Map()
  const session={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value),
    removeItem:key=>storage.delete(key)}
  const journal=()=>revisionJournal('workspace','one',session)
  assert.equal(journal().read(),null)
  const pending={request,artifact_id:original.artifact_id}
  journal().save(pending)
  assert.deepEqual(journal().read(),pending)
  assert.equal(revisionJournal('workspace','two',session).read(),null)
  assert.equal(revisionJournal('other','one',session).read(),null)
  assert.throws(()=>journal().save({...pending,request:{...request,operation_id:crypto.randomUUID()}}))
  assert.throws(()=>journal().clear('different'))
  assert.deepEqual(journal().read(),pending)
  for(const mutation of [{status:'signed'},{operation_id:'other'},{sha256:'bad'},{parent:{...target,filename:'wrong.md'}},
      {filename:'other.md'},{artifact_id:'another'}]){
    await assert.rejects(verifyRevision(pending,{...draft,...mutation}))
  }
  await verifyRevision(pending,draft)
  journal().clear(request.operation_id)
  assert.equal(storage.size,0)
  journal().save(pending)
  const [key,value]=[...storage][0]
  storage.set(key,value.replace('"workspace"','"other"'))
  assert.throws(()=>journal().read())
  storage.set(key,'{}')
  assert.throws(()=>journal().read())
  assert.throws(()=>journal().save(pending))
})

test('newer verified status overrides a stale view without losing the verified text',()=>{
  const newer={...target,artifact_id:original.artifact_id,status:'review'}
  assert.deepEqual(withOriginalStatus(original,[newer]),{...original,status:'review'})
  assert.equal(withOriginalStatus(original,[{...newer,sha256:'changed'}]),null)
  assert.equal(withOriginalStatus(original,[]),null)
})

test('only unverified groups show a recovery step instead of an empty project',async()=>{
  let pending=2
  const api=async()=>({artifacts:[],unverified_count:pending})
  const view=catalogControl('ArtifactCatalog',{},{
    './navigation.ts':{current:()=>({active:'one',workspace:'workspace',artifacts:api})},
    './artifacts.ts':{...artifacts,revisionJournal:()=>({read:()=>null})},
  })
  const refresh=()=>view('button',p=>p['aria-label']==='刷新成果目录').onClick()
  refresh()
  await new Promise(setImmediate)
  assert.match(view('p',p=>p.role==='status').children.join(''),/2 组记录待核对.*刷新目录/)
  assert.equal(view('p',p=>p.children==='还没有已保存的成果。'),undefined)
  pending=0
  refresh()
  await new Promise(setImmediate)
  assert.ok(view('p',p=>p.children==='还没有已保存的成果。'))
})

test('the editor rejects oversize input locally and unlocks only a definite refusal',async()=>{
  const storage=new Map()
  const journal=revisionJournal('workspace','editor',{getItem:key=>storage.get(key)??null,
    setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)})
  const calls=[]
  let failure={status:400,code:'invalid_request'}
  const view=catalogControl('Editor',{item:original,journal,prior:null,reset(){},
    async api(action,body){calls.push(body);throw failure}})
  const modal={open:false,showModal(){this.open=true},close(){this.open=false}}
  view('dialog').ref.current=modal
  async function submit(){
    view('form').onSubmit({preventDefault(){}})
    if(modal.open)view('button',p=>p.children==='确认创建').onClick()
    await new Promise(setImmediate)
  }
  const limit='海'.repeat(21845)+'a'
  view('textarea').onChange({target:{value:limit+'b'}})
  await submit()
  assert.equal(calls.length,0)
  assert.equal(journal.read(),null)
  assert.equal(view('textarea').value,limit+'b')
  assert.equal(view('textarea').disabled,false)
  view('textarea').onChange({target:{value:limit}})
  view('input').onChange({target:{value:'x'.repeat(400000)}})
  await submit()
  assert.equal(calls.length,0)
  assert.equal(journal.read(),null)
  view('input').onChange({target:{value:'Next.md'}})
  await submit()
  assert.equal(calls.length,1)
  assert.equal(journal.read(),null)
  assert.equal(view('textarea').value,limit)
  assert.equal(view('input').value,'Next.md')
  assert.equal(view('input').disabled,false)
  for(const code of ['artifact_unavailable','artifact_changed']){
    failure={status:400,code}
    await submit()
    assert.equal(journal.read(),null)
    assert.equal(view('textarea').value,limit)
    assert.equal(view('textarea').disabled,false)
  }
  const offset=calls.length
  for(failure of [new Error('reply lost'),{status:400,code:'artifact_changed'},{status:500,code:'invalid_request'},{status:401,code:'unauthorized'}]){
    await submit()
    assert.equal(journal.read().request.operation_id,calls[offset].operation_id)
    assert.equal(view('textarea').disabled,true)
  }
  assert.equal(calls.length,offset+4)
  assert.equal(new Set(calls.slice(offset).map(call=>call.operation_id)).size,1)
})

test('a pre-save list arriving after exact readback cannot hide the acknowledged revision',async()=>{
  const stale=Promise.withResolvers()
  let count=0,verified
  const api=async(action,body)=>{
    if(action==='list')return ++count===1?{artifacts:[original],unverified_count:0}:stale.promise
    assert.equal(action,'read')
    return {artifact:body.version_id===draft.version_id?draft:original}
  }
  const view=catalogControl('ArtifactCatalog',{},{
    './navigation.ts':{current:()=>({active:'one',workspace:'workspace',artifacts:api})},
    './artifacts.ts':{...artifacts,revisionJournal:()=>({read:()=>null}),
      async verifyOriginal(item,detail){
        await verifyOriginal(item,detail)
        verified.resolve()
      }},
  })
  const refresh=()=>view('button',p=>p['aria-label']==='刷新成果目录').onClick()
  const tick=()=>new Promise(setImmediate)
  async function read(call){
    verified=Promise.withResolvers()
    call()
    await verified.promise
    await tick()
  }
  refresh()
  await tick()
  await read(()=>view('button',p=>p['data-version']===original.version_id).onClick())
  view('button',p=>p.children==='修订此版本').onClick()
  refresh()
  await read(()=>view('Editor').saved(draft))
  assert.equal(view('article')['data-version'],draft.version_id)
  assert.equal(view('pre').children,draft.markdown)
  stale.resolve({artifacts:[original],unverified_count:0})
  await tick()
  assert.equal(view('pre')?.children,draft.markdown)
  view('button',p=>p.className==='ls-row').onClick()
  assert.ok(view('button',p=>p['data-version']===draft.version_id))
  assert.ok(view('button',p=>p['data-version']===original.version_id))
})

test('starting a revision retires an in-flight detail refresh without unmounting the editor',async()=>{
  const ready=Promise.withResolvers(),late=Promise.withResolvers(),verified=Promise.withResolvers()
  let reads=0
  const api=async action=>{
    if(action==='list')return {artifacts:[original],unverified_count:0}
    return ++reads===1?{artifact:original}:late.promise
  }
  const view=catalogControl('ArtifactCatalog',{},{
    './navigation.ts':{current:()=>({active:'one',workspace:'workspace',artifacts:api})},
    './artifacts.ts':{...artifacts,revisionJournal:()=>({read:()=>null}),
      async verifyOriginal(item,detail){await verifyOriginal(item,detail);(reads===1?ready:verified).resolve()}},
  })
  const refresh=()=>view('button',p=>p['aria-label']==='刷新成果目录').onClick()
  const tick=()=>new Promise(setImmediate)
  refresh()
  await tick()
  view('button',p=>p['data-version']===original.version_id).onClick()
  await ready.promise
  await tick()
  refresh()
  assert.equal(reads,2)
  view('button',p=>p.children==='修订此版本').onClick()
  const editor=view('Editor')
  assert.ok(editor)
  late.resolve({artifact:original})
  await verified.promise
  await tick()
  assert.equal(view('Editor')?.item,editor.item)
  assert.equal(view('pre'),undefined)
})

test('legacy validation preselects the saved original and never runs a task or changes a prompt',async()=>{
  const calls=[]
  const mode={value:'draft',dispatchEvent:e=>calls.push(e.type),focus(){},scrollIntoView(){}}
  const context={Event,document:{getElementById:id=>id==='gds-mode'?mode:{value:'source-id'}}}
  vm.runInNewContext(readFileSync('src/live/workspace-request.js','utf8'),context)
  const current={id:'project',name:'Project',design_inputs:[{id:'source-id',revision:4,kind:'intake'}]}
  const controls={panels:{reveal:name=>name==='workflow'},execution:{
    async openWorkflow(...args){calls.push(args);return true},
  }}
  const catalog=context.bindArtifactCatalog(()=>assert.fail('Unexpected dispatch'),()=>current,()=>1,()=>'space',controls)
  const selected={design_id:'source-id',project_id:'project',base_revision:4,validation_sha256:'a'.repeat(64)}
  await assert.rejects(catalog('prepareValidation',{...selected,validation_sha256:undefined}),/未能锁定/)
  await assert.rejects(catalog('prepareValidation',{...selected,base_revision:5}),/未能锁定/)
  await assert.rejects(catalog('prepareValidation',{...selected,project_id:'other'}),/未能锁定/)
  await catalog('prepareValidation',selected)
  assert.deepEqual(calls,[['gds-gdd','','source-id',selected.validation_sha256],'change'])
  assert.equal(mode.value,'validate')
})

test('a legacy preview checks both its raw bytes and its decoded Unicode text',async()=>{
  const raw=Buffer.from([0xff,0xfe,97,0,98,0,99,0])
  const digest=Buffer.from(await crypto.subtle.digest('SHA-256',raw)).toString('hex')
  const item={...original,publication:'original',encoding:'utf-16-le',sha256:digest,design_id:'source'}
  const detail={...item,text_sha256:bytes,original_base64:raw.toString('base64')}
  await verifyOriginal(item,detail)
  for(const mutation of [{markdown:'other'},{original_base64:'YWJj'},{encoding:'utf-8'},{design_id:'other'},
                         {original_base64:undefined},{publication:'manual'},{text_sha256:digest}]){
    await assert.rejects(verifyOriginal(item,{...detail,...mutation}))
  }
})

test('reuse verifies the target, the source and the exact acknowledged operation',()=>{
  const request={target:artifacts.ref(draft),source:artifacts.ref(original),verified:true,operation_id:crypto.randomUUID()}
  const receipt={...request,relation_id:'e'.repeat(64),verified_utc:'2026-12-13T00:00:00+00:00'}
  artifacts.verifyReuse(request,receipt)
  for(const mutation of [{target:receipt.source},{source:receipt.target},{operation_id:crypto.randomUUID()},
    {source:{...receipt.source,filename:'Renamed.md'}},{relation_id:'none'},{verified_utc:'none'}]){
    assert.throws(()=>artifacts.verifyReuse(request,{...receipt,...mutation}))
  }
})

test('the Studio reuse control needs an explicit check and replays only the original lost receipt',async()=>{
  const item={...draft,lineage:{members:[],sources:[],choices:[original.version_id],can_reuse:true,reuses:[]}}
  const actions=[],operations=[]
  let receipt,ack
  const api=async(action,body)=>{
    actions.push(action)
    if(action==='read')return {artifact:body.version_id===original.version_id?original:
      {...item,lineage:{...item.lineage,reuses:[receipt],choices:[]}}}
    assert.equal(action,'reuse')
    operations.push(body)
    if(!receipt){
      receipt={...body,relation_id:'d'.repeat(64),verified_utc:'2026-12-13T00:00:00+00:00'}
      throw new Error('Lost response')
    }
    return {receipt}
  }
  const journal=artifacts.reuseJournal('space','one',item.version_id,tab())
  const view=catalogControl('ArtifactLineage',{item,api,journal,items:[item,original],linked:next=>{ack=next}})
  const action=text=>view('button',p=>p.children===text)
  async function until(condition){
    const end=Date.now()+4000
    while(!condition()){
      assert.ok(Date.now()<end,'The expected control state was not reached')
      await new Promise(setImmediate)
    }
  }
  async function choose(){
    view('select').onChange({target:{value:original.version_id}})
    await until(()=>view('pre'))
    assert.equal(view('pre').children,'abc')
    assert.ok(action('确认复用').disabled)
  }
  await choose()
  action('确认复用').onClick()
  action('取消预览').onClick()
  assert.equal(view('pre'),undefined)
  assert.deepEqual(actions,['read'])
  await choose()
  view('input').onChange({target:{checked:true}})
  assert.equal(action('确认复用').disabled,false)
  action('确认复用').onClick()
  await until(()=>action('核对原操作'))
  assert.equal(view('input').disabled,true)
  assert.equal(view('select').disabled,true)
  action('核对原操作').onClick()
  await until(()=>ack)
  assert.deepEqual(actions,['read','read','reuse','reuse','read'])
  assert.deepEqual(operations[0],operations[1])
  assert.deepEqual(operations[0].source,artifacts.ref(original))
  assert.deepEqual(operations[0].target,artifacts.ref(draft))
  assert.equal(operations[0].verified,true)
  assert.equal(ack.lineage.reuses[0],receipt)
})

test('refresh reconciles only the exact pending reuse, even after its source leaves the picker',async()=>{
  const tick=()=>new Promise(setImmediate)
  for(const leave of [true,false]){
    const ready=Promise.withResolvers(),sent=[]
    const lineage={members:[],sources:[],choices:[original.version_id],can_reuse:true,reuses:[]}
    const journal=artifacts.reuseJournal('space','one',draft.version_id,tab())
    const props={item:{...draft,lineage},items:[draft,original],journal,api:async(action,body)=>{
      if(action==='read')return {artifact:original}
      sent.push(body)
      throw sent.length===1?new Error('Lost response'):{status:409}
    }}
    const view=catalogControl('ArtifactLineage',props,{'./artifacts.ts':{...artifacts,
      async verifyOriginal(...args){await verifyOriginal(...args);ready.resolve()}}})
    const action=text=>view('button',p=>p.children===text)
    view('select').onChange({target:{value:original.version_id}})
    await ready.promise
    await tick()
    view('input').onChange({target:{checked:true}})
    action('确认复用').onClick()
    await tick()
    const receipt={...sent[0],relation_id:'d'.repeat(64),verified_utc:'2026-12-13T00:00:00Z'}
    for(const wrong of [{operation_id:'other'},{target:receipt.source},{source:receipt.target},{relation_id:'bad'}]){
      props.item={...draft,lineage:{...lineage,choices:[],reuses:[{...receipt,...wrong}]}}
      assert.ok(action('核对原操作'))
      assert.equal(view('select').disabled,true)
    }
    action('核对原操作').onClick()
    await tick()
    assert.deepEqual(sent,[sent[0],sent[0]])
    if(leave)action('离开核对').onClick()
    else props.item={...draft,lineage:{...lineage,choices:[],reuses:[receipt]}}
    view('select')
    assert.equal(view('select').disabled,false)
    assert.equal(action('核对原操作'),undefined)
    assert.equal(view('p',p=>p.role==='alert'),undefined)
    assert.equal(sent.length,2)
  }
})
