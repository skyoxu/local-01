// AD-4, ADR-0033. Exercise the actual controls with isolated, synthetic receipts.
const {readFileSync} = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");

async function run() {
  const file = readFileSync(0, "utf8");
  const browser = await chromium.launch({channel:"msedge", headless:true, chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:960}});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(10000);
  const chat = id => page.locator("#project-chat-"+id);
  const say = async (text, child=false) => {
    const prefix = child ? "child-" : "";
    await chat(prefix+"text").fill(text);
    await chat(prefix+"send").click();
  };
  const wait = text => chat("timeline").getByText(text, {exact:false}).first().waitFor();
  try {
    await page.goto(file, {waitUntil:"commit"});
    await page.locator("#live-studio .ls-nav").waitFor();
    await page.locator(".ls-folder button[title=Harbor]").click();
    await chat("mode-toggle").click();
    await chat("mode-research").click();
    const actions=page.locator(".chat-actions");
    const messages=[];
    page.on("response", async r=>{
      if (r.url().endsWith("/chat/send") || r.status()>=400) messages.push([r.url().split("/").pop(),r.status()]);
    });
    await say("Fictional tide clock");
    await wait("待确认的公开检索主题");
    for(let i=2;i<=6;i++){
      const settled=page.waitForResponse(r=>r.url().endsWith("/execution/resume"));
      await say("C");
      await settled;
      if(i<6) await wait("example.com/game/"+i);
    }
    await actions.getByText(/公开研究已暂停/).waitFor();
    await say("那继续第六步");
    const repeat=actions.getByRole("button",{name:"重新搜索并继续第 6 步"});
    await repeat.waitFor();
    await actions.getByText(/已定位到原研究第 6 步/).waitFor();
    page.once("dialog",d=>d.dismiss());
    await repeat.click();
    assert.equal(messages.length,1);
    await say("我想了解研究内容");
    await wait("Synthetic discussion reply");
    await repeat.waitFor();
    await chat("text").fill("Keep this draft");
    page.once("dialog",d=>d.accept());
    await repeat.click();
    await wait("Final synthesis");
    assert.equal(await chat("text").inputValue(),"Keep this draft");
    assert.equal(messages.filter(m=>m[0]==="send").length,2);
    assert.deepEqual(errors,[]);
    console.log("PASS Edge: paused discussion, cancellation, explicit synthesis and retained draft.");
  } catch (error) {
    console.error(String(error),errors, (await chat("timeline").innerText()).slice(-500),await chat("note").textContent());
    if (await chat("child-timeline").isVisible()) console.error((await chat("child-timeline").innerText()).slice(-500));
    process.exitCode = 1;
  } finally { await browser.close(); }
}
run().catch(error=>{console.error(error.message);process.exitCode=1;});
