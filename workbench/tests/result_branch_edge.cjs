// AD-3 / AD-8. Only the user's explicit follow-up can send a message.
const {readFileSync} = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");

async function run() {
  const file = readFileSync(0, "utf8");
  const browser = await chromium.launch({channel:"msedge", headless:true, chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:960}});
  const errors = [], requests = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (/\/(send|resume|fork|run|retry|control|replace)$/.test(path)) requests.push(path.split("/").pop());
  });
  page.setDefaultTimeout(12000);
  const chat = id => page.locator("#project-chat-"+id);
  const timeline = chat("timeline");
  const result = timeline.locator("[data-branch-result]");
  try {
    await page.goto(file, {waitUntil:"commit"});
    await page.locator("#live-studio .ls-nav").waitFor();
    await page.locator(".ls-folder button[title=Harbor]").click();
    const fork = timeline.getByRole("button",{name:"从这份结果创建分支", exact:true});
    await fork.waitFor();
    assert.equal(await fork.getAttribute("title"),"从这份结果创建分支");
    assert.equal(await fork.locator("svg").count(),1);
    await fork.click();
    await result.waitFor();
    assert.match(await result.innerText(),/Frozen tide/);
    assert.equal(await timeline.locator("[data-result-task]").count(),0);
    assert.equal(await result.getByRole("button",{name:"复制",exact:true}).count(),1);
    assert.equal(await result.getByRole("button",{name:/分支/}).count(),0);
    await page.reload();
    await result.waitFor();
    assert.match(await result.innerText(),/Frozen tide/);
    assert.deepEqual(requests,["fork"]);
    await chat("text").fill("Discuss the tide");
    await chat("send").click();
    await timeline.getByText("Answer Discuss the tide",{exact:true}).waitFor();
    assert.deepEqual(requests,["fork","send"]);
    assert.equal(await result.count(),1);
    assert.ok((await timeline.innerText()).indexOf("Frozen tide") < (await timeline.innerText()).indexOf("Discuss the tide"));
    assert.deepEqual(errors,[]);
    console.log("PASS Edge: fork result, reload, no implicit send, explicit continuation.");
  } catch (e) {
    console.error(errors, requests, (await timeline.innerText({timeout:1000}).catch(()=>"")).slice(-450),
      await chat("branch-note").textContent({timeout:1000}).catch(()=>""));
    throw e;
  } finally {
    await browser.close();
  }
}
run().catch(e => {console.error(e); process.exitCode=1;});
