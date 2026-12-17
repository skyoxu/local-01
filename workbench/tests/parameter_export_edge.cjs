// AD-8/10, ADR-0032. Read back actual downloads from an isolated Edge profile.
const assert=require('node:assert/strict')
const check=require('./graph_canvas_edge.cjs')
const {spawnSync}=require('node:child_process')
check(`
  import {createRoot} from 'react-dom/client'
  import {MechanicsTable} from './live/MechanicsTable.tsx'
  const common={kind:'constraint',id:'cap',status:'explicit',quantity_id:'capacity',sources:[],depends_on:[],evidence_status:'discarded'}
  const report={result_id:'r',quantities:[{id:'capacity',label:'archived_capacity'},{id:'energy',label:'energy_cost'}],mechanisms:[{id:'loot',title:'loot',
    facts:[common,{...common,id:'feedback',kind:'feedback',depends_on:['cap'],evidence_status:'needs_review'},
      {...common,id:'current',kind:'trigger',quantity_id:'energy',sources:[{name:'gdd.md',line:3,excerpt:'ok'}],evidence_status:'verified'},
      {...common,id:'old',kind:'scope',quantity_id:'energy',evidence_status:'withdrawn'}]}]}
  createRoot(document.getElementById('root')).render(<MechanicsTable report={report} source={{filename:'gdd.md',version:'v',hash:'s'}}/>)
`,async page=>{
  assert.doesNotMatch(await page.locator('table').innerText(),/archived_capacity/)
  const live=[['energy','energy_cost','current']]
  for(const [filter,name,expected] of [['',/全部下载/,live],['',/下载当前筛选结果/,live],
    ['待复核',/下载当前筛选结果/,[]],['待复核',/全部下载/,live]]){
    await page.getByLabel('筛选明细状态').selectOption(filter)
    await page.getByText('下载 Excel').click()
    const file=page.waitForEvent('download')
    await page.getByRole('button',{name}).click()
    const p=await (await file).path()
    const result=spawnSync('./runtime/venv/Scripts/python.exe',['-B','-X','utf8','-c',`from zipfile import ZipFile
import sys,json,xml.etree.ElementTree as ET
with ZipFile(sys.argv[1]) as z:
 r=ET.fromstring(z.read("xl/worksheets/sheet2.xml"))
 print(json.dumps([["".join(c.itertext()) for c in row] for row in r.findall(".//{*}row")][1:]))`,p],{encoding:'utf8'})
    assert.equal(result.status,0,result.stderr)
    assert.deepEqual(JSON.parse(result.stdout),expected)
  }
  console.log('Edge: four workbook checks passed for active, discarded, withdrawn and pending rows')
}).catch(e=>{console.error(e);process.exitCode=1})
