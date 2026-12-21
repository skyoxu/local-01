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
    const status=sample.partial||sample.oversized?'failed':'completed';
    const job=page.locator('.ls-evidence [data-job=mechanics][data-state='+status+']');
    await job.waitFor();
    await page.reload();
    await job.waitFor();
    assert.doesNotMatch(await page.locator('body').textContent(),/UNTRUSTED_DETAIL|REJECTED_CLAIM/);
    if(sample.oversized){
      async function checkNotice(card){
        await card.waitFor();
        const text=await card.innerText();
        assert.match(text,/256 KiB[\s\S]*精简/);
        assert.doesNotMatch(text,/mechanics_input_too_large/);
        assert.equal(await card.getByRole('button',{name:/重试|重新提取/}).count(),0);
      }
      await checkNotice(job);
      await page.getByRole('button',{name:'查看核验',exact:true}).click();
      await checkNotice(page.locator('dialog.ls-inspection[open] [data-job=mechanics]'));
    }else if(sample.partial){
      const preview=job.locator('details[data-mechanics-preview]');
      await preview.waitFor();
      if(!(await preview.evaluate(el=>el.open)))await preview.locator('summary').click();
      const shown=await preview.innerText();
      assert.match(shown,/恢复能量/);
      assert.match(shown,/隔离明细/);
      assert.equal(await preview.locator('[data-isolated-rows] li').count(),3);
      assert.equal(await preview.locator('[data-isolated-rows] li').first().getAttribute('value'),'3');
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
      const checks=modal.locator('.ls-prototype-grid');
      assert.equal(await checks.locator('[data-check]').count(),6);
      const overview=modal.locator('.ls-review-overview');
      const fits=el=>el.scrollWidth<=el.clientWidth+1;
      assert.ok(await overview.evaluate(fits));
      assert.ok(await checks.locator('[data-check]>span').evaluateAll(nodes=>
        nodes.length===6&&nodes.every(n=>n.scrollWidth<=n.clientWidth+1)));
      if(sample.excluded){
        assert.match(await modal.locator('.ls-inspection-heading').innerText(),/原型待验证 1 项/);
        const original=page.viewportSize();
        await page.setViewportSize({width:390,height:780});
        assert.ok(await overview.evaluate(fits),'narrow review must fit without horizontal scrolling');
        assert.ok(await overview.evaluate(el=>el.lastElementChild.getBoundingClientRect().top>=
          el.firstElementChild.getBoundingClientRect().bottom),'stack the two groups on narrow screens');
        await page.setViewportSize(original);
        assert.equal(await checks.locator('[data-tone=warning]').count(),1);
        assert.equal(await checks.locator('[data-tone=scoped]').count(),3);
        assert.equal(await checks.locator('[data-tone=observed]').count(),2);
        assert.match(await checks.locator('[data-check=B6]').innerText(),/待验证/);
        assert.match(await checks.locator('[data-check=B6]').innerText(),/持有和使用条件/);
        assert.match(await checks.locator('[data-check=B3]').innerText(),/已建模范围内通过/);
        assert.match(await modal.locator('[data-play-depth]').innerText(),/深度检查已遍历/);
        await inspect('data-play-unwitnessed',/转移规则 #4 .*无法满足 energy<=0/);
        await inspect('data-play-counters',/uses/);
        assert.equal(await modal.locator('[data-play-omitted]').count(),0);
      }else if(sample.incomplete){
        assert.match(await checks.innerText(),/已走通开局/);
        assert.match(await checks.innerText(),/已找到路径/);
        assert.equal(await checks.locator('[data-tone=warning]').count(),4);
        assert.match(await modal.locator('[data-play-progress]').innerText(),/3 \/ 4/);
        assert.match(await modal.innerText(),/首次使用前的取值 · charge/);
        await inspect('data-play-omitted',/转移规则 #4 · 读取时尚未赋值/);
      }else{
        assert.equal(await checks.locator('[data-tone=pass]').count(),6);
      }
      const graphRequests=[];
      page.on('request',request=>{if(request.url().endsWith('/api/kb/review'))graphRequests.push(request)});
      await modal.getByRole('tab',{name:'依赖关系图'}).click();
      const path=modal.getByRole('region',{name:'游玩路径'});
      await path.waitFor();
      const loop=path.locator('.lc-chart').first();
      await loop.getByText('下一轮',{exact:true}).waitFor();
      const nodes=loop.getByRole('button');
      assert.equal(await nodes.count(),4);
      const [a,b,c,d]=await nodes.evaluateAll(items=>items.map(item=>{
        const {x,y}=item.getBoundingClientRect();
        return {x,y};
      }));
      assert.ok(a.x<b.x && b.y<c.y && c.x>d.x && d.y>a.y);
      await nodes.nth(2).click();
      assert.match(await loop.locator('article').innerText(),/原稿 · 第 \d+ 行\s*查看反馈/);
      assert.equal(await loop.locator('.lc-arrow').count(),4);
      assert.match(await path.innerText(),sample.incomplete||sample.excluded?/已走通步骤 3 . 4/:/已走通步骤 3 . 3/);
      await path.getByRole('button',{name:/#2 · draw/}).click();
      await path.getByText('回到起始状态').waitFor();
      await path.locator('summary').first().click();
      assert.match(await path.locator('.lg-source').first().innerText(),/第 1 行\s*抽牌/);
      await path.getByText('定位明细').first().click();
      await modal.locator('.rg-anchor .rg-card').waitFor();
      assert.match(await modal.locator('.rg-anchor .rg-card').getAttribute('data-hint'),/^draw/);
      await modal.getByText('聚焦机制的 Capability').click();
      const map=modal.getByRole('region',{name:'Capability 与机制'});
      await map.waitFor();
      assert.equal(graphRequests.length,0);
      assert.equal(await map.getByText('匹配本版 Capability').isDisabled(),true);
      assert.match(await map.innerText(),/仅当前工作稿/);
      await map.getByRole('searchbox').fill('能量');
      await map.getByRole('button',{name:/触发 · turn/}).click();
      await modal.locator('.rg-anchor .rg-card[data-hint^=turn]').waitFor();
      await modal.getByRole('tab',{name:'GDD各阶段核验'}).click();
      const impact=await inspect('data-rule-impacts',/energy[\s\S]*写入[\s\S]*读取条件/);
      assert.ok((await impact.locator('button:enabled').count())>=2);
      const cycles=await inspect('data-play-cycles',/自环 · 有可达出口/);
      assert.match(await cycles.innerText(),/active/);
      assert.match(await cycles.innerText(),/可达示例 · active · energy=1/);
      assert.equal(await modal.locator('[data-mechanics-preview]').count(),0);
      const coverage=await inspect('data-source-coverage',/部分引用[\s\S]*未覆盖/);
      const hints=await inspect('data-boundary-hints',/试玩核对建议 · 2 个机制/);
      await hints.locator('details summary').filter({hasText:'能量'}).click();
      assert.match(await hints.innerText(),/正常操作[\s\S]*边界与例外[\s\S]*暂无对应的已核实原文[\s\S]*持续后果/);
      await coverage.locator('[data-coverage="uncovered"] button').first().click();
      const source=page.getByRole('dialog',{name:'核对与修订原文'});
      await source.locator('textarea,pre').first().waitFor();
      const original=await source.locator('textarea,pre').first().evaluate(el=>el.value||el.textContent);
      assert.match(original,/能量初始为零/);
      await source.getByRole('button',{name:'关闭原文',exact:true}).click();
      await source.waitFor({state:'hidden'});
    }
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),status,reload:true}));
  }finally{await browser.close();input.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
