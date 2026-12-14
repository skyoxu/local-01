// AD-7/8/9, ADR-0031/35. Use the existing paired Studio and a disposable isolated profile.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const input = require("node:readline").createInterface({input:process.stdin});
const stream = input[Symbol.asyncIterator]();
async function next(stage) {
  if (stage) console.log(stage);
  return JSON.parse((await stream.next()).value);
}

async function run() {
  const sample = await next();
  const context = await chromium.launchPersistentContext(sample.profile, {channel:"msedge", chromiumSandbox:true,
    headless:true, viewport:{width:1540,height:980}});
  const page = await context.newPage();
  page.setDefaultTimeout(9000);
  const errors = [], responses = [], outcomes = [];
  let phase = "pair";
  page.on("pageerror", e => errors.push(e.message));
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.protocol === "file:" || url.hostname === "127.0.0.1") return route.continue();
    errors.push("Unexpected non-local browser request");
    return route.abort();
  });
  const chat = suffix => page.locator("#project-chat" + suffix);
  const ready = () => page.waitForFunction(id => globalThis.studioNavigation?.()?.active === id &&
    !document.getElementById("project-chat-threads").disabled,sample.harbor);
  const settled = () => page.waitForFunction(() => !Object.keys(sessionStorage).some(k => k.startsWith("local01.unsaved.")));
  async function send(text, denial, prefix="") {
    const field = chat(prefix+"-text");
    if (denial === "restricted_request") {
      const refused = page.waitForResponse(r => r.url().endsWith("/api/projects/chat/view") && r.status() === 403);
      await field.fill(text);
      const code = (await (await refused).json()).error.code;
      assert.equal(code,denial);
      await chat("-note").filter({hasText:"草稿含受限内容"}).waitFor();
      assert.equal(await field.inputValue(),text);
      responses.push(code);
      await field.fill("");
      await settled();
      return;
    }
    await field.fill(text);
    await settled();
    const pending = page.waitForResponse(r => r.url().endsWith("/api/projects/chat/send"));
    await chat(prefix+"-send").click();
    const result = await pending;
    const body = await result.json();
    responses.push(body.error?.code || result.status());
    if (denial) {
      assert.equal(body.error?.code,denial);
      assert.equal(await field.inputValue(),text);
      await field.fill("");
      await settled();
    } else {
      assert.equal(result.status(),200,body.error?.code);
      assert.equal(body.turn.kind,"design");
    }
  }
  async function check(text,status,pattern) {
    phase = status;
    await send(text);
    const selector = '[data-material-outcome="'+status+'"]';
    for (const timeline of [chat("-timeline"),chat("-child-timeline")]) {
      const row = timeline.locator(selector);
      await row.waitFor();
      const value = await row.innerText();
      assert.match(value,pattern);
      assert.doesNotMatch(value,/source_id|operation_id|secret.txt|<script>/);
      if (["read","saved"].includes(status)) {
        assert.ok(value.includes(sample.source));
        assert.match(value,/Tide turns every 12 hours/);
      } else assert.doesNotMatch(value,/已保存|来源 https:/);
    }
    outcomes.push(status);
  }
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await page.locator('.ls-folder button[title="Harbor"]').click();
    await ready();
    phase = "manual";
    assert.equal(await page.locator("#material-dialog").count(),0);
    await send(sample.source,"manual_material_denied");
    await send("download "+sample.source,"manual_material_denied");
    await send("核实公开 tide 资料 https://github.com/denied.txt","restricted_request");
    await send("核实公开 tide 资料 https://example.org/run.exe","restricted_request");
    await next("manual");
    await chat("-mode-toggle").click();
    const actions = await chat("-mode-options").locator("button").allTextContents();
    assert.deepEqual(actions,["上传 TXT","开始GDD创作","公开领域研究"]);
    await chat("-mode-design").click();
    await settled();
    const goal = "请核实公开资料，港口谜题中的 tide 周期是多少？ ";
    await check(goal+sample.source,"read",/仅读取，未保存文件/);
    assert.equal(await chat("-child-upload").getAttribute("title"),"上传 TXT");
    await send("download "+sample.source,"manual_material_denied","-child");
    await next("read");
    await check(goal+"关卡评审需要保留原文。 "+sample.source,"saved",/已保存至项目 downloads\/harbor.txt/);
    await next("save");
    await check(goal+"https://service.local/restricted.txt","refused",/查证被拒绝.*公开 HTTPS/);
    await next("refused");
    await check(goal+sample.missing,"failed",/获取失败.*未保存文件/);
    await next("failed");
    phase = "reopen";
    await page.reload();
    await ready();
    await chat("-timeline").locator('[data-material-outcome="failed"]').waitFor();
    assert.equal(await chat("-timeline").locator("[data-material-outcome]").count(),4);
    await next("reopen");
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({browser:context.browser().version(),outcomes,responses,actions,child:"TXT only"}));
  } catch (error) {
    const notes = await Promise.all(["-guide-note","-note","-child-note","-timeline","-child-timeline"].map(
      suffix => chat(suffix).textContent({timeout:500}).catch(()=>"")));
    console.error(phase,error,errors,notes.map(s=>s.slice(-250)));
    process.exitCode=1;
  } finally {
    await context.close();
    input.close();
  }
}
run().catch(error=>{console.error(error);input.close();process.exitCode=1});
