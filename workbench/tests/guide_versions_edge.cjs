// ADR-0031/35. Two editions, one conversation pin. No model, review or save.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(sample){
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1500,height:900}});
  const calls=[],errors=[];
  page.setDefaultTimeout(8000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(/\/(send|resume|run|revise|preflight|confirm|export|fork|select)$/.test(r.url()))calls.push(r.url().split("/").pop());
  });
  const at=s=>page.locator(s);
  const button=name=>page.getByRole('button',{name,exact:true});
  try{
    await page.goto(sample.bootstrap,{waitUntil:'commit'});
    await at('.ls-folder button[title=Harbor]').click();
    await at("#project-chat-threads:enabled").waitFor({state:"attached"});
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    await at('#project-flow [data-step=draft]').click();
    const picker=at('#guide-draft'),text=at('#project-chat-text');
    const dialog=page.getByRole('dialog',{name:'使用哪份 GDD？'});
    const open=async()=>{
      await button("切换设计稿").click();
      await dialog.locator('.ls-version-list[aria-busy=false]').waitFor();
    };
    await text.fill("Keep this unsent draft");
    const original=await picker.inputValue();
    await open();
    assert.equal(await dialog.locator('[data-version]').first().getAttribute('data-version'),sample.root);
    assert.match(await dialog.innerText(),/当前会话/);
    assert.doesNotMatch(await dialog.innerText(),/[a-f0-9]{12}/);
    await button("取消").click();
    assert.equal(await picker.inputValue(),original);
    assert.equal(await text.inputValue(),"Keep this unsent draft");
    await open();
    const other=dialog.locator('[data-version="'+sample.foreign+'"]');
    await other.click();
    await dialog.waitFor({state:"hidden"});
    assert.equal(await picker.inputValue(),sample.foreign);
    assert.equal(await text.inputValue(),"Keep this unsent draft");
    await open();
    assert.equal(await other.getAttribute("aria-pressed"),"true");
    assert.match(await other.innerText(),/已选用/);
    assert.doesNotMatch(await other.innerText(),/当前会话/);
    assert.equal(await dialog.locator('[data-own=true] button').getAttribute('data-version'),sample.root);
    if(process.env.LOCAL01_PICKER_PREVIEW)await dialog.screenshot({path:"logs/local01/workflow-build/checks/guide-versions.png"});
    await page.keyboard.press('Escape');
    await dialog.waitFor({state:"hidden"});
    assert.deepEqual(calls,[]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),calls,draftPreserved:true,foreignPin:true}));
  }catch(e){
    console.error(e,errors,(await at('#project-chat-actions').textContent({timeout:500}).catch(()=>''))?.slice(0,300),
      (await at('dialog[open]').first().innerText({timeout:500}).catch(()=>''))?.slice(0,400));
    process.exitCode=1;
  }finally{await browser.close();input.close()}
}
input.once('line',line=>run(JSON.parse(line)).catch(e=>{console.error(e);process.exitCode=1;input.close()}));
