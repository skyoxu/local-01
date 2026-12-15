const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const at=s=>page.locator(s),errors=[],writes=[];
  page.setDefaultTimeout(10000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(/\/(send|control|run|retry|retry-evidence|extract-mechanics|check-gdd)$/.test(new URL(r.url()).pathname))
      writes.push(new URL(r.url()).pathname);
  });
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title=Harbor]').click();
    await at('#project-flow [data-step=draft][data-status=done]').waitFor();
    await at('#project-flow [data-step=mechanics][data-status=blocked]').waitFor();
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    const primary=at(".chat-actions .action-go");
    await primary.filter({hasText:"提取并核对机制"}).waitFor();
    assert.match(await at("#project-chat-guide-text").innerText(),/上次机制提取的结果待核对/);
    assert.doesNotMatch(await at(".chat-actions").innerText(),/核对视觉与交互|查看 GDD 核验/);
    assert.equal(await at("#project-chat-guide button").count(),0);
    assert.equal(await at(".chat-actions button:visible").filter({hasText:"提取并核对机制"}).count(),1);
    const task=at("#execution-task-"+sample.task);
    for(const entry of [primary,at("#project-flow [data-step=mechanics]")]){
      await entry.click();
      await task.waitFor();
      assert.ok(await task.evaluate(el=>el===document.activeElement));
      await task.getByRole("button",{name:"核对原结果",exact:true}).waitFor();
    }
    assert.deepEqual(writes,[]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),exactTask:true,dispatches:writes.length}));
  }catch(e){
    console.error(errors,await at(".chat-actions").allTextContents(),await at("#project-chat-guide-text").allTextContents());
    throw e;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
