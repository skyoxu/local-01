// ADR-0031/35. Real Edge, production navigation, no focus or scroll changes from assertions.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const sample=JSON.parse(require("node:fs").readFileSync(0,"utf8"));
async function run(){
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1480,height:940}});
  const errors=[],proof={};
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(6500);
  const at=s=>page.locator(s);
  const main=at("#project-chat-timeline"),child=at("#project-chat-child-timeline");
  const thread=name=>at('.ls-inside button[title="'+name+'"]');
  const tab=name=>page.getByRole("tab",{name:new RegExp(name)});
  const frames=()=>page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))));
  const bottom=async (node,text,label)=>{
    await node.getByText(new RegExp("End "+text)).last().waitFor();
    await frames();
    const [height,area,top]=await node.evaluate(n=>[n.scrollHeight,n.clientHeight,n.scrollTop]);
    assert.ok(height>area+300 && area>0,label+" not overflowing "+[height,area,top]);
    proof[label]=height-area-top;
  };
  const up=async node=>{await node.evaluate(n=>n.scrollTop=35);await frames()};
  const saved=()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await thread("Anchor").click();
    await bottom(main,"Latest","mainOpen");
    await at("#studio-children-toggle").click();
    await tab("Design").click();
    await bottom(child,"Discussion Design","childOpen");
    await up(main);await up(child);
    await tab("Scope").click();
    await bottom(child,"Discussion Scope","switchTab");
    assert.ok(await main.evaluate(n=>n.scrollTop<100),"switching a child moved main");
    await up(child);
    await saved();
    await page.reload({waitUntil:"commit"});
    await bottom(child,"Discussion Scope","childReload");
    await bottom(main,"Latest","mainReload");
    await page.setViewportSize({width:1340,height:720});
    await frames();
    await bottom(main,"Latest","mainResize");
    await bottom(child,"Discussion Scope","childResize");
    await up(child);await up(main);
    await page.waitForResponse(r=>r.url().endsWith("/api/projects/chat/history"));
    await frames();
    for(const node of [main,child]) assert.ok(await node.evaluate(n=>n.scrollTop<100),"poll moved history");
    await at("#studio-children-toggle").click();
    await child.waitFor({state:"hidden"});
    await at("#studio-children-toggle").click();
    await bottom(child,"Discussion Scope","reopenChild");
    await thread("Neighbor").click();
    await bottom(main,"Neighbor","neighbor");
    await up(main);
    await thread("Anchor").click();
    await bottom(child,"Discussion Scope","returnChild");
    await bottom(main,"Latest","returnMain");
    await up(child);await up(main);await saved();
    await at('.ls-folder button[title="Clock"]').click();
    await bottom(main,"Another project","switchProject");
    const harbor=at('.ls-folder button[title="Harbor"]');
    if(await harbor.getAttribute("aria-expanded")==="true")await harbor.click();
    await harbor.click();
    await bottom(child,"Discussion Scope","projectChild");
    await bottom(main,"Latest","projectMain");
    // ADR-0035. Every entry reflects actual panel state after navigation, not its own click history.
    const links=main.locator("button.chat-child-open");
    const check=async selected=>{
      assert.equal(await links.count(),2);
      for (const [index,name] of ["Design","Scope"].entries()) {
        const button=links.nth(index), expanded=selected===name;
        assert.equal(await button.getAttribute("aria-expanded"),String(expanded));
        assert.equal(await button.getAttribute("aria-label"),expanded?"关闭子会话":"打开子会话");
        assert.equal(await button.getAttribute("title"),await button.getAttribute("aria-label"));
      }
    };
    await check("Scope");
    await links.first().click();
    await bottom(child,"Discussion Design","switchByMessage");
    await check("Design");
    const draft="Keep a local child draft";
    await at("#project-chat-child-text").fill(draft);
    await links.first().click();
    await child.waitFor({state:"hidden"});
    await check(null);
    await links.first().click();
    await child.waitFor();
    assert.equal(await at("#project-chat-child-text").inputValue(),draft);
    await check("Design");
    await tab("Scope").click();
    await check("Scope");
    await at("#project-chat-right-close").click();
    await child.waitFor({state:"hidden"});
    await check(null);
    await links.last().click();
    await child.waitFor();
    await check("Scope");
    await at("#studio-summary-toggle").click();
    await child.waitFor({state:"hidden"});
    await check(null);
    await links.last().click();
    await child.waitFor();
    await check("Scope");
    assert.deepEqual(errors,[]);
    assert.ok(Object.values(proof).every(gap=>Math.abs(gap)<=1),JSON.stringify(proof));
    console.log(JSON.stringify(proof));
  }catch(error){
    console.error(error,proof,errors,await page.getByRole("tab").allTextContents());
    process.exitCode=1;
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
