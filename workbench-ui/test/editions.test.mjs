// ADR-0055. Creation references exact heads, never title, history, chat or a project-wide fallback.
import {test} from 'node:test'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import assert from 'node:assert/strict'
import {copySource,documents,editionLabel} from '../src/live/editions.ts'

const history=Array.from({length:14},(_,i)=>'saved-'+i)
const version={thread_id:'A',title:'Same',sequence:7,gdd:'G',brief:'B',gdd_history:history,brief_history:[]}
const second={...version,thread_id:'C',sequence:8,gdd:null,brief:'B2',gdd_history:[]}
const directory={versions:[version,second],artifacts:['G','B','B2',...history].map(version_id=>({version_id}))}
test('copy only requested exact references, including a brief-only and empty option',()=>{
  assert.deepEqual(copySource(version),{thread_id:'A',gdd:'G',brief:'B'})
  assert.deepEqual(copySource(second),{thread_id:'C',gdd:null,brief:'B2'})
  assert.equal(copySource(),null)
  assert.notEqual(editionLabel(version),editionLabel(second))
})
test('same-titled owners do not share heads, history or brief locks',()=>{
  assert.equal(documents(directory,'A','brief').locked,true)
  assert.equal(documents(directory,'C','brief').locked,false)
  assert.equal(documents(directory,'C','brief').head.version_id,'B2')
  assert.equal(documents(directory,'C','gdd'),undefined)
  assert.equal(documents(directory,'unknown','brief'),undefined)
  assert.equal(documents({...directory,artifacts:[]},'A','gdd'),undefined)
  assert.deepEqual(documents(directory,'A','gdd').history.map(a=>a.version_id),history.slice(0,10))
})

test('manual edition heads keep the full original and copied source poll usable',()=>{
  const scope={}
  runInNewContext(readFileSync(new URL('../../workbench/web/gds.js',import.meta.url),'utf8'),scope)
  const original={id:'a',kind:'generated',filename:'gdd.md',revision:3,task_id:'task',thread_id:'A'}
  const copied={...original,id:'b',task_id:null,thread_id:'C'}
  const input={id:'project',revision:4,design_inputs_complete:true,design_inputs:[original,copied]}
  const design_inputs=scope.mergeDesignInputs(null,input)
  assert.deepEqual(Array.from(design_inputs),input.design_inputs)
  runInNewContext(readFileSync(new URL('../../workbench/web/mechanics.js',import.meta.url),'utf8'),scope)
  const document={createElement:()=>({dataset:{}})}
  assert.equal(scope.gddChoiceOption(document,copied).textContent,'v3 · gdd.md')
  for(const invalid of [{thread_id:null},{thread_id:''},{task_id:42},{task_id:undefined}]){
    assert.equal(scope.mergeDesignInputs({...input,design_inputs},
      {...input,design_inputs:[original,{...copied,...invalid}]}),design_inputs)
  }
})

test('delivery captures the displayed thread and discards stale results after navigation',async()=>{
  const scope={}
  runInNewContext(readFileSync(new URL('../src/live/workspace-request.js',import.meta.url),'utf8'),scope)
  const calls=[]
  let thread='A'
  const api=async (path,body)=>{
    calls.push([path,body])
    return {workspace_id:'workspace',project_id:'project'}
  }
  api.gddThread=()=>thread
  const bind=()=>scope.bindArtifactCatalog(api,()=>({id:'project',name:'Harbor'}),()=>1,()=>'workspace')
  const open=bind()
  await open('tree',{thread_id:'C'})
  assert.equal(calls.at(-1)[1].thread_id,'A')
  await open('list')
  assert.equal('thread_id' in calls.at(-1)[1],false)
  await assert.rejects(open('select'))
  const previous=open('tree')
  thread='C'
  await assert.rejects(previous)
  await assert.rejects(open('preflight'))
  assert.equal(calls.length,3)
  await bind()('preflight')
  assert.equal(calls.at(-1)[1].thread_id,'C')
  thread=null
  await bind()('tree')
  assert.equal(calls.at(-1)[1].thread_id,null)
})

test('recheck needs consent and matching live source, never an earlier saved job',async()=>{
  for(const mode of ['cancel','switch','edit','confirm']){
    let prompts=0,submitted=0,current=true
    const draft={source_id:'s',version_id:'v',sha256:'hash'}
    const state={project:{id:'project'},guideSource:'s',guideInputs:{drafts:[draft]}}
    const panel={confirmMechanics:async()=>{prompts++;return mode!=='cancel'},selectSource:id=>id==='s'}
    const document={getElementById:id=>id==='rule-checks'?panel:{requestSubmit:()=>submitted++}}
    const scope={setTimeout(resolve){
      if(mode==='switch')current=false
      if(mode==='edit')state.guideInputs.drafts=[{...draft,version_id:'changed'}]
      panel.evidence={project_id:'project',source_status:'current',source:{id:'s',sha256:'hash'}}
      resolve()
    }}
    runInNewContext(readFileSync(new URL('../../workbench/web/research-resume.js',import.meta.url),'utf8'),scope)
    const click=()=>scope.recheckDraft(document,state,()=>current,()=>{})
    await Promise.all([click(),click()])
    assert.equal(prompts,1)
    assert.equal(submitted,mode==='confirm'?1:0)
  }
})
