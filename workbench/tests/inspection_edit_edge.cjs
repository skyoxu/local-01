// AD-11 and ADR-0037. Paired Edge with an isolated task adapter.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const errors=[],writes=[],rounds=[];
  page.setDefaultTimeout(14000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(r.url().endsWith("/preflight")&&r.postDataJSON()?.action==="suggest")rounds.push(r.postDataJSON().attempt);
    if(/\/(select|preflight|confirm|export)$/.test(new URL(r.url()).pathname))writes.push(r.postDataJSON().action);
  });
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title=Harbor]').click();
    const verify=page.getByRole('button',{name:'查看核验',exact:true});
    await verify.waitFor();
    const shortcut=page.locator('#flow-summary [data-action=review][data-gate=blocked]:not([data-reason])');
    await shortcut.click();
    await page.locator('dialog[data-mechanisms][open] .ls-rule-issue').first().waitFor();
    assert.deepEqual(writes,[]);
    await page.locator('dialog[data-mechanisms][open]').getByRole('button',{name:'关闭',exact:true}).click();
    await verify.click();
    const inspector=page.locator('dialog[data-mechanisms][open]');
    const editor=inspector.getByRole('dialog',{name:'核对与修订原文'});
    const assist=editor.getByRole('button',{name:'AI 辅助优化',exact:true});
    const form=editor.locator("textarea");
    const cases=[["数值与单位一致性","DBT"],["规则分支与场景","RT"],["数值叠加与复算","LED"]];
    let source;
    for(const [title,section] of cases){
      await inspector.locator(".ls-rule-issue").filter({hasText:title}).getByRole("button").click();
      await form.waitFor();
      const body=await form.inputValue();
      source??=body;
      assert.equal(body,source);
      assert.equal(await editor.locator("select").inputValue(),"0");
      assert.ok(await assist.isEnabled(),title+" should not require selecting an unrelated line");
      await assist.click();
      const adopt=editor.getByRole("button",{name:"采用到编辑框"});
      await adopt.waitFor();
      const report=editor.locator(".ls-preview-check");
      assert.match(await report.innerText(),/保存前预核验/);
      if(section==="LED")assert.match(await report.innerText(),/第 2 次/);
      assert.equal(await report.getAttribute("data-invalid"),"false");
      assert.ok(await adopt.isEnabled());
      assert.equal(await form.inputValue(),source);
      await form.fill(source+"\nManual note");
      assert.ok(await adopt.isDisabled());
      await form.fill(source);
      await adopt.click();
      const revised=await form.inputValue();
      assert.ok(revised.startsWith(source+"\n\n## "+section+"\n"),section);
      assert.ok(await assist.isDisabled());
      await editor.getByRole("button",{name:"返回核验"}).click();
      await editor.waitFor({state:"hidden"});
    }
    assert.deepEqual(rounds,[1,1,1,2]);
    const beforeLine=writes.slice();
    await inspector.getByRole('button',{name:/同一状态与事件对应互斥结果/}).click();
    const selected=()=>editor.locator('textarea').evaluate(t=>t.value.slice(t.selectionStart,t.selectionEnd));
    await editor.locator('textarea').waitFor();
    assert.match(await selected(),/先支付盐币/);
    await editor.getByRole('button',{name:'第 14 行',exact:true}).click();
    assert.match(await selected(),/玩家会收到一条下次可用的线索/);
    await editor.getByRole('button',{name:'第 12 行',exact:true}).click();
    assert.match(await selected(),/先支付盐币/);
    assert.deepEqual(writes,beforeLine);
    await editor.getByRole('button',{name:'返回核验'}).click();
    await inspector.getByRole('tab',{name:/玩家操作与规则/}).click();
    const row=inspector.locator('[data-fact=pay]');
    await row.locator('td:nth-child(2)').click();
    const field=editor.locator('textarea');
    await field.waitFor();
    const original=await field.inputValue();
    assert.match(await field.evaluate(t=>t.value.slice(t.selectionStart,t.selectionEnd)),/先支付盐币/);
    await editor.getByRole('button',{name:'AI 辅助优化'}).click();
    const apply=editor.getByRole('button',{name:'采用到编辑框'});
    await apply.waitFor();
    assert.equal(await field.inputValue(),original);
    await apply.click();
    assert.match(await field.inputValue(),/示例修订/);
    await field.fill(await field.inputValue()+'\n手动补充。');
    const save=editor.getByRole('button',{name:'保存修改'});
    assert.equal(await editor.getByPlaceholder("留空按保存时间命名").count(),0);
    assert.match(await field.inputValue(),/手动补充/);
    const receipt=page.waitForResponse(r=>r.url().endsWith('/artifacts/revise')&&r.ok());
    await save.click();
    const {artifact}=await (await receipt).json();
    await editor.waitFor({state:"hidden",timeout:6000});
    await inspector.getByRole('status').filter({hasText:'已保存修改'}).waitFor();
    assert.equal(artifact.filename,artifact.parent.filename);
    const tab=inspector.getByRole("tab",{name:/玩家操作与规则/});
    assert.equal(await tab.getAttribute("aria-selected"),"true");
    const panel=inspector.getByRole('tabpanel');
    await panel.getByRole('button',{name:'版本',exact:true}).click();
    await panel.getByText(artifact.version_id,{exact:true}).waitFor();
    await inspector.getByRole('tab',{name:'GDD各阶段核验'}).click();
    await inspector.locator('.ls-prototype[data-gate]').waitFor();
    await inspector.locator(".ls-rule-issue").filter({hasText:cases[0][0]}).getByRole("button").click();
    await field.waitFor();
    assert.match(await field.inputValue(),/手动补充/);
    await field.fill(await field.inputValue()+`
Second revision from G2.

## DBT
| 参数 | 作用域 | 类型 | 数值 | 单位 |
|---|---|---|---|---|
| DBT-01 背包容量（拾取） | harbor | 权威 | 3 | 件 |
| DBT-02 背包容量（显示） | harbor | 消费 | 3 | 件 |

## RT
| 流程 | 编号 | 类型 | 条件 | 动作 | 初始状态 | 预期分支 |
|---|---|---|---|---|---|---|
| port | B1 | 分支 | slot=1 或 cargo=2 | open | | |

## LED
| 案例 | 编号 | 类型 | 操作 | 输入 | 数值 | 单位 |
|---|---|---|---|---|---|---|
| cargo | a | 初始 | | cargo | 2 | 件 |
| cargo | b | 步骤 | 加 | | 1 | 件 |
| cargo | c | 原稿 | | | 3 | 件 |`);
    const second=page.waitForResponse(r=>r.url().endsWith('/artifacts/revise')&&r.ok());
    await save.click();
    const {artifact:child}=await (await second).json();
    assert.equal(child.parent.version_id,artifact.version_id);
    assert.equal(child.filename,artifact.filename);
    await editor.waitFor({state:"hidden",timeout:6000});
    await inspector.getByRole("status").filter({hasText:child.filename}).waitFor();
    assert.equal(await inspector.getByRole("tab",{name:"GDD各阶段核验"}).getAttribute("aria-selected"),"true");
    await panel.getByRole("button",{name:"版本",exact:true}).click();
    await panel.getByText(child.version_id,{exact:true}).waitFor();
    await inspector.locator(".ls-rule-issue").filter({hasText:cases[0][0]}).waitFor();
    await inspector.getByRole('button',{name:'关闭',exact:true}).click();
    await inspector.waitFor({state:"hidden"});
    // ADR-0046. A second draft must not re-enable review while every version is blocked.
    await page.waitForFunction(v=>document.getElementById("project-flow").delivery?.roots?.some(
      f=>f.version_id===v),child.version_id);
    await shortcut.waitFor({timeout:3500});
    assert.match(await shortcut.innerText(),/查看阻塞问题/);
    await shortcut.click();
    await inspector.waitFor();
    assert.equal(await page.locator(".ls-root-dialog[open],.ls-review-dialog[open]").count(),0);
    await inspector.getByRole("tabpanel").getByRole("button",{name:"版本",exact:true}).click();
    await inspector.getByText(child.version_id,{exact:true}).filter({visible:true}).waitFor();
    for(const [reason,hint] of [[/消费行找不到/,/相同的参数 ID 和作用域/],[/无法解析这条分支/,/独立分支/],[/无法复算这一步/,/「输入」留空/]]){
      const issue=inspector.locator('.ls-rule-issue').filter({hasText:reason});
      assert.match(await issue.innerText(),hint);
      await issue.getByRole("button",{name:reason}).click();
      await field.waitFor();
      assert.match(await editor.innerText(),hint);
      assert.equal(await assist.isEnabled(),true);
      if(reason.test("消费行找不到")){
        const unedited=await field.inputValue();
        await assist.click();
        await editor.getByRole("button",{name:"停止后续重试"}).click();
        const invalid=editor.locator(".ls-preview-check[data-invalid=true]");
        await invalid.waitFor();
        assert.match(await invalid.innerText(),/已停止后续重试/);
        assert.equal(rounds.length,6);
        await assist.click();
        await editor.getByText(/上次预核验 · G2/).waitFor();
        await invalid.waitFor({timeout:35000});
        assert.match(await invalid.innerText(),/已尝试 5 次/);
        assert.match(await invalid.innerText(),/G2 需补齐/);
        assert.ok(await apply.isDisabled());
        assert.equal(await field.inputValue(),unedited);
        await editor.getByRole("button",{name:"预览统一参数 ID"}).click();
        await editor.locator(".ls-preview-check[data-invalid=false]").waitFor();
        assert.match(await editor.innerText(),/G2 通过/);
        assert.equal(await field.inputValue(),unedited);
        await apply.click();
        const revised=await field.inputValue();
        assert.match(revised,/背包容量 .*权威 .*DBT-01 拾取/);
        assert.match(revised,/背包容量 .*消费 .*DBT-02 显示/);
        assert.ok(revised.includes("## RT"));
      }
      await editor.getByRole("button",{name:"返回核验"}).click();
      await editor.waitFor({state:"hidden"});
    }
    await inspector.getByRole("button",{name:"关闭",exact:true}).click();
    // Reopen from persisted project data without relying on the editor's in-memory target.
    const requests=[];
    page.on("request",r=>{
      const path=new URL(r.url()).pathname;
      if(/\/(artifacts\/revise|execution\/(run|gdd-focus)|preflight)$/.test(path))requests.push(path);
    });
    await page.reload();
    await page.locator("#live-studio .ls-nav").waitFor();
    if(!await page.locator(".ls-artifacts").count()){
      const folder=page.locator(".ls-folder button[title=Harbor]");
      if(await folder.getAttribute("aria-expanded")==="true")await folder.click();
      await folder.click();
    }
    await page.locator('.ls-evidence[data-version="'+child.version_id+'"]').waitFor();
    await verify.click();
    await inspector.locator(".ls-rule-issue").filter({hasText:/消费行找不到/}).getByRole("button").click();
    const reopened=await field.inputValue();
    assert.match(reopened,/示例修订/);
    assert.match(reopened,/手动补充/);
    assert.match(reopened,/Second revision from G2\./);
    await editor.getByRole("button",{name:"返回核验"}).click();
    await inspector.getByRole("button",{name:"关闭",exact:true}).click();
    const catalog=page.locator(".ls-artifacts");
    const head=catalog.locator('.ls-artifact[data-version="'+child.version_id+'"]');
    await head.waitFor();
    assert.equal(await catalog.locator('.ls-artifact[data-version="'+artifact.version_id+'"]').count(),0);
    const history=catalog.locator(".ls-gdd-history");
    await history.locator("summary").click();
    assert.equal(await history.locator("button[data-revision]").count(),2);
    await history.locator('[data-revision="'+artifact.version_id+'"]').click();
    await catalog.getByText(/历史修订，只读/).waitFor();
    assert.equal(await catalog.getByRole("button",{name:"修订此版本"}).count(),0);
    assert.doesNotMatch(await catalog.locator("pre").first().innerText(),/Second revision from G2/);
    assert.deepEqual(requests,[]);
    assert.deepEqual(rounds,[1,1,1,2,1,1,1,2,3,4,5]);
    assert.equal(writes.filter(a=>a==='suggest_pair').length,1);
    assert.ok(writes.every(a=>['suggest','suggest_status','suggest_pair'].includes(a)));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),rounds,writes,source:true,stagePreviews:cases.map(c=>c[1]),conflictLines:[12,14],review:true,manual:true,saved:true,reopenedLatest:true,oneWorkingCopy:true,history:2,returnedToRevision:['mechanics','G2'],ruleHints:3,blockedLatest:true,rejectedEditRetained:true,liveModels:0}));
  }catch(e){
    console.error(errors,writes,(await page.locator('dialog[open]').allTextContents()).join("").slice(-600));
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1;});
