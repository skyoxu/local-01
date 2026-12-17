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
