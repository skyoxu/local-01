// AD-8/10, ADR-0032. Read back actual downloads from an isolated Edge profile.
const assert=require('node:assert/strict')
const check=require('./graph_canvas_edge.cjs')
const {spawnSync}=require('node:child_process')
check(`
  import {createRoot} from 'react-dom/client'
  import {MechanicsTable} from './live/MechanicsTable.tsx'
  const common={kind:'constraint',id:'cap',status:'explicit',quantity_id:'capacity',sources:[],depends_on:[],evidence_status:'discarded'}
  const active={...common,quantity_id:'energy',evidence_status:'verified'}
  const report={result_id:'r',quantities:[{id:'capacity',label:'archived_capacity'},{id:'energy',label:'energy_cost'}],mechanisms:[{id:'loot',title:'loot',
    facts:[common,{...common,id:'feedback',kind:'feedback',depends_on:['cap'],evidence_status:'needs_review'},
      {...common,id:'current',kind:'trigger',quantity_id:'energy',sources:[{name:'gdd.md',line:3,excerpt:'ok'}],evidence_status:'verified'},
      {...active,id:'cost'},
      {...active,id:'direct',kind:'result',depends_on:['cost']},
      {...active,id:'mixed',kind:'feedback',depends_on:['current']},
      {...common,id:'old',kind:'scope',quantity_id:'energy',evidence_status:'withdrawn'}]}]}
  createRoot(document.getElementById('root')).render(<MechanicsTable report={report} source={{filename:'gdd.md',version:'v',hash:'s'}}/>)
`,async page=>{
  assert.doesNotMatch(await page.locator('table').innerText(),/archived_capacity/)
  const live=[['energy','energy_cost','current\ncost\ndirect\nmixed']]
  const labels={current:'cost · 参数依赖',cost:'',direct:'cost',mixed:'current\ncost · 参数依赖'}
  for(const [id,label] of Object.entries(labels))
    assert.equal(await page.locator('tr[data-fact="'+id+'"] td:nth-child(7)').innerText(),label)
  for(const [filter,name,expected] of [['',/全部下载/,live],['',/下载当前筛选结果/,live],
    ['原文',/下载当前筛选结果/,live],['待复核',/下载当前筛选结果/,[]],['待复核',/全部下载/,live]]){
    await page.getByLabel('筛选明细状态').selectOption(filter)
    await page.getByText('下载 Excel').click()
    const file=page.waitForEvent('download')
    await page.getByRole('button',{name}).click()
    const p=await (await file).path()
    const result=spawnSync('./runtime/venv/Scripts/python.exe',['-B','-X','utf8','-c',`from zipfile import ZipFile
import sys,json,xml.etree.ElementTree as ET
with ZipFile(sys.argv[1]) as z:
 def rows(index):
  r=ET.fromstring(z.read(f"xl/worksheets/sheet{index}.xml"))
  return [["".join(c.itertext()) for c in row] for row in r.findall(".//{*}row")][1:]
 details=rows(1)
 assert all(len(row)==8 for row in details)
 print(json.dumps([rows(2),{row[2]:row[6] for row in details}]))`,p],{encoding:'utf8'})
    assert.equal(result.status,0,result.stderr)
    const [parameters,dependencies]=JSON.parse(result.stdout)
    assert.deepEqual(parameters,expected)
    for(const [id,label] of Object.entries(labels))
      assert.equal(dependencies[id],expected.length?label:undefined,id)
    if(filter==='原文')assert.equal(dependencies.feedback,undefined)
  }
  console.log('Edge: five workbook checks passed for parameter visibility and dependency labels')
}).catch(e=>{console.error(e);process.exitCode=1})
