const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const errors=[], attempts=[];
  page.setDefaultTimeout(10000);
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{
    if(r.url().endsWith("/execution/retry-evidence"))attempts.push(r.postDataJSON());
  });
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title=Harbor]').click();
    const button=page.getByRole("button",{name:"重新核验已保存的回包"});
    page.once("dialog",dialog=>dialog.dismiss());
    await button.click();
    assert.deepEqual(attempts,[]);
    page.once("dialog",dialog=>dialog.accept());
    await button.click();
    const done=page.locator('.ls-evidence [data-job=mechanics][data-state=completed]');
    await done.waitFor();
    await page.locator('.ls-evidence [data-job=pillars][data-state=completed]').waitFor();
    await page.reload();
    await done.waitFor();
    assert.equal(attempts.length,1);
    assert.equal(attempts[0].task_id,sample.task);
    assert.equal(attempts[0].confirm_recheck,true);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),original:true,reload:true,pillars:true}));
  }catch(error){
    console.error((await page.locator(".ls-summary").allTextContents()).join("").slice(0,280),errors);
    throw error;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
