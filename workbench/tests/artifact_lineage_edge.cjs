// AD-6, ADR-0031, ADR-0035. New isolated Edge profile paired to the fixture only.
const assert = require('node:assert/strict')
const {createHash} = require('node:crypto')
const {readFileSync} = require('node:fs')
const {chromium} = require('../../logs/local01/tooling/browser-test/node_modules/playwright-core')
const {bootstrap,versions,text,workspace,draft} = JSON.parse(readFileSync(0,'utf8'))
const digest = data => createHash('sha256').update(data).digest('hex')

async function run(){
  const browser = await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true})
  const errors = [], sends = [], counts = {reuse:0,revise:0,intake:0,'gds-adapter':0,send:0,resume:0}
  let stage = 'pair', page
  try{
    page=await browser.newPage({viewport:{width:1440,height:960}})
    page.setDefaultTimeout(10000)
    page.on('pageerror',e=>errors.push(e.message))
    page.on('request',request=>{
      const action=new URL(request.url()).pathname.split('/').pop()
      if(Object.hasOwn(counts,action))counts[action]++
      if(action==='reuse')sends.push(request.postDataJSON())
    })
    const at=selector=>page.locator(selector)
    const button=name=>page.getByRole('button',{name,exact:true})
    const list=at('.ls-artifacts')
    const entries=list.locator('button.ls-artifact')
    const preview=list.locator('pre[aria-label="版本原文"]')
    const source=list.locator('pre[aria-label="来源预览"]')
    const relationships=list.locator('[data-relation]')
    const A=versions['Design A'],B=versions['Design B'],brief=versions.Brief
    const raw=Buffer.from('\ufeff'+text,'utf16le')
    const article=id=>list.locator('article[data-version="'+id+'"]')
    const entry=id=>list.locator('button.ls-artifact[data-version="'+id+'"]')
    async function chooseProject(name){
      await at('.ls-folder button[title="'+name+'"]').click()
      await at('.ls-folder[aria-current="true"] button[title="'+name+'"]').waitFor()
    }
    async function thread(name){
      await at('#project-chat-threads:enabled').waitFor({state:'attached'})
      await at('.ls-inside button[title="'+name+'"]').click()
      await at('.ls-inside [aria-current="true"] button[title="'+name+'"]').waitFor()
      await at('#project-chat-timeline').getByText(name,{exact:true}).waitFor()
    }
    async function summary(){
      await at('#project-chat-threads:enabled').waitFor({state:'attached'})
      await page.waitForFunction(()=>document.getElementById('project-chat').dataset.right!=='summary' ||
        document.querySelector('.ls-artifacts'))
      if(!await list.isVisible())await button('对话摘要').click()
      await list.waitFor()
    }
    async function open(version){
      await summary()
      await entry(version).click()
      await article(version).waitFor()
      await preview.waitFor()
      return preview.textContent()
    }
    async function back(){
      await button('全部版本').click()
      await entries.first().waitFor()
    }
    async function link(target,material,body,lost=''){
      const count=counts.reuse
      await open(target)
      const picker=list.getByLabel('核对其他来源')
      await picker.selectOption(material)
      await source.waitFor()
      assert.equal(await source.textContent(),body)
      assert.ok(await button('确认复用').isDisabled())
      await button('取消预览').click()
      assert.equal(await source.count(),0)
      assert.equal(counts.reuse,count)
      await picker.selectOption(material)
      await source.waitFor()
      await list.getByRole('checkbox').check()
      if(lost){
        await page.route('**/api/projects/artifacts/reuse',async route=>{
          try{
            const res=await route.fetch()
            assert.equal(res.status(),200)
          } catch(e){errors.push(e.message)}
          finally{await route.abort('failed')}
        },{times:1})
      }
      await button('确认复用').click()
      if(lost){
        await list.getByText(/尚未核实复用回执/).waitFor()
        await button('核对原操作').waitFor()
        assert.ok(await picker.isDisabled())
        if(lost==='refresh'||lost==='reload'){
          const sent=sends.at(-1)
          const journalScope=await page.evaluate(()=>studioNavigation().journalWorkspace)
          assert.ok(journalScope.startsWith(workspace+'.'))
          const key='local01.artifact.reuse.'+JSON.stringify([journalScope,sent.project_id,target])
          const journal=()=>page.evaluate(k=>JSON.parse(sessionStorage.getItem(k)),key)
          if(lost==='reload'){
            const pending={workspace:journalScope,project:sent.project_id,operation_id:sent.operation_id,
              target:sent.target,source:sent.source}
            assert.deepEqual(await journal(),pending)
            await list.getByText(/待核对原操作/).getByRole("button",{name:"操作编号"}).click()
            assert.ok((await list.getByText(/待核对原操作/).innerText()).includes(sent.operation_id))
            assert.equal(counts.reuse,count+1)
            await page.reload()
            await at('.ls-folder[aria-current="true"] button[title="Harbor"][aria-expanded="true"]').waitFor()
            assert.deepEqual(await journal(),pending)
            await open(A)
            assert.equal(await button('核对原操作').count(),0)
            assert.ok(!(await article(A).innerText()).includes(sent.operation_id))
            assert.deepEqual(await journal(),pending)
            await back()
            await open(target)
          }else {
            await button('刷新成果目录').click()
            await button('确认刷新').click()
          }
          await list.getByText(/已核对原操作，复用记录已保存/).waitFor()
          assert.equal(await journal(),null)
          assert.ok(await picker.isEnabled())
          assert.equal(await picker.locator('option[value="'+material+'"]').count(),0)
          assert.equal(await button('核对原操作').count(),0)
          assert.equal(await list.getByText(/尚未核实复用回执/).count(),0)
          assert.equal(await source.count(),0)
        }else await button('核对原操作').click()
      }
      if(!lost||lost==='replay')await list.getByText(/已追加复用记录/).waitFor()
      assert.equal(counts.reuse,count+(lost==='replay'?2:1))
      if(lost==='replay')assert.deepEqual(sends.at(-1),sends.at(-2))
      const sent=sends.at(-1)
      assert.equal(sent.target.version_id,target)
      assert.equal(sent.source.version_id,material)
      assert.equal(sent.verified,true)
      const row=list.locator('[data-relation][data-source="'+material+'"]')
      assert.equal(await row.count(),1)
      await row.getByRole("button",{name:"操作编号"}).click()
      assert.ok((await row.innerText()).includes(sent.operation_id))
      const receipt={operation_id:sent.operation_id,relation_id:await row.getAttribute('data-relation'),
        source:material,target,posts:counts.reuse-count}
      await back()
      return receipt
    }
    async function inspect(id,other,tag){
      assert.equal(await open(id),'# gdd.md\nDesign '+tag+'\n'+draft)
      const articleText=await article(id).innerText()
      assert.ok(!articleText.includes(other.slice(0,10)))
      const refs=[]
      for(const row of await relationships.all()){
        const relation_id=await row.getAttribute('data-relation')
        const version_id=await row.getAttribute('data-source')
        const filename=(await row.locator(':scope > button').innerText()).split(' · ')[0]
        assert.match(relation_id,/^[0-9a-f]{64}$/)
        await row.getByRole("button",{name:"版本",exact:true}).click()
        assert.ok((await row.innerText()).includes(version_id))
        refs.push({relation_id,version_id,filename})
      }
      await back()
      return refs
    }
    async function compare(){
      return {A:await inspect(A,B,'A'),B:await inspect(B,A,'B')}
    }
    await page.goto(bootstrap,{waitUntil:'commit'})
    stage='two main threads, same-second GDD and paired files'
    await chooseProject('Harbor')
    await thread('Tide B')
    await summary()
    await entries.nth(8).waitFor()
    assert.equal(await entries.count(),9)
    assert.equal(await entry(A).locator('strong').innerText(),await entry(B).locator('strong').innerText())
    assert.equal(await entry(A).locator('[data-origin]').innerText(),'Tide A')
    assert.equal(await entry(B).locator('[data-origin]').innerText(),'Tide B')
    assert.equal(await open(versions.UX),'# DESIGN.md\nUX A')
    await list.locator('summary').click()
    const evidence=await list.locator('details').innerText()
    assert.ok(evidence.includes(A)&&!evidence.includes(B))
    assert.ok(evidence.includes('EXPERIENCE.md')&&evidence.includes('decision-log.md')&&evidence.includes('epics.md'))
    assert.equal(await list.locator('button[data-source]').count(),3)
    await list.locator('button[data-source="'+A+'"]').click()
    await source.waitFor()
    assert.equal(await source.textContent(),'# gdd.md\nDesign A\n'+draft)
    assert.equal(counts.reuse,0)
    await back()
    stage='explicit shared brief and lost acknowledgment'
    const replayed=await link(A,brief,'# brief.md\nBrief','replay')
    await thread('Tide A')
    stage='reload while the saved right-design receipt is still pending, then reopen by version'
    const reloaded=await link(B,brief,'# brief.md\nBrief','reload')
    const before=await compare()
    stage='begin a revision with a detail refresh still outstanding'
    await open(brief)
    const release=Promise.withResolvers()
    await page.route('**/api/projects/artifacts/read',async route=>{
      const response=await route.fetch()
      await release.promise
      await route.fulfill({response})
    },{times:1})
    const body='# Revised\nTurn the dial twice.'
    const editor=page.getByLabel('修订正文'),filename=page.getByLabel('新文件名（可选）')
    await button('刷新成果目录').click()
    await button('确认刷新').click()
    await list.getByText('正在核对原文…').waitFor()
    try{
      await button('修订此版本').click()
      await editor.fill(body)
      await filename.fill('Revised notes.md')
    }catch(error){release.resolve();throw error}
    const late=page.waitForResponse(r=>r.url().endsWith('/api/projects/artifacts/read'))
    release.resolve()
    const returned=await late
    assert.equal(returned.status(),200)
    assert.equal(returned.request().postDataJSON().version_id,brief)
    await returned.finished()
    await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))))
    assert.equal(await editor.inputValue(),body)
    assert.equal(await filename.inputValue(),'Revised notes.md')
    assert.equal(counts.revise,0)
    stage='save the surviving text without changing either design'
    await button('保存新版本').click()
    await list.getByText('已保存并核对新版本。').waitFor()
    const revised=await list.locator('article').getAttribute('data-version')
    assert.notEqual(revised,brief)
    await back()
    const after_edit=await compare()
    assert.deepEqual(after_edit,before)
    stage='link only the left design, refresh and read back from the other main thread'
    const refreshed=await link(A,revised,body,'refresh')
    await page.reload()
    await at('.ls-folder[aria-current="true"] button[title="Harbor"][aria-expanded="true"]').waitFor()
    await thread('Tide B')
    const reopened=await compare()
    assert.equal(reopened.A.length,2)
    assert.deepEqual(reopened.A[0],before.A[0])
    assert.deepEqual(reopened.B,before.B)
    stage='import a UTF-16 legacy TXT without a brief'
    await chooseProject('Clock')
    await at('#project-chat-threads:enabled').waitFor({state:'attached'})
    await at('#project-view > summary').click()
    await at('#project-chat-action-material > summary').click()
    await at('#txt-file').setInputFiles({name:'Clock.txt',mimeType:'text/plain',buffer:raw})
    await button('保存 TXT').click()
    await at('#intake-message').getByText('已保存原始素材。').waitFor()
    const selected=await page.evaluate(async()=>{
      const data=await api('/api/projects')
      return data.projects.map(row=>({name:row.name,time:row.navigation?.resume?.selected}))
    })
    const latest=selected.sort((a,b)=>Number(b.time)-Number(a.time))[0]
    assert.equal(latest.name,'Clock',JSON.stringify(selected))
    await page.reload()
    await at('.ls-folder[aria-current="true"] button[title="Clock"][aria-expanded="true"]').waitFor()
    await summary()
    await entries.first().waitFor()
    assert.equal(await entries.count(),1)
    const original={version_id:await entries.first().getAttribute('data-version'),
      sha256:await entries.first().getAttribute('data-sha256')}
    assert.equal(original.sha256,digest(raw))
    assert.equal(await open(original.version_id),text)
    assert.equal(await button('修订此版本').count(),0)
    assert.equal(await list.locator('.ls-lineage-warning').count(),2)
    assert.equal(await relationships.count(),0)
    assert.equal(await list.getByLabel('核对其他来源').locator('option').count(),1)
    stage='direct validation requires explicit execution'
    await button('按原文直接核验').click()
    await list.getByText(/已选中此原件/).waitFor()
    assert.equal(await at('#gds-workflow').inputValue(),'gds-gdd')
    assert.equal(await at('#gds-mode').inputValue(),'validate')
    const sourceId=await at('#gds-source').inputValue()
    assert.match(sourceId,/^[0-9a-f]{64}$/)
    assert.equal(counts['gds-adapter'],0)
    await at('#execution-prompt').fill('Review the dial action.')
    const posted=page.waitForResponse(r=>r.url().endsWith('/api/projects/execution/gds-adapter'))
    await button('运行任务').click()
    const sent=await posted
    assert.equal(sent.status(),200)
    assert.equal(sent.request().postDataJSON().source_id,sourceId)
    assert.equal(sent.request().postDataJSON().base_revision,1)
    assert.equal(sent.request().postDataJSON().mode,'validate')
    assert.match(sent.request().postDataJSON().validation_sha256,/^[a-f0-9]{64}$/)
    await back()
    await entries.nth(1).waitFor({timeout:20000})
    const report=await entries.filter({hasText:'validation-report'}).getAttribute('data-version')
    assert.ok((await open(report)).includes('Clock.txt, line 2'))
    assert.equal(await list.locator('button[data-source="'+original.version_id+'"]').count(),1)
    await back()
    assert.equal(await open(original.version_id),text)
    stage='withdraw a selection by a controlled complete poll, then restore the original without reselecting'
    await button('按原文直接核验').click()
    await list.getByText(/已选中此原件/).waitFor()
    const picker=at('#gds-source')
    assert.equal(await picker.inputValue(),sourceId)
    const option=picker.locator('option[value="'+sourceId+'"]')
    const poll='**/api/projects/execution/events'
    let withdrawals=0
    const withdraw=async route=>{
      const body=route.request().postDataJSON()
      if(body.name!=='Clock'||body.task_id||!Object.hasOwn(body,'cursor'))return route.continue()
      const response=await route.fetch()
      const data=await response.json()
      if(data.design_inputs_complete===true&&data.design_inputs.some(item=>item.id===sourceId)){
        withdrawals++
        data.design_inputs=[]
      }
      await route.fulfill({response,json:data})
    }
    await page.route(poll,withdraw)
    await option.waitFor({state:'detached'})
    assert.ok(withdrawals>0)
    assert.equal(await picker.inputValue(),'')
    assert.equal(await picker.getAttribute('required')!==null,true)
    await at('#execution-prompt').fill('Do not run with a revoked source.')
    await button('运行任务').click()
    await page.unroute(poll,withdraw)
    await option.waitFor({state:'attached'})
    assert.equal(await picker.inputValue(),'')
    assert.equal(await at('#execution-prompt').inputValue(),'Do not run with a revoked source.')
    assert.deepEqual(counts,{reuse:4,revise:1,intake:1,'gds-adapter':1,send:0,resume:0})
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({browser:'Microsoft Edge '+browser.version(),before,after_edit,reopened,original,
      counts,same_operation_replayed:true,replayed,refreshed,reloaded,validation_source:sourceId,
      controlled_withdrawal:{polls:withdrawals,restored_unselected:true,additional_dispatches:0},
      edit_during_refresh:{source:brief,draft:revised,text_sha256:digest(body)}}))
  }catch(error){
    const detail=await page?.evaluate(()=>{
      const nav=studioNavigation()
      return {active:nav.selectedName,thread:nav.thread,views:nav.projects.map(p=>[p.name,p.navigation?.resume]),
        note:document.getElementById('project-chat-note').textContent,
        error:document.getElementById('app-error').textContent}
    }).catch(()=>null)
    console.error(stage,errors,error.message,JSON.stringify(detail))
    process.exitCode=1
  }finally{await browser.close()}
}
run().catch(error=>{console.error(error.message);process.exitCode=1})
