// ADR-0031/35. Exercise the paired Studio controls and delay only the isolated fixture.
const assert=require("node:assert/strict");
const animation=locator=>locator.evaluate(el=>getComputedStyle(el).animationName);
async function spinning(button){
  assert.ok(await button.isDisabled());
  assert.equal(await button.getAttribute("aria-busy"),"true");
  assert.equal(await animation(button.locator("svg")),"ls-refresh-spin");
}
async function restored(button){
  assert.ok(await button.isEnabled());
  assert.notEqual(await animation(button.locator("svg")),"ls-refresh-spin");
}

exports.catalog=async(page,button)=>{
  const selector='**/api/projects/artifacts/list';
  const notice=page.locator('.ls-summary-tip[data-channel=catalog]');
  assert.equal(await notice.count(),0);
  const release=Promise.withResolvers();
  await page.route(selector,async route=>{
    await release.promise;
    await route.continue();
  },{times:1});
  try{
    await button.click();
    await spinning(button);
    assert.equal(await page.locator(".ls-refresh-prompt").count(),0);
    assert.equal(await notice.count(),0);
  }finally{release.resolve()}
  await notice.getByText("项目成果已刷新").waitFor();
  await restored(button);
  assert.equal(await notice.locator("svg circle").evaluate(el=>getComputedStyle(el).fill),"rgb(21, 150, 91)");
  assert.equal(await notice.evaluate(el=>el.getAnimations()[0].effect.getTiming().delay),5000);
  await page.route(selector,route=>route.fulfill({status:400,json:{error:{code:"artifact_changed",message:"Changed"}}}),{times:1});
  await button.click();
  await notice.locator(".lucide-circle-x").waitFor();
  await restored(button);
  await button.click();
  await notice.getByText("项目成果已刷新").waitFor();
  await restored(button);
};

exports.review=async(page,button,i)=>{
  const notice=page.locator('.ls-summary-tip[data-channel=evidence][data-tone=running]');
  await notice.waitFor();
  assert.match(await notice.innerText(),i===0?/正在刷新原型三问/:/正在刷新 GDD 核验/);
  await spinning(button);
  assert.equal(await animation(notice),"none");
  assert.equal(await animation(notice.locator("svg")),"ls-refresh-spin");
  if(i===0){
    // Hold the actual review past the ordinary five-second notice lifetime.
    await page.waitForFunction(start=>performance.now()-start>5500,await page.evaluate(()=>performance.now()));
    await spinning(button);
    assert.ok(await notice.isVisible());
  }
};
exports.finished=async(page,button)=>{
  const notice=page.locator('.ls-summary-tip[data-channel=evidence][data-tone=success]');
  await notice.waitFor();
  assert.match(await notice.innerText(),/支柱评审已刷新/);
  await restored(button);
};
