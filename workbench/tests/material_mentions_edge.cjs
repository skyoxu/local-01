// AD-6/8/9, ADR-0031/35. Exercise the paired Studio with no non-local browser requests.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const input = require("node:readline").createInterface({input:process.stdin});
const stream = input[Symbol.asyncIterator]();
const next = async () => JSON.parse((await stream.next()).value);

async function run() {
  const sample = await next();
  const context = await chromium.launchPersistentContext(sample.profile,{channel:"msedge",chromiumSandbox:true,
    headless:true,viewport:{width:1540,height:980}});
  const page = await context.newPage(), errors=[];
  page.on("pageerror", e=>errors.push(e.message));
  page.setDefaultTimeout(10000);
  await context.route("**/*", route=>{
    const url = new URL(route.request().url());
    if (url.protocol==="file:" || url.hostname==="127.0.0.1") return route.continue();
    errors.push("Unexpected request");
    return route.abort();
  });
  const chat = suffix=>page.locator("#project-chat"+suffix);
  const field = chat("-text");
  const settled = ()=>page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
  const goal = "请查证公开资料中 tide 周期是多少？ ";
  async function pick(text, expected) {
    await field.fill(text+"@");
    const option = chat('-mentions [role="option"]');
    await option.first().waitFor();
    assert.equal(await option.count(),1);
    const pin = await option.getAttribute("data-version");
    if (expected) assert.equal(pin,expected);
    else {
      assert.match(await option.innerText(),/公开来源/);
      assert.ok((await option.innerText()).includes(sample.source));
      assert.notEqual(pin,sample.report);
    }
    await field.press("Enter");
    await chat("-pins button").waitFor();
    assert.equal(await field.inputValue(),text);
    await settled();
    return pin;
  }
  async function submit(text, reason) {
    await field.fill(text);
    await settled();
    const pending = page.waitForResponse(r=>r.url().endsWith("/api/projects/chat/send"));
    await chat("-send").click();
    const body = await (await pending).json();
    if (reason) {
      assert.equal(body.error?.code,reason);
      assert.equal(await field.inputValue(),text);
      assert.equal(await chat("-pins button").count(),1);
    } else {
      assert.equal(body.error,undefined);
      assert.equal(body.turn.text,text);
      assert.equal(body.turn.kind,"design");
    }
  }
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title="Harbor"]').click();
    await page.waitForFunction(id=>globalThis.studioNavigation?.()?.active===id &&
      !document.getElementById("project-chat-threads").disabled,sample.harbor);
    await chat("-mode-toggle").click();
    await chat("-mode-design").click();
    await settled();
    await pick("创建简报 ",sample.report);
    await submit(goal,"artifact_changed");
    await chat("-pins button").click();
    await settled();
    const pin = await pick(goal);
    await submit("创建简报并"+goal,"design_target_required");
    console.log("preserved");
    await next();
    await submit(goal);
    for (const side of ["-timeline","-child-timeline"]) {
      const row = chat(side).locator('[data-material-outcome="read"]');
      const visible = await row.innerText();
      assert.ok(visible.includes(sample.source));
      assert.match(visible,/Tide turns every 12 hours/);
      assert.doesNotMatch(visible,/control the locks/);
    }
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),pin,private_draft_preserved:true,mixed_draft_preserved:true}));
  } catch (error) {
    console.error(error, errors, (await chat("-note").innerText({timeout:500}).catch(()=>"")));
    process.exitCode=1;
  } finally {
    await context.close();
    input.close();
  }
}
run().catch(e=>{console.error(e);input.close();process.exitCode=1});
