// AD-4, ADR-0033. Exercise the actual controls with isolated, synthetic receipts.
const {readFileSync,writeFileSync} = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");

async function run() {
  const file = readFileSync(0, "utf8");
  const browser = await chromium.launch({channel:"msedge", headless:true, chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:960}});
  const errors = [], external = [];
  page.on("request",r=>{if(r.url().startsWith("http://example.org/"))external.push(r.url())});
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
    // ADR-0041. Research keeps the same guide and checkpoint controls as design.
    const card=page.locator(".chat-guide-shell > #project-chat-guide + #project-chat-checkpoint");
    await card.waitFor();
    await chat("guide-close").click();
    assert.ok(await card.isHidden() && await chat("guide").isHidden());
    await chat("mode-toggle").click();
    await chat("guide-show").click();
    assert.ok(await card.isVisible() && await chat("guide").isVisible());
    for(let i=2;i<=6;i++){
      const settled=page.waitForResponse(r=>r.url().endsWith("/execution/resume"));
      await actions.getByRole("button",{name:i===2?"确认并开始公开搜索":"继续",exact:true}).click();
      await settled;
      if(i===2) {
        // ADR-0035. Only the active label animates, including when the child panel is closed.
        const label=actions.locator("strong[data-working]");

        await label.waitFor();
        assert.equal(await label.innerText(),"正在处理，可以继续聊天");
        // A queued title can be replaced by a running one between browser reads.
        const motion=async expected=>page.waitForFunction(names=>{
          const node=document.querySelector(".chat-actions strong[data-working]");
          return node && getComputedStyle(node).animationName===names[0] &&
            getComputedStyle(node,"::after").animationName===names[1];
        },expected);
        await page.emulateMedia({reducedMotion:"no-preference"});
        await motion(["workbench-sheen","workbench-dots"]);
        await page.waitForFunction(()=>{
          const back=Array.from(document.querySelectorAll(".chat-actions button")).find(b=>b.textContent==="返回普通聊天");
          return back && getComputedStyle(back).animationName==="none";
        });
        await page.emulateMedia({reducedMotion:"reduce"});
        await motion(["none","none"]);
        await page.emulateMedia({reducedMotion:"no-preference"});
        writeFileSync(new URL("motion-checked",file),"ok");
      }
      if(i<6) await wait("example.com/game/"+i);
      await actions.locator("strong[data-working]").waitFor({state:"detached"});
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
    const raw="Unlisted [item](http://example.org/a%40b?x=1#topic).";
    const verifyReturn=async()=>{
      const text=await chat("timeline").innerText();
      assert.ok(text.includes("Synthetic discussion reply"));
      assert.ok(text.includes(raw));
      assert.ok(text.lastIndexOf("Final synthesis")>text.indexOf("Synthetic discussion reply"));
    };
    await verifyReturn();
    await actions.getByRole("button",{name:"Complete Research"}).click();
    const report=chat("timeline").locator("article[data-result-task] pre.source-text");
    await report.waitFor();
    await actions.getByText("公开研究已完成",{exact:true}).waitFor();
    await verifyReturn();
    await page.reload({waitUntil:"commit"});
    await report.waitFor();
    await actions.getByText("公开研究已完成",{exact:true}).waitFor();
    await verifyReturn();
    assert.ok((await report.innerText()).includes(raw));
    assert.equal(await report.locator("a").count(),0);
    assert.deepEqual(external,[]);
    assert.equal(await chat("text").inputValue(),"Keep this draft");
    assert.equal(messages.filter(m=>m[0]==="send").length,2);
    assert.deepEqual(errors,[]);
    console.log("PASS Edge: working motion, reduced motion, paused discussion, cancellation, explicit synthesis and retained draft.");
  } catch (error) {
    console.error(String(error),errors, (await chat("timeline").innerText()).slice(-500),await chat("note").textContent());
    if (await chat("child-timeline").isVisible()) console.error((await chat("child-timeline").innerText()).slice(-500));
    process.exitCode = 1;
  } finally { await browser.close(); }
}
run().catch(error=>{console.error(error.message);process.exitCode=1;});
