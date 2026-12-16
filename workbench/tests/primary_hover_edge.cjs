// ADR-0031. Use the shipped stylesheet without any live project, action handler or signing operation.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const path = require("node:path");

async function run() {
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  try {
    const page = await browser.newPage({viewport:{width:1520,height:930}});
    await page.setContent(`<body class="ls"><aside class="ls-summary"><section class="ls-delivery">
      <section id="delivery-owner"><button class="primary">确认所见版本并签认 H1</button>
        <button class="primary" disabled>导出此快照并下载</button></section>
      <dialog class="ls-inspection ls-review-dialog"><header><button>关闭交付预审</button></header><div class="ls-inspection-body">
        <div class="ls-review-next"><div class="ls-ai-repair"><button class="primary">AI 一键修订并预审</button></div></div>
      </div></dialog></section><button id="plain">普通操作</button></aside></body>`);
    await page.addStyleTag({path:path.resolve(__dirname,"../web/workspace.css")});
    const style = locator=>locator.evaluate(b=>{
      const s=getComputedStyle(b);
      return [s.backgroundColor,s.color,s.outlineStyle,s.boxShadow];
    });
    async function check(locator){
      await page.mouse.move(1400,850);
      const base=await style(locator);
      await locator.hover();
      const hover=await style(locator);
      console.log(await locator.innerText(),base[0],"->",hover[0],hover[1]);
      assert.equal(base[0],"rgb(36, 77, 140)");
      assert.equal(hover[0],"rgb(23, 58, 111)");
      assert.equal(hover[1],"rgb(255, 255, 255)");
      assert.notEqual(hover[3],"none");
      await page.mouse.move(1400,850);
      await page.keyboard.press("Tab");
      await locator.focus();
      const focus=await style(locator);
      assert.equal(focus[0],hover[0]);
      assert.notEqual(focus[2],"none");
    }
    await check(page.locator("#delivery-owner .primary:enabled"));
    const disabled=page.locator(".primary:disabled"),before=await style(disabled);
    await disabled.hover();
    assert.deepEqual(await style(disabled),before);
    await page.locator("#plain").hover();
    assert.equal((await style(page.locator("#plain")))[0],"rgb(235, 237, 240)");
    await page.locator("dialog").evaluate(d=>d.showModal());
    await check(page.locator(".ls-ai-repair button"));
  } finally {await browser.close();}
}
run().catch(error=>{console.error(error);process.exitCode=1;});
