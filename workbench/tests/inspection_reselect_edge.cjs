// ADR-0046. Local test service with genuine one-time pairing and no public network.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function next(stage){
  if(stage)console.log(stage);
  return JSON.parse((await stream.next()).value);
}
async function run(){
  const sample=await next();
  const context=await chromium.launchPersistentContext(sample.profile,{channel:"msedge",chromiumSandbox:true,
    headless:true,viewport:{width:1560,height:970}});
  const page=await context.newPage(),errors=[],writes=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(10000);
  const at=s=>page.locator(s);
  page.on("request",r=>{
    if(/\/delivery\/(select|preflight|confirm|export)$/.test(new URL(r.url()).pathname))writes.push(r.postDataJSON().action);
  });
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await at("#flow-summary button[data-gate=blocked]").click();
    const dialog=at("dialog[data-mechanisms][open]");
    const expand=dialog.getByRole("button",{name:"重新选择机制依据",exact:true});
    const replacement=dialog.locator('[data-replacement="'+sample.alt+'"]');
    await expand.click();
    await replacement.waitFor();
    assert.equal(await dialog.locator("[data-replacement]").count(),1);
    assert.deepEqual(writes,[]);
    await page.keyboard.press("Escape");
    await at(".ls-delivery").getByRole("button",{name:"返回项目目录",exact:true}).click();
    await page.waitForFunction(()=>!document.getElementById("project-flow").delivery?.root_id);
    const review=at("#flow-summary [data-action=review]:not([data-reason])");
    await review.click();
    await at('[data-root-choice="'+sample.root+'"]').click();
    await expand.click();
    assert.deepEqual(writes,["directory","prepare"]);
    await replacement.click();
    await page.waitForFunction(id=>{
      const d=document.getElementById("project-flow").delivery;
      return d?.eligible&&d.pins.mechanics?.id===id&&d.pins.pillars?.mechanics===id;
    },sample.alt);
    await dialog.waitFor({state:"hidden"});
    await review.click();
    await page.getByRole("dialog",{name:"交付预审",exact:true}).waitFor();
    assert.deepEqual(writes,["directory","prepare","select"]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({version:context.browser().version(),writes,eligible:true,errors}));
  }finally{await context.close();input.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1;input.close()});
