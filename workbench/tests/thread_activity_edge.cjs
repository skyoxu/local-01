// ADR-0031/35. Exercise native navigation, project and recent rows, and reload.
const {chromium}=require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const assert=require("node:assert/strict");
const input=require("node:readline").createInterface({input:process.stdin});
const stream=input[Symbol.asyncIterator]();
async function run(){
  const sample=JSON.parse((await stream.next()).value);
  const browser=await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page=await browser.newPage({viewport:{width:1500,height:920}});
  page.setDefaultTimeout(10000);
  const at=s=>page.locator(s), errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  const thread=name=>at('.ls-inside button[title="'+name+'"]');
  const recent=at('.ls-recent').filter({hasText:"Anchor"});
  const inside=at('.ls-inside .ls-item').filter({hasText:"Anchor"});
  const timeline=at("#project-chat-timeline");
  const badge=(row,kind)=>row.locator('.ls-thread-status[data-status="'+kind+'"]');
  const settled=()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  try{
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at('.ls-folder button[title="Harbor"]').click();
    await thread("Anchor").click();
    await timeline.getByText("Anchor",{exact:true}).first().waitFor();
    assert.equal(await at(".ls-thread-status").count(),0);
    const sizes=await inside.locator("button:not(:first-child)").evaluateAll(buttons=>buttons.map(b=>{
      const box=b.getBoundingClientRect(),svg=b.querySelector("svg").getBoundingClientRect();
      return [svg.width,svg.height,box.width,box.height];
    }));
    assert.deepEqual(sizes,[[16,16,26,27],[16,16,26,27]]);
    await at("#project-chat-text").fill("One delayed reply");
    await at("#project-chat-send").click();
    await timeline.getByText(/Working on the sample/).last().waitFor();
    assert.equal(await at(".ls-thread-status").count(),0);
    await thread("Neighbor").click();
    await timeline.getByText("Neighbor",{exact:true}).first().waitFor();
    for(const row of [inside,recent])await badge(row,"running").waitFor();
    assert.equal(await at(".ls-thread-status").count(),2);
    assert.equal(await badge(inside,"running").evaluate(e=>getComputedStyle(e,"::before").animationName),"ls-thread-spin");
    await at('.ls-folder button[title="Clock"]').click();
    await at('.ls-folder[aria-current=true] button[title="Clock"]').waitFor();
    await badge(recent,"running").waitFor();
    process.stdout.write("switched\n");
    await stream.next();
    for(const row of [inside,recent])await badge(row,"unread").waitFor();
    assert.equal(await badge(inside,"unread").evaluate(e=>getComputedStyle(e,"::before").backgroundColor),"rgb(22, 119, 237)");
    await settled();
    await page.reload({waitUntil:"commit"});
    await badge(recent,"unread").waitFor();
    await recent.getByRole("button").click();
    await timeline.getByText(/Finished the sample/).last().waitFor();
    await at(".ls-thread-status").first().waitFor({state:"hidden"});
    await thread("Neighbor").click();
    await timeline.getByText("Neighbor",{exact:true}).first().waitFor();
    await settled();
    await page.reload({waitUntil:"commit"});
    await timeline.getByText("Neighbor",{exact:true}).first().waitFor();
    assert.equal(await at(".ls-thread-status").count(),0);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({edge:browser.version(),sizes,spinner:true,blue:true,persisted:true,cleared:true}));
  }catch(e){
    console.error(errors,await at(".ls-item").evaluateAll(items=>items.map(i=>[i.innerText,i.getAttribute('aria-current'),i.querySelector('.ls-thread-status')?.dataset.status])),(await at("body").innerText()).slice(-480));
    throw e;
  }finally{input.close();await browser.close()}
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1})
