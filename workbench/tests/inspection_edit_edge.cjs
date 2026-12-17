// AD-11 and ADR-0037. Paired Edge with an isolated task adapter.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const errors=[],writes=[];
  page.setDefaultTimeout(14000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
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
    assert.equal(writes.filter(a=>a==="suggest").length,3);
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
    await editor.getByRole('button',{name:'保存新版本'}).click();
    await editor.getByText(/已保存新版本/).waitFor();
    assert.equal(writes.filter(a=>a==='suggest').length,4);
    assert.ok(writes.every(a=>['suggest','suggest_status'].includes(a)));
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),writes,source:true,stagePreviews:cases.map(c=>c[1]),conflictLines:[12,14],review:true,manual:true,saved:true,liveModels:0}));
  }catch(e){
    console.error(errors,writes,(await page.locator('dialog[open]').allTextContents()).join("").slice(-600));
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1;});
