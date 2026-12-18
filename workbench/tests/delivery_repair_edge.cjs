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
    if(/\/(preflight|confirm|export)$/.test(new URL(r.url()).pathname))writes.push(r.postDataJSON().action);
  });
  const open=page.locator("#flow-summary [data-action=review]:not([data-reason])");
  const dialog=page.locator('dialog[data-mechanisms][open]');
  const reviewed=page.getByRole("dialog",{name:"交付预审",exact:true});
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title=Harbor]').click();
    await page.locator("#project-flow [data-step=review]").click();
    await open.filter({hasText:"查看阻塞问题"}).click();
    await dialog.locator('[data-gate=blocked]').waitFor();
    assert.equal(await reviewed.count(),0);
    const action=dialog.getByRole("button",{name:"AI 一键修订并预审",exact:true});
    await action.waitFor();
    assert.equal(await action.locator("svg").count(),0);
    const icons=await dialog.evaluateHandle(el=>{
      const state={seen:false,observer:new MutationObserver(()=>{
        if(el.querySelector(".ls-ai-repair button svg"))state.seen=true;
      })};
      state.observer.observe(el,{childList:true,subtree:true});
      return state;
    });
    assert.deepEqual(writes,[]);
    await page.route("**/delivery/preflight",async route=>{
      const response=await route.fetch({maxRedirects:0});
      assert.ok(response.ok());
      await route.abort();
    },{times:1});
    await action.click();
    await page.locator("dialog[open] [role=alert], .ls-delivery > [role=alert]").filter({hasText:"正在核对交付进度"}).first().waitFor();
    await page.waitForFunction(()=>document.getElementById("project-flow")?.delivery?.preflight?.status==="passed");
    if(await dialog.isVisible())await dialog.getByRole("button",{name:"关闭",exact:true}).click();
    await open.click();
    await reviewed.locator('[data-review=passed]').waitFor({state:"attached"});
    await reviewed.locator('[data-repair=reviewed]').waitFor();
    assert.match(await reviewed.innerText(),/已更新/);
    assert.equal(await action.count(),0);
    assert.equal(await icons.evaluate(state=>{state.observer.disconnect();return state.seen;}),false);
    await icons.dispose();
    await reviewed.getByRole("button",{name:"关闭交付预审"}).click();
    await open.click();
    await reviewed.locator('[data-review=passed]').waitFor({state:"attached"});
    assert.deepEqual(writes,["revise"]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),writes,lostResponse:true,reviewed:true,reopened:true,liveModels:0}));
  }catch(e){
    console.error(errors,writes,(await dialog.allTextContents()).join("").slice(0,500));
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1;});
