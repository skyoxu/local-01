// ADR-0055. Creation references exact heads, never title, history, chat or a project-wide fallback.
import {test} from 'node:test'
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
