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
    page.on("dialog",dialog=>{errors.push("native dialog");dialog.dismiss()});
    const prompt=page.locator("[data-mechanics-prompt]");
    await button.click();
    await prompt.getByRole("button",{name:"取消",exact:true}).click();
    assert.deepEqual(attempts,[]);
    await page.getByRole("button",{name:"查看核验",exact:true}).click();
    const modal=page.locator("dialog.ls-inspection[open]");
    if(sample.repair){
      const refresh=page.waitForResponse(r=>r.url().endsWith("/execution/check-gdd"));
      await modal.getByRole("button",{name:"重新核验",exact:true}).click();
      await modal.getByRole("button",{name:"确认刷新",exact:true}).click();
      assert.equal((await refresh).status(),200);
      await page.locator('[data-check-stage="G3"][data-status="pass"]').waitFor();
      await page.getByRole("button",{name:"查看核验",exact:true}).click();
    }
    const header=modal.locator(".ls-inspection-heading");
    await header.waitFor();
    assert.match(await header.innerText(),/需要重新核验/);
    assert.doesNotMatch(await modal.innerText(),/等待本版核验完成/);
    await header.getByRole("button",{name:"重新核验",exact:true}).waitFor();
    let release;
    const gate=new Promise(resolve=>{release=resolve});
    await page.route("**/execution/retry-evidence",async route=>{await gate;await route.continue()},{times:1});
    await modal.getByRole("button",{name:"重新核验已保存的回包"}).click();
    await modal.locator("[data-mechanics-prompt] button.primary").click();
    await modal.waitFor({state:"hidden"});
    const running=page.locator(".ls-summary-tip[data-channel=evidence][data-tone=running]");
    const check=page.locator('.ls-check-heading button[aria-label="重新核验"]');
    const focus=page.locator('button[aria-label="刷新原型三问"]');
    await running.filter({hasText:/提取/}).waitFor();
    assert.ok(await check.isDisabled());
    assert.ok(await button.isDisabled());
    if(await focus.count())assert.ok(await focus.isDisabled());
    release();
    if(sample.repair){
      const correcting=running.filter({hasText:/正在修正/});
      await correcting.waitFor();
      await page.reload();
      await correcting.waitFor();
      await page.waitForTimeout(5200);
      assert.ok(await correcting.isVisible());
      assert.ok(await check.isDisabled());
      assert.ok(await focus.isDisabled());
      console.log("correcting");
    }
    const done=page.locator('.ls-evidence [data-job=mechanics][data-state=completed]');
    await done.waitFor();
    const review=running.filter({hasText:/正在(自动)?评审六类设计支柱/});
    await review.waitFor();
    assert.doesNotMatch(await review.innerText(),/三问/);
    assert.ok(await check.isDisabled());
    await page.reload();
    await review.waitFor();
    assert.ok(await check.isDisabled());
    assert.equal(await review.evaluate(el=>getComputedStyle(el).animationName),"none");
    console.log("reviewing");
    await page.locator('.ls-evidence [data-job=pillars][data-state=completed]').waitFor();
    await running.waitFor({state:"hidden"});
    await page.locator(".ls-summary-tip[data-tone=success]").filter({hasText:/六类支柱评审已完成/}).waitFor();
    await page.waitForFunction(()=>document.querySelector(".ls-check-heading .ls-refresh:enabled"));
    await page.reload();
    await done.waitFor();
    if(sample.repair)await done.locator('[data-correction="'+(sample.prior+1)+'"]').waitFor();
    assert.equal(attempts.length,1);
    assert.equal(attempts[0].task_id,sample.task);
    assert.equal(attempts[0].confirm_recheck,true);
    assert.equal(attempts[0].confirm_correction,true);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),original:!sample.repair,correction:sample.repair,prior:sample.prior,reload:true,pillars:true}));
  }catch(error){
    console.error((await page.locator(".ls-summary").allTextContents()).join("").slice(0,280),errors);
    throw error;
  }finally{await browser.close();input.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
