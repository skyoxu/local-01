// AD-8, ADR-0035. Paired isolated Edge. Exercise the actual Studio controls.
const {readFileSync} = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample = JSON.parse(readFileSync(0, "utf8"));

async function run() {
  const options = {channel:"msedge", headless:true, chromiumSandbox:true};
  const viewport = {width:1540,height:960};
  const browser = sample.profile ? null : await chromium.launch(options);
  const context = browser ? await browser.newContext({viewport})
    : await chromium.launchPersistentContext(sample.profile, {...options, viewport});
  const errors = [], sideEffects = [], history = [];
  let stage = sample.stage, page, priorCursor, reopenedWithoutSelection = false, verifiedAnswers = 0;
  try {
    context.setDefaultTimeout(9000);
    context.on("page", tab => tab.on("pageerror", error => errors.push(error.message)));
    context.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (/\/(send|resume|run|retry|control|replace|design-flow|gds-adapter|fork|revise|reuse|hook)$/.test(path))
        sideEffects.push(path);
      if (path.endsWith("/execution/events")) {
        const body = request.postDataJSON();
        if (body.project_id === sample.project && !body.task_id && !body.operation_id && !body.before)
          history.push({request, cursor:body.cursor});
      }
    });
    async function savedCursor() {
      return page.evaluate(() => {
        const {workspace, active} = studioNavigation();
        return Number(localStorage.getItem("local01.executionCursor." + workspace + "." + active + api.cacheScope));
      });
    }
    async function beforeRecovery() {
      priorCursor = await savedCursor();
      assert.ok(priorCursor > 0);
      history.length = 0;
    }
    const at = selector => page.locator(selector);
    const chat = id => at("#project-chat" + id);
    const button = name => page.getByRole("button", {name,exact:true});
    const tab = name => page.getByRole("tab", {name:new RegExp(name)});
    const saved = async () => {
      await page.waitForFunction(() => !Object.keys(sessionStorage).some(k => k.startsWith("local01.unsaved.")));
      assert.equal(await chat("-discard-local").isVisible(), false);
    };
    const value = async (id, text) => {
      await page.waitForFunction(([id,text]) => document.getElementById("project-chat"+id)?.value === text, [id,text]);
    };
    async function select(id) {
      await page.waitForFunction(id => typeof globalThis.studioNavigation === "function" && studioNavigation().thread === id &&
        !document.getElementById("project-chat-threads").disabled, id);
    }
    async function pair(file, automatic=false) {
      page = await context.newPage();
      await page.goto(file,{waitUntil:"commit"});
      await at("#live-studio .ls-nav").waitFor();
      await at(".ls-folder button[title=Harbor]").waitFor();
      if (!automatic) await at(".ls-folder button[title=Harbor]").click();
      await select(sample.stage === "port" ? sample.other : sample.main);
      assert.match(await at("#connection").innerText(), /已连接 · 本机/);
    }
    async function checkQuestion() {
      await select(sample.main);
      await chat("-children").waitFor();
      const card = chat("-child-timeline").locator("[data-task-id]").filter({hasText:"Confirm public scope?"});
      await card.waitFor();
      const task = await card.getAttribute("data-task-id");
      assert.match(task,/^[a-f0-9]{32}$/);
      const timeline = chat("-child-timeline");
      await timeline.getByText("Focus on solo games",{exact:true}).waitFor();
      await timeline.getByText("Separate idea",{exact:true}).waitFor();
      const earlier = timeline.getByRole("button",{name:"查看更早的回答"});
      await earlier.click();
      await timeline.getByText("Explore topic 1",{exact:true}).waitFor();
      const answers = await timeline.locator("[data-operation-id]").evaluateAll(rows=>rows.map(r=>r.dataset.operationId));
      assert.deepEqual(answers,[...Array.from({length:12},(_,i)=>"topic-"+(i+1)),"answered"]);
      verifiedAnswers = answers.length;
      assert.equal(await earlier.count(),0);
      assert.match(await chat("-fixed-input").innerText(), /公开研究/);
      assert.match(await chat("-fixed-input").innerText(), new RegExp(task.slice(0,8)));
      await value("-child-text","My pending answer");
      await value("-text","My main draft");
      assert.equal(await chat("-mode-label").isVisible(),false);
      assert.equal(await tab("Public scope").getAttribute("aria-selected"),"true");
      assert.equal(await chat("-resume-warning").isVisible(),false);
      await saved();
    }

    reopenedWithoutSelection = ["restart","port"].includes(sample.stage);
    await pair(sample.bootstrap[0], reopenedWithoutSelection);
    if (sample.stage === "switch") {
      stage = "default summary and first question";
      await at(".ls-summary").waitFor();
      await button("子智能体").click();
      await tab("Harbor brief").click();
      await chat("-child-timeline").getByText("Who plays this game?", {exact:true}).waitFor();
      await chat("-child-text").fill("A keeper");
      await chat("-discussion").click();
      await value("-child-text","");
      await chat("-child-text").fill("Discuss the harbor");
      await saved();
      await page.reload();
      stage = "discussion after reload";
      await value("-child-text","Discuss the harbor");
      await chat("-discussion").click();
      await value("-child-text","A keeper");
      stage = "completed child pinned discussion";
      await tab("Completed sample").click();
      await value("-child-text","Pinned");
      assert.match(await chat("-child-pins").innerText(),new RegExp(sample.pin));
      await button("子智能体").click();
      await at(".ls-summary").waitFor();
      stage = "panel keeps the selected tab and preserves every child";
      await button("子智能体").click();
      await tab("Public scope").waitFor();
      assert.equal(await tab("Completed sample").getAttribute("aria-selected"),"true");
      assert.equal(await tab("Completed sample").count(),1);
      await saved();
      stage = "explicitly restore the selected child from the tab strip";
      await button("子智能体").click();
      await button("子智能体").click();
      await tab("Completed sample").click();
      await value("-child-text","Pinned");
      assert.equal(await tab("Completed sample").getAttribute("aria-selected"),"true");
      await button("子智能体").click();
      await saved();
      await page.reload();
      stage = "all tabs still available";
      await at(".ls-summary").waitFor();
      await button("子智能体").click();
      await tab("Public scope").click();
      assert.equal(await tab("Completed sample").count(),1);
      await chat("-child-text").fill("My pending answer");
      await chat("-text").fill("My main draft");
      await saved();
      stage = "same project another conversation";
      await at('.ls-inside button[title="Another chat"]').click();
      await select(sample.other);
      await value("-text","");
      await at(".ls-summary").waitFor();
      assert.match(await chat("-pins").innerText(),new RegExp(sample.pin));
      await at('.ls-inside button[title="分支-Same title"]').click();
      await select(sample.branch);
      await value("-text","");
      assert.equal(await chat("-children-list").locator("button").count(),0);
      assert.equal(await chat("-pins").isVisible(),false);
      stage = "foreign project and missing native session";
      await beforeRecovery();
      await at(".ls-folder button[title=Clock]").click();
      await value("-text","Clock only");
      await chat("-resume-warning").getByText(/原生会话已失效/).waitFor();
      assert.equal(await at(".ls-summary").isVisible(),false);
      assert.equal(await chat("-replace").isVisible(),true);
      const folder = at(".ls-folder button[title=Harbor]");
      if (await folder.getAttribute("aria-expanded") === "true") await folder.click();
      await folder.click();
      await select(sample.branch);
      await at('.ls-inside[aria-label="Harbor 的会话"] button[title="Same title"]').click();
      stage = "return from another project";
      await checkQuestion();
      await tab("Harbor brief").click();
      await value("-child-text","A keeper");
      await tab("Public scope").click();
      await saved();
    } else if (sample.stage === "refresh") {
      await checkQuestion();
      stage = "explicit exit, collapsed right column and stale page";
      await chat("-text").fill("");
      await chat("-mode-toggle").click();
      await chat("-mode-design").click();
      await chat("-right-close").click();
      await saved();
      await page.reload();
      await select(sample.main);
      await chat("-mode-label").waitFor();
      assert.equal(await at(".ls-summary").isVisible(),false);
      assert.equal(await chat("-children").isVisible(),false);
      const extra = page.waitForEvent("popup");
      await page.evaluate(() => {window.open("/")});
      const stale = await extra;
      await stale.locator("#project-chat-mode-label").waitFor();
      const writing = r => r.url().endsWith("/chat/view") && r.request().postDataJSON().thread_id === sample.main &&
        r.request().postDataJSON().view;
      stage = "confirm original exit on server";
      const exit = page.waitForResponse(r => writing(r)?.mode === "chat");
      await chat("-mode-exit").click();
      const accepted = await exit;
      assert.equal(accepted.status(),200);
      const current = await accepted.json();
      assert.equal(current.view.mode,"chat");
      await saved();
      stage = "stale tab edit at older revision";
      const denial = stale.waitForResponse(r => writing(r)?.drafts?.some(d => d.text === "Stale edit"));
      await stale.locator("#project-chat-text").fill("Stale edit");
      const refused = await denial;
      assert.ok(refused.request().postDataJSON().revision < current.revision);
      assert.equal(refused.status(),409);
      assert.equal((await refused.json()).error.code,"operation_conflict");
      await stale.locator("#project-chat-note").getByText(/刷新/).waitFor();
      assert.equal(await stale.locator("#project-chat-text").inputValue(),"Stale edit");
      await stale.close();
      await page.reload();
      await select(sample.main);
      assert.equal(await chat("-mode-label").isVisible(),false);
      await value("-text","");
      stage = "open collapsed original instance";
      await button("子智能体").click();
      await value("-child-text","My pending answer");
      await chat("-text").fill("My main draft");
      await saved();
      await beforeRecovery();
      await page.reload();
      await checkQuestion();
    } else if (sample.stage === "reopen") {
      await checkQuestion();
      await beforeRecovery();
      await page.close();
      await pair(sample.bootstrap[1],true);
      await checkQuestion();
      reopenedWithoutSelection = true;
    } else {
      if (sample.stage === "port") {
        await at(".ls-summary").waitFor();
        await value("-text", "");
        assert.match(await chat("-pins").innerText(),new RegExp(sample.pin));
      } else {
        assert.equal(sample.stage,"restart");
        await checkQuestion();
      }
    }
    stage = "verified task event cursor subscription";
    const task = sample.stage === "port" ? sample.priorTask : await chat("-child-timeline").locator("[data-task-id]").filter({
      hasText:"Confirm public scope?"}).getAttribute("data-task-id");
    const selection = await page.evaluate(() => {
      const {projects,active,thread} = studioNavigation();
      return {selectedProject:active, selectedThread:thread, firstProject:projects[0].navigation.project_id,
        port:Number(location.port)};
    });
    await page.waitForRequest(req => req.url().endsWith("/execution/events") &&
      req.postDataJSON()?.project_id === selection.selectedProject && req.postDataJSON().cursor > 0);
    const snapshotIndex = history.findIndex(item => item.cursor === undefined);
    assert.ok(snapshotIndex >= 0);
    const snapshot = await (await history[snapshotIndex].request.response()).json();
    const first = history[snapshotIndex + 1];
    assert.ok(first?.cursor > 0);
    assert.equal(first.request.frame(), page.mainFrame());
    const entry = snapshot.tasks.find(row => row.task.task_id === task);
    assert.ok(entry && entry.task.project_id === selection.selectedProject);
    const checkpoint = entry.task.gds.checkpoint.id;
    assert.equal(entry.task.gds.checkpoint.question, "Confirm public scope?");
    if (sample.stage === "restart") {
      await at('.ls-inside button[title="Another chat"]').click();
      await select(sample.other);
      await saved();
    }
    if (sample.stage === "port") {
      const replay = await (await first.request.response()).json();
      assert.equal(replay.cursor, snapshot.cursor);
      assert.ok(replay.events.some(row => row.task.task_id === task && row.cursor > first.cursor));
      await page.waitForFunction(cursor => api.recovery.get(studioNavigation().active).cursor === cursor, snapshot.cursor);
    }
    const savedThread = await page.evaluate(() => studioNavigation().thread);
    assert.deepEqual(sideEffects,[]);
    assert.deepEqual(errors,[]);
    console.log(JSON.stringify({version:context.browser().version(),stage:sample.stage,sideEffects,errors,
      snapshotCursor:snapshot.cursor, firstCursor:first.cursor, priorCursor, savedCursor:await savedCursor(),
      task, checkpoint, savedThread, reopenedWithoutSelection, verifiedAnswers, ...selection}));
  } catch (error) {
    const diagnostic = page && !page.isClosed() ? await page.evaluate(() => {
      const read = id => document.getElementById("project-chat-"+id)?.textContent?.slice(0,140);
      return {note:read("note"), warning:read("resume-warning"), right:document.getElementById("project-chat")?.dataset.right,
        tabs:read("children-list"), selected:read("child-title"), drafts:Object.keys(sessionStorage)
          .filter(k=>k.startsWith("local01.unsaved.")).length};
    }).catch(()=>null) : null;
    throw new Error(JSON.stringify({stage, errors, sideEffects, diagnostic})+"\n"+error.message);
  } finally {
    if (browser) await browser.close();
    else await context.close();
  }
}
run().catch(error=>{console.error(error.message);process.exitCode=1;});
