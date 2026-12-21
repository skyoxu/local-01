// ADR-0053. Isolated, paired Edge. Capture only the scoped synthetic proof, never session headers.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core")
const assert=require("node:assert/strict")
const input=require("node:readline").createInterface({input:process.stdin})
const stream=input[Symbol.asyncIterator]()
async function next(stage){
  if(stage)console.log(stage)
  return JSON.parse((await stream.next()).value)
}
async function run(){
  const sample=await next()
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true})
  const page=await browser.newPage({viewport:{width:1520,height:960}})
  const errors=[],writes=[],requests=[],questions=[]
  const route="/api/kb/review"
  page.setDefaultTimeout(14000)
  page.on("pageerror",e=>errors.push(e.message))
  page.on("response",r=>{if(r.status()>=400)errors.push([new URL(r.url()).pathname,r.status()])})
  page.on("request",r=>{
    const path=new URL(r.url()).pathname
    if(path===route)requests.push(r.postDataJSON())
    if(/\/(revise|extract-mechanics|confirm|export|preflight)$/.test(path))writes.push(path)
    if(path.endsWith("/interview-next"))questions.push(path)
  })
  const inspector=page.locator("dialog[data-mechanisms][open]")
  const editor=inspector.getByRole("dialog",{name:"核对与修订原文"})
  const btn=name=>editor.getByRole("button",{name,exact:true})
  const field=editor.getByLabel("修订正文")
  const pane=editor.locator(".ls-kb")
  const check=async()=>{
    await page.getByRole("button",{name:"查看核验",exact:true}).click()
    await inspector.getByRole("tab",{name:/玩家操作与规则/}).click()
  }
  const open=async(id="reject")=>{
    await inspector.locator("[data-fact="+id+"] td:nth-child(2)").click()
    await field.waitFor()
  }
  const read=async(button,action)=>{
    const [response]=await Promise.all([page.waitForResponse(r=>new URL(r.url()).pathname===route),
      (typeof button==="string"?btn(button):button).click()])
    assert.equal(response.status(),200)
    const data=await response.json()
    assert.equal(data.action,action)
    await pane.locator(".ls-kb-results fieldset:enabled").waitFor()
    return data
  }
  const review=()=>read("查阅机制参考","review")
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"})
    await page.locator(".ls-folder button[title=Harbor]").click()
    await check()
    await inspector.locator('[data-status="缺失"] td:nth-child(2)').first().click()
    await field.waitFor()
    assert.equal(await pane.count(),0)
    await btn("返回核验").click()
    await open()
    const original=await field.inputValue()
    assert.ok(original.includes(sample.quote))
    assert.equal(requests.length,0)
    assert.equal((await review()).result.status,"not_configured")
    assert.match(await pane.innerText(),/本机未配置知识库/)
    await btn("稍后再看").click()
    await btn("返回核验").click()
    await inspector.getByRole("tab",{name:"依赖关系图"}).click()
    await inspector.getByRole("button",{name:"2 · Capability"}).click()
    const abilities=inspector.getByRole("region",{name:"Capability 与机制"})
    await abilities.getByText("匹配本版 Capability").click()
    await abilities.getByText(/本机尚未配置/).waitFor()
    await next("configured")
    const graph=page.waitForResponse(r=>new URL(r.url()).pathname===route)
    await abilities.getByText("匹配本版 Capability").click()
    const result=(await (await graph).json()).result
    assert.equal(result.status,"ok")
    const ability=result.edges.flatMap(e=>e.abilities).find(a=>a.ref==="inventory.reject_full@0.1.0")
    assert.ok(ability)
    await abilities.getByText(ability.ref,{exact:true}).click()
    await abilities.getByRole("button",{name:/结果 · reject/}).click()
    await inspector.locator(".rg-anchor .rg-card[data-hint^=reject]").waitFor()
    await inspector.getByRole("tab",{name:/玩家操作与规则/}).click()
    await open()
    const grouped=await read("按机制组查阅","group")
    assert.equal(result.catalog_version,"2026.12.6")
    assert.equal(result.snapshot_id,"kbc-365d668d7e98551589fe43b8")
    assert.equal(grouped.result.catalog_version,result.catalog_version)
    assert.equal(grouped.result.snapshot_id,result.snapshot_id)
    assert.ok(grouped.result.candidates.some(c=>c.abilities.some(a=>a.ref===ability.ref)))
    assert.ok(grouped.result.segments.some(s=>s.text.includes(sample.quote)))
    assert.ok(grouped.result.segments.every(s=>!s.text.includes("先支付盐币并翻牌")))
    assert.ok(grouped.result.candidates.length>0)
    assert.ok(grouped.result.candidates.every(c=>c.hits.every(h=>!!h.basis&&h.basis!=="work")))
    assert.match(await pane.innerText(),/第 1 段 · /)
    assert.ok(grouped.result.candidates.some(c=>c.abilities.length>0))
    await pane.locator("summary").filter({hasText:"关联 Capability"}).first().click()
    assert.match(await pane.innerText(),/@\d+\.\d+\.\d+/)
    await pane.getByText("核对本组引文与检索分段").click()
    assert.ok((await pane.innerText()).includes(sample.quote))
    const candidate=pane.locator("article.ls-kb-reference").first()
    await candidate.getByText("来源与版本",{exact:true}).click()
    assert.ok((await candidate.innerText()).includes(grouped.result.snapshot_id))
    assert.ok((await candidate.innerText()).includes(result.catalog_version))
    assert.equal(await pane.getByRole("button",{name:"追加到编辑框"}).count(),0)
    await btn("拒绝建议").click()
    assert.equal(await field.inputValue(),original)
    const first=await review()
    const item=first.result.items[0]
    assert.equal(first.quote,sample.quote)
    assert.equal(item.status,"multiple")
    assert.match(await pane.innerText(),/拒绝入包不等于销毁/)
    const candidates=pane.locator(".ls-kb-reference")
    const reject=candidates.filter({hasText:"inventory.reject_full@0.1.0"})
    assert.equal(await candidates.filter({hasText:"inventory.destroy_excess@0.1.0"}).count(),1)
    await reject.locator("summary").click()
    assert.match(await reject.innerText(),/SHA-256/)
    const opened=await read(reject.getByRole("button",{name:"查看原件"}),"open")
    assert.equal(opened.result.status,"ok")
    assert.equal(opened.result.entry.key,"inventory.reject_full@0.1.0")
    assert.match(await pane.innerText(),/不增加背包/)
    await btn("返回候选").click()
    const visual=await read("查阅视觉参考","visual")
    assert.equal(visual.result.status,"hit")
    const preview=await read("查看视觉原件","visual-open")
    assert.equal(preview.result.entry.ref,"visual.inventory_full@0.1.0")
    assert.match(await pane.innerText(),/视觉待验证/)
    assert.match(await pane.innerText(),/三角形叹号/)
    await btn("返回候选").click()
    await btn("返回机制参考").click()
    await btn("拒绝建议").click()
    assert.equal(await field.inputValue(),original)
    assert.equal(await btn("保存修改").isDisabled(),true)
    await review()
    await btn("追加到编辑框").click()
    assert.equal(await field.inputValue(),original.replace(sample.quote,sample.quote+" "+item.suggestion))
    assert.ok(await btn("保存修改").isEnabled())
    await field.fill(original+" 草稿")
    assert.equal(await pane.count(),0)
    await btn("返回核验").click()
    await open("novel")
    assert.equal((await review()).result.items[0].status,"zero_hit")
    assert.match(await pane.innerText(),/没有匹配项/)
    await btn("稍后再看").click()
    assert.equal(await field.inputValue(),original)
    await btn("返回核验").click()
    await open()
    // Exercise native AbortController both before the local read proceeds
    // and while a genuine read result is held. Neither path retries the read.
    for(const stage of ["request","response"]){
      let release,started,ended
      const hold=new Promise(r=>release=r),pending=new Promise(r=>started=r),finished=new Promise(r=>ended=r)
      await page.route("**/api/kb/review",async request=>{
        const response=stage==="response"?await request.fetch({maxRedirects:0}):null
        if(response)assert.equal(response.status(),200)
        started()
        await hold
        try{
          if(response)await request.fulfill({response})
          else await request.continue()
        }finally{ended()}
      },{times:1})
      await btn("查阅机制参考").click()
      await pending
      await btn("取消查阅").click()
      release()
      await finished
      await pane.getByText("已取消，原稿未改变。").waitFor()
      assert.equal(await field.inputValue(),original)
    }
    const count=requests.length
    await page.reload()
    await check()
    await open()
    assert.equal(requests.length,count)
    assert.equal(await field.inputValue(),original)
    const reopened=await review()
    assert.deepEqual(reopened.result.items,first.result.items)
    assert.equal(questions.length,0)
    await btn("进入访谈").click()
    await editor.getByRole("group",{name:"机制访谈回答"}).waitFor()
    assert.equal(questions.length,1)
    await btn("暂停访谈").click()
    await btn("进入访谈").waitFor()
    assert.equal(await field.inputValue(),original)
    assert.deepEqual(writes,[])
    assert.deepEqual(errors,[])
    assert.equal(new Set(requests.map(r=>r.request_id)).size,requests.length)
    console.log(JSON.stringify({edge:browser.version(),requests:requests.length,grouped,first,opened,visual,preview,
      shared_catalog:result.catalog_version,shared_snapshot:result.snapshot_id,shared_ability:ability.ref,
      draft_only:true,cancelled:["request","response"],reloaded:true,zero_hit:true,unconfigured:true,controlled_interview:questions.length}))
  }catch(e){
    console.error(errors,requests.map(r=>r.action),(await editor.innerText({timeout:500}).catch(()=>"")).slice(0,620))
    throw e
  }finally{
    await browser.close()
    input.close()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;input.close()})
