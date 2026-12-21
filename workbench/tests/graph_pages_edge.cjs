// ADR-0035/53. Resolve page two after page one has gone stale.
const assert=require('node:assert/strict')
const check=require('./graph_canvas_edge.cjs')
check(`
import './live/layeredGraph.css'
import {createRoot} from 'react-dom/client'
import {useAbilityMap} from './live/useAbilityMap.ts'
if(!crypto.randomUUID)Object.defineProperty(crypto,'randomUUID',{value:()=>String(Math.random())})
window.calls=0
window.studioNavigation=()=>({
  artifacts:async(_,body)=>{
    const n=++window.calls
    return {valid:()=>n===window.calls,result:{status:'ok',snapshot_id:'kbc-365d668d7e98551589fe43b8',
      catalog_version:'2026.12.6',offset:body.offset,total:2,scanned:1,edges:[{}]}}
  }
})
function Probe(){
  const facts=new Map([['a',{group:{id:'m'},f:{id:'a',kind:'result',sources:[{line:1}]}}]])
  const kb=useAbilityMap({facts},{version:'v',sha:'s',result:'r'})
  return <button onClick={kb.load}>{kb.data?'MIXED':kb.message||'Match'}</button>
}
createRoot(document.getElementById('root')).render(<Probe/>)
`,async page=>{
  await page.getByRole('button',{name:'Match'}).click()
  await page.getByText(/原稿已变化/).waitFor()
  assert.equal(await page.evaluate(()=>window.calls),2)
  assert.equal(await page.getByText('MIXED').count(),0)
  console.log('Edge: discarded mixed-revision pages')
}).catch(e=>{console.error(e);process.exitCode=1})
