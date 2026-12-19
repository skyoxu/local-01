// ADR-0035/0053. Only the exact selection and its read receipt can enter the editor.
import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

const bridge=readFileSync('src/live/workspace-request.js','utf8')
const focus={fact:'collect',group:'reward',line:4,kind:'result',version_id:'v',sha256:'s',result_id:'r'}
const fields={action:'review',focus,request_id:'one'}
function setup(){
  const context={}
  vm.runInNewContext(bridge,context)
  let finish
  const project={name:'Tide',id:'p',revision:3}, selection={epoch:2,owner:'w'}
  const api=(route,data,options)=>new Promise(resolve=>{
    assert.equal(route,'/api/kb/review')
    assert.equal(data.name,project.name)
    assert.equal(data.project_id,project.id)
    assert.equal(data.revision,3)
    assert.equal(data.action,'review')
    assert.equal('operation_id' in data,false)
    assert.deepEqual(data.focus,focus)
    finish=(overrides={})=>resolve({...data,workspace_id:'w',result:{status:'not_configured'},...overrides})
  })
  const read=context.bindArtifactCatalog(api,()=>({...project}),()=>selection.epoch,()=>selection.owner)
  return {project,selection,read,reply:arg=>finish(arg)}
}

test('KB reads use the active project and do not queue a write or retry',async()=>{
  const {read,reply}=setup()
  const p=read('kb',{...fields,project_id:'other',revision:-1,name:'Other'})
  reply()
  assert.equal((await p).result.status,'not_configured')
})
test('KB reads reject returned identities unrelated to this exact line and read',async()=>{
  const altered=Object.keys(focus).map(k=>({focus:{...focus,[k]:null}}))
  for(const change of [...altered,{workspace_id:'other'},{name:'x'},{key:'k'},{text:'x'},{project_id:'x'},{revision:4},{request_id:'other'},{action:'visual'}]){
    const {read,reply}=setup()
    const p=read('kb',fields)
    reply(change)
    await assert.rejects(p)
  }
})
test('KB results expire after reselection, project update, workspace change or cancel',async()=>{
  for(const kind of ['revision','epoch','owner','abort']){
    const {read,reply,project,selection}=setup()
    const stop=new AbortController()
    const p=read('kb',fields,{signal:stop.signal})
    if(kind==='revision')project.revision++
    else if(kind==='abort')stop.abort()
    else selection[kind]++
    reply()
    await assert.rejects(p)
  }
})
