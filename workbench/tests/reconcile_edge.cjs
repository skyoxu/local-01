// AD-8, ADR-0035. Real paired Edge and native CLI discovery of the isolated service.
const {readFileSync} = require("node:fs");
const {createHash} = require("node:crypto");
const {execFileSync} = require("node:child_process");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample = JSON.parse(readFileSync(0, "utf8"));

function cli(command, name, ...args) {
  return JSON.parse(execFileSync(sample.python,
    ["-B", "-X", "utf8", "-m", "workbench", "--workspace", sample.workspace, command, name, ...args],
    {encoding:"utf8", windowsHide:true, timeout:18000, env:{...process.env, LOCALAPPDATA:sample.workspace}}));
}

const body = version => "# Harbor puzzle\nGate opens at tide " + version + ".";
const digest = text => createHash("sha256").update(text).digest("hex");

async function verifySelected(page, selection, revision) {
  const article = page.locator('.ls-artifacts article[data-version="' + selection.version + '"]');
  const preview = article.getByLabel("版本原文");
  await preview.waitFor();
  assert.equal(await preview.textContent(), body(revision));
  assert.equal(digest(await preview.textContent()), selection.digest);
  return article.getAttribute("data-version");
}

async function selectRevision(page, project, original) {
  const revision = original ? 2 : 1;
  const list = page.locator(".ls-artifacts");
  const button = name => page.getByRole("button", {name, exact:true});
  for (const section of ["#project-view", "#project-chat-action-material"]) {
    if (!await page.locator(section).evaluate(node => node.open))
      await page.locator(section + " > summary").click();
  }
  const text = body(revision);
  if (original) await page.locator("#gdd-edit-source").selectOption(original.design);
  await page.locator("#txt-file").setInputFiles({name:"Harbor.txt", mimeType:"text/plain", buffer:Buffer.from(text)});
  const saving = page.waitForResponse(r => r.url().endsWith("/projects/intake"));
  await button("保存 TXT").click();
  const response = await saving;
  assert.equal(response.status(), 200);
  const saved = await response.json();
  assert.equal(saved.project_id, project);
  assert.equal(saved.revision, revision);
  assert.equal(saved.source.text, text);
  assert.equal(saved.source.edit_source_id, original?.design);
  await page.locator("#intake-message").getByText("已保存原始素材。").waitFor();
  await page.locator("#project-view > summary").click();
  if (!await list.isVisible()) await button("对话摘要").click();
  if (await list.locator("article").isVisible()) await button("全部版本").click();
  await button("刷新成果目录").click();
  const entry = list.locator('button.ls-artifact[data-sha256="' + digest(text) + '"]');
  await entry.waitFor();
  const version = await entry.getAttribute("data-version");
  const reading = page.waitForResponse(r => r.url().endsWith("/artifacts/read") &&
    r.request().postDataJSON().version_id === version);
  await entry.click();
  const {artifact} = await (await reading).json();
  assert.equal(artifact.base_revision, revision);
  assert.equal(artifact.version_id, version);
  assert.equal(artifact.source_id, original?.design ?? null);
  assert.equal(artifact.markdown, text);
  const selection = {version, design:artifact.design_id, digest:digest(text), parent:artifact.source_id};
  assert.equal(await verifySelected(page, selection, revision), version);
  return selection;
}

async function run() {
  const browser = await chromium.launch({channel:"msedge", headless:true, chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:960}});
  const rows = [], errors = [], controls = [];
  let stage = "pair";
  try {
    page.setDefaultTimeout(10000);
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", request => {
      if (request.url().endsWith("/execution/control")) {
        const {task_id,operation_id,action,generation} = request.postDataJSON();
        controls.push({task_id,operation_id,action,generation});
      }
    });
    await page.goto(sample.bootstrap, {waitUntil:"commit"});
    await page.locator("#live-studio .ls-nav").waitFor();
    assert.match(await page.locator("#connection").innerText(),/已连接 · 本机/);
    for (const [name, project] of Object.entries(sample.projects)) {
      const before = name.endsWith("Before"), research = name.startsWith("Research");
      const cliStops = name === "ResearchAfter", cliRecovers = name === "ChatAfter";
      const start = controls.length;
      stage = name + " open";
      await page.locator(".ls-folder button[title=" + name + "]").click();
      await page.waitForFunction(id => studioNavigation().active === id &&
        !document.getElementById("project-chat-mode-toggle").disabled, project);
      const versions = [];
      if (cliRecovers) {
        stage = name + " select V1";
        versions.push(await selectRevision(page, project));
      }
      stage = name + " send";
      if (research) {
        await page.locator("#project-chat-mode-toggle").click();
        await page.locator("#project-chat-mode-research").click();
      }
      await page.locator("#project-chat-text").fill("Public tide puzzle " + name);
      const [response] = await Promise.all([
        page.waitForResponse(r => r.url().endsWith("/chat/send")),
        page.locator("#project-chat-send").click(),
      ]);
      assert.equal(response.status(), 200);
      const {turn} = await response.json();
      const task = turn.task.task_id, operation = turn.operation_id, revision = turn.task.base_revision;
      const audit = () => cli("events",name,"--cursor","0","--task-id",task);
      const history = () => cli("chat-history",name,"--operation-id",operation).turn;
      const control = (verb,generation) => cli(verb,name,task,operation,"--generation",String(generation),
        ...(verb === "recover-task" ? ["--check-only"] : []));
      const log = page.locator(research ? "#project-chat-child-timeline" : "#project-chat-timeline");
      if (research && !await log.isVisible())
        await page.locator("#project-chat-timeline").getByRole("button",{name:"打开子会话",exact:true}).click();
      const card = log.locator('[data-task-id="' + task + '"]');
      const button = label => card.getByRole("button",{name:label,exact:true});
      stage = name + " stop";
      const stop = research ? button("停止任务") : page.locator('#project-chat-send[data-action="stop"]:enabled');
      await stop.waitFor();
      if (!research) assert.equal(await button("停止任务").count(),0);
      const initial = audit(), session = initial.task.session_id;
      assert.equal(initial.task.status, before ? "session_ready" : "running");
      let preview;
      if (cliStops) {
        assert.equal(control("stop-task",0).status,"stopping");
      } else {
        if (name === "ChatAfter") {
          stage = name + " revise and select V2 during V1 streaming";
          assert.equal(initial.project_revision, 1);
          assert.equal(revision, 1);
          versions.push(await selectRevision(page, project, versions[0]));
          const selected = audit();
          assert.equal(selected.project_revision, 2);
          assert.equal(selected.cursor, initial.cursor);
          assert.equal(selected.task.status, "running");
          assert.equal(selected.task.base_revision, 1);
          stage = name + " focus during live preview";
          const stream = log.getByText(/^Streaming/);
          await stream.waitFor();
          await stop.focus();
          const first = (await stream.textContent()).length;
          await page.waitForFunction(length => [...document.querySelectorAll("#project-chat-timeline .project-chat-content")]
            .some(p => p.textContent.startsWith("Streaming") && p.textContent.length > length), first);
          const focus = await stop.evaluate(node => node === document.activeElement);
          preview = {before:first,after:(await stream.textContent()).length,focus};
          assert.equal(focus, true);
          await page.keyboard.press("Enter");
        } else {
          await stop.click();
          if (research) await button("确认停止").click();
        }
      }
      stage = name + " paused";
      const action = before ? "重试原任务" : "核对原结果";
      await button(action).waitFor();
      assert.equal(await button(before ? "核对原结果" : "重试原任务").isVisible(),false);
      const paused = audit();
      assert.equal(paused.task.diagnostic,before ? "dispatch_not_sent" : "stopped_outcome_unknown");
      assert.equal(paused.task.run.stop_checkpoint.cursor,initial.cursor);
      assert.equal(paused.task.run.stop_checkpoint.session_id,session);
      assert.equal(history().task.status,"paused");
      stage = name + " reconcile";
      if (cliRecovers) {
        assert.equal(paused.project_revision, 2);
        await verifySelected(page, versions[1], 2);
        assert.equal(control("recover-task",0).status,"completed");
        assert.equal(history().reply,"Verified late reply " + name);
      } else {
        await button(action).click();
      }
      const expected = research ? "Confirm public scope?" : "Verified late reply " + name;
      await log.getByText(expected,{exact:true}).first().waitFor();
      const final = audit(), status = research ? "awaiting_answer" : "completed";
      assert.equal(final.task.status,status);
      assert.equal(final.task.run.generation,Number(before));
      for (const {task:current} of [initial,paused,final,history()]) {
        assert.equal(current.project_id,project);
        assert.equal(current.operation_id,operation);
        assert.equal(current.task_id,task);
        assert.equal(current.base_revision,revision);
        assert.equal(current.session_id,session);
      }
      if (cliRecovers) {
        assert.equal(final.project_revision, 2);
        await verifySelected(page, versions[1], 2);
      }
      stage = name + " replay";
      assert.equal(control("stop-task",Number(before)).status,status);
      assert.equal(control("recover-task",Number(before)).status,status);
      const replay = cli("events",name,"--task-id",task,"--cursor",String(final.cursor));
      assert.equal(replay.events.length,0);
      assert.equal(replay.cursor,final.cursor);
      const observed = controls.slice(start);
      assert.deepEqual(observed.map(c => c.action),[...cliStops ? [] : ["stop"], ...cliRecovers ? [] : [before ? "retry_unsent" : "reconcile"]]);
      assert.ok(observed.every(c => c.task_id === task && c.operation_id === operation && c.generation === 0));
      const selectedAfterReplay = cliRecovers ? await verifySelected(page, versions[1], 2) : undefined;
      rows.push({name,project,operation,task,revision,session,status,initialCursor:initial.cursor,
        versions:cliRecovers ? versions : undefined,selectedAfterReplay,
        stoppedCursor:paused.cursor,finalCursor:final.cursor,diagnostic:paused.task.diagnostic,
        cliStops,cliRecovers,preview,edgeControls:observed,replayedEvents:replay.events.length});
    }
    assert.deepEqual(errors,[]);
    process.stdout.write(JSON.stringify(rows));
  } catch (error) {
    const note = await page.locator("#project-chat-note").textContent({timeout:500}).catch(() => "");
    console.error(stage, errors, note, error.message);
    process.exitCode = 1;
  } finally {
    await browser.close();
  }
}
run().catch(error => {console.error(error.message); process.exitCode=1;});
