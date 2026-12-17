// ADR-0035. Use the real paired desktop and the signed synthetic invite through a loopback Worker fixture.
const {readFileSync} = require('node:fs')
const assert = require('node:assert/strict')
const {chromium} = require('../../logs/local01/tooling/browser-test/node_modules/playwright-core')
const input = JSON.parse(readFileSync(0,'utf8'))

async function create(page,root,name) {
  const response = page.waitForResponse(r=>r.request().method()==='POST' && r.url().endsWith('/api/projects'))
  await page.evaluate(async payload=>{
    try { await api('/api/projects',payload) } catch { /* Inspect the actual HTTP rejection below. */ }
  },{name,root_id:root,project_id:null})
  const received=await response
  const body=await received.json()
  if(received.ok())assert.equal(body.project.name,name)
  return {name,status:received.status(),result:received.ok()?body.status:body.error.code}
}

async function run() {
  const browser = await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true})
  const errors = [], writes = [], stale_writes = []
  let stage = 'start'
  try {
    const local = await browser.newPage()
    const invitedContext=await browser.newContext({extraHTTPHeaders:{'Cf-Access-Jwt-Assertion':input.assertion}})
    const guest=await invitedContext.newPage()
    await guest.route('**/*',route=>new URL(route.request().url()).origin===new URL(input.invited).origin ?
      route.continue() : route.abort())
    const observer=await browser.newPage({extraHTTPHeaders:{'Cf-Access-Jwt-Assertion':input.second}})
    await observer.route('**/*',route=>new URL(route.request().url()).origin===new URL(input.invited).origin ?
      route.continue() : route.abort())
    const pages=[local,guest,observer], traffic=new Map(pages.map(p=>[p,[]]))
    const concurrent=input.first==='concurrent'
    const entrance=p=>p===guest?'guest':p===observer?'observer':'local'
    const url = page => page===local?input.bootstrap:input.invited
    for(const page of pages){
      page.setDefaultTimeout(10000)
      page.on('pageerror',error=>errors.push(error.message))
      page.on('request',request=>{
        const path=new URL(request.url()).pathname
        if(path.startsWith('/api/'))traffic.get(page).push(path)
      })
    }
    stage='participant entry'
    async function enter(page){
      await page.goto(url(page))
      await page.locator('#workspace').waitFor()
      const text=await page.locator('#connection').innerText()
      assert.equal(text,page===local?'已连接 · 本机':page===guest?'已连接 · 主操作人':'只读观察')
    }
    const operator=guest
    if(concurrent){
      await Promise.all([local,guest].map(enter))
    }else{
      const order=input.first==='guest'?[guest,local]:[local,guest]
      for(const page of order)await enter(page)
    }
    await enter(observer)
    await local.locator('#live-studio .ls-nav').waitFor()
    assert.ok(await local.locator('#project-chat-text').isEnabled())
    const reads=traffic.get(observer)
    await operator.locator('#operation-end').waitFor()
    assert.match(await operator.locator('#connection').innerText(),/主操作人/)
    assert.ok(await operator.locator('#handoff-confirm').isDisabled())
    assert.match(await operator.locator('#owner-proof-note').textContent(),/核对预审结果/)
    await operator.locator('#live-studio .ls-nav').waitFor()
    stage='observer entry'
    const view=observer.locator('.ls-observe')
    await view.waitFor()
    assert.equal(await observer.locator('#connection').innerText(),'只读观察')
    assert.ok(await observer.locator('#operation-end').isHidden())
    assert.equal(await observer.getByText(/接管/).count(),0)
    const roleCount=(await Promise.all([operator,observer].map(p=>p.locator('#operation-end').isVisible()))).filter(Boolean).length
    assert.equal(roleCount,1)
    const button=name=>view.getByRole('button',{name,exact:true})
    stage='published project and messages'
    const treePath='/api/projects/delivery/tree'
    const progress=observer.waitForResponse(r=>new URL(r.url()).pathname===treePath)
    await button('Harbor').click()
    const response=await progress
    assert.equal(response.status(),200)
    const query=response.request().postDataJSON()
    assert.deepEqual(Object.keys(query).sort(),['name','project_id'])
    assert.equal(query.name,'Harbor')
    const tree=await response.json()
    assert.deepEqual(Object.keys(tree).sort(),['eligible','gaps','generation','observing','owner','preflight','project_id','signed','workspace_id'])
    assert.equal(tree.project_id,query.project_id)
    assert.equal(tree.observing,true)
    assert.deepEqual(Object.keys(tree.preflight),['status'])
    assert.equal(tree.owner.can_confirm,false)
    assert.equal(tree.owner.can_export,false)
    assert.ok(!tree.owner.seen&&!tree.owner.members)
    for(const gap of tree.gaps)assert.deepEqual(Object.keys(gap).sort(),['actual','location'])
    await view.getByText('Answer B',{exact:true}).waitFor()
    for(const name of ['上传','发送','停止','重试','预审','签认 H1','导出'])assert.ok(await button(name).isDisabled(),name)
    await view.getByText(/main.txt · 13 字节/).waitFor()
    await button('查看子会话 · 设计').click()
    await view.getByText(/child.txt · 13 字节/).waitFor()
    assert.doesNotMatch(await view.innerText(),/Hidden sample/)
    await view.getByText(/gds-create-game-brief/).waitFor()
    assert.ok(await button('发送到子会话').isDisabled())
    await button('关闭子会话 · 设计').click()
    await button('查看子会话 · 设计').waitFor()
    assert.equal(await button('发送到子会话').count(),0)
    await button('查看子会话 · 设计').click()
    await button('返回项目摘要').click()
    assert.equal(await button('查看子会话 · 设计').getAttribute('aria-pressed'),'false')
    await view.getByRole('button',{name:/brief.*md/}).click()
    await view.locator('pre').filter({hasText:/Draft B/}).waitFor()
    const artifact=view.getByRole('button',{name:/brief.*md/})
    await artifact.click()
    assert.equal(await artifact.getAttribute('aria-pressed'),'false')
    assert.equal(await view.locator('pre').filter({hasText:/Draft B/}).count(),0)
    stage='switch, refresh, return'
    await button('Clock').click()
    await view.getByText('暂无已发送的消息。').waitFor()
    assert.equal(await view.getByText('Answer B',{exact:true}).count(),0)
    stage='standalone workflow in project progress'
    await button('查看子会话 · gds-gdd').click()
    for(const text of ['Standalone discussion','Standalone reply','Choose a mode.'])await view.getByText(text,{exact:true}).waitFor()
    await view.getByText(/separate.txt · 13 字节/).waitFor()
    assert.doesNotMatch(await view.innerText(),/Hidden sample|Private bootstrap/)
    assert.ok(await button('发送到子会话').isDisabled())
    await button('刷新进度').click()
    await button('Tide B').click()
    await view.getByText('Answer B',{exact:true}).waitFor()
    await observer.reload()
    await button('Harbor').click()
    await view.getByText('Answer B',{exact:true}).waitFor()
    await operator.reload()
    await operator.locator('#operation-end').waitFor()
    const allowed=new Set(['/api/browser/identity','/api/operation','/api/projects','/api/projects/open',
      '/api/projects/chat/history','/api/projects/execution/events','/api/projects/artifacts/list','/api/projects/artifacts/read',treePath])
    assert.deepEqual(reads.filter(route=>!allowed.has(route)),[])
    let staleTab, draftTab, root, afterClose
    const pollTraffic=[]
    async function extraTab(){
      const popup=operator.waitForEvent('popup')
      await operator.evaluate(()=>{window.open('/')})
      const tab=await popup
      tab.on('pageerror',error=>errors.push(error.message))
      tab.setDefaultTimeout(8000)
      await tab.locator('#operation-end').waitFor()
      return tab
    }
    async function closed(tab){
      await tab.locator('#connection').filter({hasText:'重新登录'}).waitFor()
      assert.ok(await tab.locator('#workspace').isHidden())
      assert.ok(await tab.locator('#operation-end').isHidden())
      assert.equal(await tab.locator('#workspace').getAttribute('data-operation'),null)
      assert.equal(await tab.evaluate(()=>sessionStorage.getItem('local01.session')===null),true)
    }
    const hasDraft=page=>page.evaluate(()=>Object.entries(sessionStorage)
      .some(([name,value])=>name.startsWith('local01.chat.draft.')&&value.includes('Unsent fixture')))
    if(concurrent){
      stage='same-round competing project creation'
      root=await operator.evaluate(async()=> (await api('/api/projects')).root_id)
      staleTab=await extraTab()
      draftTab=await extraTab()
      draftTab.on('request',req=>{if(new URL(req.url()).pathname.startsWith('/api/'))pollTraffic.push(req.method())})
      stage='preserve an edit while loading the private view'
      const release=Promise.withResolvers()
      await draftTab.route('**/api/projects/chat/view',async route=>{
        const response=await route.fetch()
        await release.promise
        await route.fulfill({response})
      },{times:1})
      const reading=draftTab.waitForRequest(req=>req.url().endsWith('/chat/view')&&req.postDataJSON().remember)
      await draftTab.locator('.ls-folder button[title="Clock"]').click()
      await reading
      const inputBox=draftTab.locator('#project-chat-text')
      const saved=draftTab.waitForResponse(res=>res.url().endsWith('/chat/view')&&res.request().postDataJSON().view)
      try{
        assert.ok(await inputBox.isEditable())
        await inputBox.fill('Unsent fixture')
        assert.equal(await inputBox.inputValue(),'Unsent fixture')
      }finally{release.resolve()}
      assert.equal((await saved).status(),200)
      await draftTab.waitForFunction(()=>api.recovery.get(studioNavigation().active)?.cursor>0)
      assert.equal(await inputBox.inputValue(),'Unsent fixture')
      assert.ok(await hasDraft(draftTab))
      stage='same-round competing project creation'
      writes.push(...await Promise.all([guest,observer].map(async p=>({
        entrance:entrance(p), role:p===operator?'operator':'observer',
        ...await create(p,root,'Synthetic '+entrance(p))
      }))))
    }
    stage='explicit release and stale observer'
    operator.once('dialog',dialog=>dialog.accept())
    await operator.locator('#operation-end').click()
    await operator.getByText('本轮已结束，请重新登录。').waitFor()
    await closed(operator)
    let staleStatus
    if(concurrent){
      stage='prior operator and observer remain stale'
      stale_writes.push(...await Promise.all([staleTab,observer].map((p,i)=>
        create(p,root,'Stale '+(i?'observer':'operator')))))
      staleStatus=stale_writes[1].status
      await closed(staleTab)
      await closed(draftTab)
      assert.ok(await hasDraft(draftTab))
      const prior=pollTraffic.length
      stage='fresh login unaffected by retired tabs'
      const fresh=await invitedContext.newPage()
      fresh.setDefaultTimeout(8000)
      await fresh.route('**/*',route=>new URL(route.request().url()).origin===new URL(input.invited).origin ?
        route.continue() : route.abort())
      await fresh.goto(input.invited)
      await fresh.locator('#operation-end').waitFor()
      await draftTab.bringToFront()
      await draftTab.waitForTimeout(3600)
      afterClose=pollTraffic.length-prior
      assert.equal(afterClose,0)
      assert.ok(await hasDraft(draftTab))
      assert.ok(await fresh.evaluate(async()=>Array.isArray((await api('/api/projects')).projects)))
      fresh.once('dialog',dialog=>dialog.accept())
      await fresh.locator('#operation-end').click()
      await closed(fresh)
    }else{
      const stale=observer.waitForResponse(r=>r.url().endsWith('/api/projects'))
      await button('刷新进度').click()
      const response=await stale
      staleStatus=response.status()
      assert.equal((await response.json()).error.code,'round_ended')
    }
    assert.equal(staleStatus,401)
    await closed(observer)
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({browser:browser.version(),first:input.first,operators:roleCount,localEditor:true,
      progress_only:true,allowed_reads:[...new Set(reads)].sort(),observer_login_probes:reads.filter(x=>x.includes('login')).length,
      stale_status:staleStatus,stale_ui_closed:true,
      ...(concurrent?{poll_requests_after_close:afterClose,draft_preserved:true,fresh_login:true}:{}),seed_projects:2,child_view:true,standalone_child:true,artifact_read:true,txt_receipts:true,
      operator:entrance(operator),writes,stale_writes,explicit_release:true}))
  } catch(error) {
    console.error(stage,errors,error.message)
    process.exitCode=1
  } finally {await browser.close()}
}
run().catch(error=>{console.error(error.message);process.exitCode=1})
