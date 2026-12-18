// AD-6, ADR-0031, ADR-0035. Real Edge with the local test dependency and an ephemeral profile.
const assert = require('node:assert/strict')
const {createHash} = require('node:crypto')
const {readFileSync} = require('node:fs')
const {chromium} = require('../../logs/local01/tooling/browser-test/node_modules/playwright-core')
const {bootstrap,drafts} = JSON.parse(readFileSync(0, 'utf8'))
const digest = value => createHash('sha256').update(value).digest('hex')

const draft = marker => drafts[marker]

async function run() {
  const browser = await chromium.launch({channel:'msedge', headless:true, chromiumSandbox:true})
  const errors = [], counts = {send:0,resume:0,revise:0,fork:0}, views = {}
  const revisions = []
  let interrupted, rejected
  let stage = 'pair'
  try {
    const page = await browser.newPage({viewport:{width:1440,height:960}})
    page.setDefaultTimeout(9000)
    page.on('pageerror', error => errors.push(error.message))
    page.on('request', request => {
      const action = new URL(request.url()).pathname.split('/').pop()
      if (Object.hasOwn(counts,action)) counts[action]++
      if (action==='revise') revisions.push(request.postDataJSON())
    })
    const button = name => page.getByRole('button',{name,exact:true})
    const at = selector => page.locator(selector)
    const summary = button('对话摘要')
    const list = at('.ls-artifacts')
    async function showSummary(){
      await at('#project-chat-threads:enabled').waitFor({state:'attached'})
      await page.waitForFunction(()=>document.getElementById('project-chat').dataset.right!=='summary' ||
        document.querySelector('.ls-artifacts'))
      if(!await list.isVisible())await summary.click()
      await list.waitFor()
    }
    async function thread(name){
      await at('.ls-inside button[title="'+name+'"]').click()
      await at('.ls-inside [aria-current="true"] button[title="'+name+'"]').waitFor()
      await at('#project-chat-timeline').getByText(name,{exact:true}).waitFor()
    }
    async function conflict(){
      stage='reserved display name before any generation'
      await at('#project-chat-mode-toggle').click()
      await at('#project-chat-mode-design').click()
      const draft='Create a brief for A\n文件名：BRIEF.md'
      await at('#project-chat-text').fill(draft)
      const sent=page.waitForResponse(r=>r.url().endsWith('/api/projects/chat/send'))
      await at('#project-chat-send').click()
      const response=await sent
      assert.ok(response.status()>=400&&response.status()<500)
      rejected=(await response.json()).error.code
      assert.equal(rejected,'artifact_name_conflict')
      const request=response.request().postDataJSON()
      assert.equal(request.artifact_filename,'BRIEF.md')
      assert.equal(request.text,'Create a brief for A')
      await at('#project-chat-note').getByText(/文件名已被占用或保留/).waitFor()
      assert.equal(await at('#project-chat-text').inputValue(),draft)
      assert.equal(counts.send,1)
      assert.equal(counts.resume,0)
      await at('#project-chat-mode-exit').click()
    }
    async function design(marker){
      stage = 'design '+marker
      await at('#project-chat-mode-toggle').click()
      await at('#project-chat-mode-design').click()
      await at('#project-chat-text').fill('Create a brief for '+marker)
      const sent = page.waitForResponse(r=>r.url().endsWith('/api/projects/chat/send'))
      await at('#project-chat-send').click()
      assert.equal((await sent).status(),200)
      await at('#project-chat-timeline').getByText('Create a brief for '+marker,{exact:true}).waitFor()
      await button('子智能体').waitFor()
      await at('.chat-actions').getByRole('button',{name:'采纳简报'}).waitFor()
      const accepted=page.waitForResponse(r=>r.url().endsWith('/api/projects/execution/resume'))
      await at('.chat-actions').getByRole('button',{name:'采纳简报'}).click()
      assert.equal((await accepted).status(),200)
    }
    async function snapshot(name,count){
      stage = 'snapshot '+name
      await showSummary()
      if(count===0)await list.getByText('还没有已保存的成果。').waitFor()
      else await list.locator('.ls-artifact').nth(count-1).waitFor()
      const entries = list.locator('.ls-artifact')
      assert.equal(await entries.count(),count)
      const records = {}
      for(const entry of await entries.all()){
        const version=await entry.getAttribute('data-version')
        const sha=await entry.getAttribute('data-sha256')
        assert.match(version,/^[0-9a-f]{64}$/)
        assert.match(sha,/^[0-9a-f]{64}$/)
        const card=entry.locator("..")
        for(const [label,value] of [["版本",version],["哈希",sha]]){
          assert.ok(!(await card.innerText()).includes(value.slice(0,10)))
          const toggle=card.getByRole("button",{name:label,exact:true})
          await toggle.click()
          assert.ok((await card.innerText()).includes(value))
          await toggle.click()
          assert.ok(!(await card.innerText()).includes(value))
        }
        assert.ok(!records[version])
        const origin=entry.locator('[data-origin]')
        const label=(await origin.innerText()).replace(/^原件来自\s*/,'')
        const marker=sha===digest(draft('B'))?'B':'A'
        assert.equal(label,'Tide '+marker,name+' '+version)
        records[version]={digest:sha,status:await entry.locator('[data-state]').getAttribute('data-state'),
          origin:await origin.getAttribute('data-origin'),label}
      }
      views[name]=records
      return records
    }
    async function original(version,info){
      await list.locator('button[data-version="'+version+'"]').click()
      const article=list.locator('article[data-version="'+version+'"]')
      await article.locator('pre').waitFor()
      const body=await article.locator('pre').textContent()
      assert.equal(digest(body),info.digest)
      const origin=article.locator('[data-origin]')
      assert.equal(await origin.getAttribute('data-origin'),info.origin)
      assert.ok((await origin.innerText()).endsWith(info.label))
      await article.locator('summary').click()
      assert.ok((await article.locator('details').innerText()).includes(info.digest))
      assert.ok((await article.locator('details').innerText()).includes(version))
      return body
    }
    async function guard(prefix,command='更新简报'){
      const input=at('#'+prefix+'-text')
      await input.fill(command)
      await at('#'+prefix+'-send').click()
      await at('#'+prefix+'-form').getByText(/请选择|选择文件名和具体版本/).waitFor()
      assert.equal(await input.inputValue(),command)
      assert.equal(counts.send,3)
      assert.equal(counts.resume,2)
    }
    await page.goto(bootstrap,{waitUntil:'commit'})
    await at('.ls-folder button[title="Harbor"]').click()
    await at('#project-chat-timeline').getByText('Tide A',{exact:true}).waitFor()
    await conflict()
    await design('A')
    await thread('Tide B')
    await design('B')
    const before=await snapshot('before_edit',2)
    stage='two distinct same-second originals'
    assert.deepEqual(await list.locator('strong').allTextContents(),Array(2).fill('brief-20261213-143025.md'))
    for(const label of ['Tide A','Tide B'])await list.getByText(label,{exact:true}).waitFor()
    const a=Object.keys(before).find(version=>before[version].digest===digest(draft('A')))
    const b=Object.keys(before).find(version=>version!==a)
    assert.ok(a&&b)
    assert.equal(await original(b,before[b]),draft('B'))
    await button('全部版本').click()
    assert.equal(await original(a,before[a]),draft('A'))
    stage='name conflict and exact revision'
    await button('修订此版本').click()
    const text=page.getByLabel('修订正文')
    await text.fill('# Harbor\nDraft A revised')
    const filename=page.getByLabel('新文件名（可选）')
    await filename.fill('brief.md')
    await button('保存新版本').click()
    await page.getByRole('dialog',{name:'创建新版本'}).getByRole('button',{name:'取消'}).click()
    assert.equal(revisions.length,0)
    assert.equal(await text.inputValue(),'# Harbor\nDraft A revised')
    await button('保存新版本').click()
    await page.getByRole('button',{name:'确认创建',exact:true}).click()
    await list.getByText(/已有同名文件/).waitFor()
    assert.equal(await text.inputValue(),'# Harbor\nDraft A revised')
    stage='lose the response only after a successful commit'
    await filename.fill('Harbor edit.md')
    await page.route('**/api/projects/artifacts/revise',async route=>{
      try {
        const response=await route.fetch()
        assert.equal(response.status(),200)
        const {artifact}=await response.json()
        assert.equal(artifact.parent.version_id,a)
        interrupted={operation:artifact.operation_id,version:artifact.version_id}
      } catch(error) { errors.push(error.message) }
      finally { await route.abort('failed') }
    },{times:1})
    await button('保存新版本').click()
    await page.getByRole('button',{name:'确认创建',exact:true}).click()
    await list.getByText(/保存回执待核对/).waitFor()
    assert.equal(interrupted?.operation,revisions[1].operation_id)
    assert.equal(errors.length,0)
    stage='close and reopen the editor without sending'
    await button('关闭摘要').click()
    await list.waitFor({state:'hidden'})
    const restore=button('恢复待核对的修订')
    await snapshot('pending_close',3)
    await restore.waitFor()
    assert.equal(counts.revise,2)
    stage='pending operation stays in Harbor'
    await at('.ls-folder button[title="Clock"]').click()
    await at('.ls-folder[aria-current="true"] button[title="Clock"]').waitFor()
    await snapshot('pending_other',0)
    assert.equal(await restore.count(),0)
    await thread('Tide B')
    await showSummary()
    await restore.waitFor()
    stage='reload with pending operation'
    await page.reload()
    // Wait for the saved project to restore. A second click can collapse the folder between reads.
    await at('.ls-folder[aria-current="true"] button[title="Harbor"][aria-expanded="true"]').waitFor()
    await snapshot('pending_reload',3)
    await restore.click()
    await button('核对原保存').waitFor()
    assert.equal(await text.inputValue(),'# Harbor\nDraft A revised')
    assert.equal(await filename.inputValue(),'Harbor edit.md')
    assert.equal(await text.isDisabled(),true)
    await list.getByRole("button",{name:"操作编号",exact:true}).click()
    assert.ok((await list.innerText()).includes(interrupted.operation))
    assert.deepEqual(counts,{send:3,resume:2,revise:2,fork:0})
    stage='explicit exact replay'
    await button('核对原保存').click()
    await list.getByText('已保存并核对新版本。').waitFor()
    assert.equal(await list.locator('pre').textContent(),'# Harbor\nDraft A revised')
    await list.locator('article').getByText("版本与来源",{exact:true}).click()
    assert.ok((await list.locator('article').innerText()).includes(a))
    assert.equal(await list.locator('article').getAttribute('data-version'),interrupted.version)
    assert.deepEqual(revisions[2],revisions[1])
    assert.notEqual(revisions[1].operation_id,revisions[0].operation_id)
    assert.equal(await restore.count(),0)
    await button('全部版本').click()
    const after=await snapshot('after_edit',3)
    stage='composer guard'
    await guard('project-chat','更新 PRD')
    await guard('project-chat','请把简报的目标玩家改成儿童')
    await guard('project-chat')
    await button('子智能体').click()
    await guard('project-chat-child')
    await showSummary()
    assert.equal(await at('#project-chat-text').inputValue(),'更新简报')
    await thread('Tide A')
    await snapshot('second_thread',3)
    stage='branch'
    const fork=button('在新聊天中创建分支')
    await fork.hover()
    await fork.click()
    await at('.ls-inside [aria-current="true"] button[title="分支-Tide A"]').waitFor()
    await snapshot('branch',3)
    stage='reload'
    await page.reload()
    await at('.ls-inside [aria-current="true"] button[title="分支-Tide A"]').waitFor()
    await snapshot('reopened',3)
    for(const [version,info] of Object.entries(after)){
      await original(version,info)
      await button('全部版本').click()
    }
    stage='isolation'
    await at('.ls-folder button[title="Clock"]').click()
    await at('.ls-folder[aria-current="true"] button[title="Clock"]').waitFor()
    await snapshot('other_project',0)
    await thread('Tide B')
    await snapshot('returned',3)
    assert.deepEqual(counts,{send:3,resume:2,revise:3,fork:1})
    assert.deepEqual(errors,[])
    console.log(JSON.stringify({browser:'Microsoft Edge '+browser.version(),counts,views,interrupted,rejected}))
  }catch(error){
    console.error(stage,errors,error.message)
    process.exitCode=1
  }finally{
    await browser.close()
  }
}
run().catch(error=>{console.error(error.message);process.exitCode=1})
