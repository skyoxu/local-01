// ADR-0047. Only Synthetic Harbor is paired. Never click a mutation or a delivery action.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
async function run(){
  const sample=JSON.parse((await input[Symbol.asyncIterator]().next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1560,height:970}});
  const errors=[];
  page.setDefaultTimeout(9000);
  page.on("pageerror",e=>errors.push(e.message));
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title=Harbor]').click();
    const status=sample.partial?'failed':'completed';
    const job=page.locator('.ls-evidence [data-job=mechanics][data-state='+status+']');
    await job.waitFor();
    await page.reload();
    await job.waitFor();
    assert.doesNotMatch(await page.locator('body').textContent(),/UNTRUSTED_DETAIL|REJECTED_CLAIM/);
    if(sample.partial){
      const preview=job.locator('details[data-mechanics-preview]');
      await preview.waitFor();
      if(!(await preview.evaluate(el=>el.open)))await preview.locator('summary').click();
      const shown=await preview.innerText();
      assert.match(shown,/恢复能量/);
      assert.doesNotMatch(shown,/REJECTED_CLAIM|UNTRUSTED_DETAIL|弃牌洗回|出牌/);
      assert.equal(await preview.locator('button,a,input').count(),0);
    }else{
      await page.getByRole('button',{name:'查看核验',exact:true}).click();
      const modal=page.locator('dialog.ls-inspection[open]');
      await modal.waitFor();
      assert.match(await modal.innerText(),/原型可执行性/);
      async function inspect(key,pattern){
        const group=modal.locator('details['+key+']');
        await group.waitFor();
        if(!(await group.evaluate(el=>el.open)))await group.locator('summary').first().click();
        assert.match(await group.innerText(),pattern);
        return group;
      }
      const impact=await inspect('data-rule-impacts',/energy[\s\S]*写入[\s\S]*读取条件/);
      assert.ok((await impact.locator('button:enabled').count())>=2);
      const cycles=await inspect('data-play-cycles',/自环 · 有可达出口/);
      assert.match(await cycles.innerText(),/active/);
      assert.equal(await modal.locator('[data-mechanics-preview]').count(),0);
    }
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),status,reload:true}));
  }finally{await browser.close();input.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
