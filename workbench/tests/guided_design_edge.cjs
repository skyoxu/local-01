// AD-8/9, ADR-0035. Exercise only the production Studio controls in an ephemeral Edge profile.
const input = require("node:readline").createInterface({input:process.stdin});
const messages = input[Symbol.asyncIterator]();
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");


async function run() {
  const sample = JSON.parse((await messages.next()).value);
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:980}});
  const at = selector => page.locator(selector);
  const chat = id => at("#project-chat" + id);
  const checkpointReply=async text=>{
    const card=page.locator("#project-chat-checkpoint");
    await card.locator("textarea").fill(text);
    await card.getByRole("button",{name:"提交答复",exact:true}).click();
  };
  const child = chat("-timeline");
  const errors = [], calls = [];
  let stage = "pair", point, plot;
  const measure = async phase => {
    process.stdout.write(phase+"\n");
    const cursor=Number((await messages.next()).value);
    assert.ok(cursor>0);
    await page.waitForFunction(value=>{
      const {workspace,active}=studioNavigation();
      return Number(localStorage.getItem("local01.executionCursor."+workspace+"."+active+api.cacheScope))===value;
    },cursor);
    return {cursor,requests:calls.length,plot,...point};
  };
  page.setDefaultTimeout(12500);
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (/\/(send|resume|run|retry|control|replace|check-gdd|gdd-focus|design-flow|gds-adapter|fork|hook)$/.test(path)) calls.push(path);
  });
  page.on("response", async response => {
    if (!response.url().endsWith("/api/projects/chat/history")) return;
    const data = await response.json().catch(()=>null);
    for (const turn of data?.turns || []) {
      const a = turn.activity;
      if (a?.gds?.workflow_id==="gds-create-narrative" && a.status==="awaiting_answer")
        plot={task:a.task_id,checkpoint:a.gds.checkpoint.id,input:a.gds.checkpoint.branch_input};
      if (a?.gds?.mode !== "guided-ux" || a.status !== "awaiting_answer") continue;
      point={thread:turn.thread_id,task:a.task_id,operation:a.operation_id,session:a.session_id,
        checkpoint:a.gds.checkpoint.id,question:a.gds.checkpoint.question,
        branchInput:a.gds.checkpoint.branch_input,uxAnswers:a.gds.checkpoint.ux_answers,
        answers:(a.replies||[]).map(x=>({operation:x.operation_id,text:x.text}))};
    }
  });
  const saved = async () => {
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    assert.equal(await chat("-discard-local").isVisible(),false);
  };
  const mode = async value => {
    await chat("-mode-toggle").click();
    await chat("-mode-"+value).click();
    await saved();
  };
  const send = async (text, side="") => {
    await chat(side+"-text").fill(text);
    await saved();
    await chat(side+"-send").click();
  };

  const options = async (id,n) => {
    await page.waitForFunction(([id,n])=>document.getElementById(id)?.options.length===n,[id,n]);
    return at("#"+id).inputValue();
  };
  const artifact = async text => {
    if ([sample.plot,"Other dial."].includes(text)) {
      await page.waitForFunction(n=>document.getElementById("rule-check-source").options.length===n &&
        document.getElementById("rule-checks").evidence?.save_evidence?.jobs?.every(job=>job.state==="completed"),
        text===sample.plot?1:2);

    }
    await child.locator("pre").filter({hasText:text}).first().waitFor();
    assert.equal(await chat("-children").isVisible(),false);
  };
  const wait = async text => child.getByText(text,{exact:false}).first().waitFor();
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if (await folder.getAttribute("aria-expanded")==="true") await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id &&
      !document.getElementById("project-chat-threads").disabled,sample.project);
    await mode("design");
    stage="missing prerequisites";
    await send("Create UX");
    assert.match(await chat("-guide-note").innerText(),/请先保存/);
    await send("Create GDD");
    await chat("-guide-note").filter({hasText:"创建简报"}).waitFor();
    assert.match(await chat("-guide-note").innerText(),/创建简报/);
    assert.equal(calls.length,0);
    const actions = page.getByRole("region",{name:"创作操作"});
    const press = label => actions.getByRole("button",{name:label,exact:true}).click();
    const createBrief = async (title,text) => {
      await send(title);
      await child.getByText(/选择「采纳简报」/).first().waitFor();
      await press("采纳简报");
      await artifact(text);
    };
    stage="single brief";
    const stageRow = id => at('#project-flow li[data-step="'+id+'"]');
    await chat("-text").fill("");
    await saved();
    await stageRow("draft").click();
    await actions.getByText(/编写 GDD 之前/).waitFor();
    await press("返回游戏简报");
    assert.equal(calls.length,0);
    await press("创建游戏简报");
    await press("采纳简报");
    await artifact("One room");
    const brief=await options("guide-brief",1);
    assert.equal(brief.length,64);
    assert.equal(await at("#guide-brief-row").isVisible(),false);
    await actions.getByRole("button",{name:"开始编写 GDD"}).waitFor();
    const box = await actions.boundingBox();
    assert.ok(box.y>0 && box.y+box.height<page.viewportSize().height);
    if (process.env.LOCAL01_PREVIEW) await page.screenshot({path:process.env.LOCAL01_PREVIEW});
    const countBefore = calls.length;
    await press("返回游戏简报");
    await at(".ls-artifacts button[data-version='"+brief+"']").waitFor();
    await press("查看简报");
    await at(".ls-artifacts article[data-version='"+brief+"']").waitFor();
    await at(".ls-artifacts").getByText("全部版本",{exact:true}).click();
    await press("返回设计稿");
    await stageRow("brief").press("Enter");
    await stageRow("draft").click();
    assert.equal(calls.length,countBefore);
    await press("开始编写 GDD");
    await artifact(sample.plot);
    const draft=await options("guide-draft",1);
    assert.equal(draft.length,64);
    assert.equal(await at("#guide-draft-row").isVisible(),false);
    stage="saved GDD";
    await at('#project-flow [data-step=draft][data-status=done]').waitFor();
    const snapshot=await at("#rule-checks").evaluate(el=>{
      const saved=el.evidence.save_evidence;
      const job=saved.jobs.find(j=>j.kind==="mechanics");
      return {version:saved.version_id,ready:saved.mechanics_ready,issues:saved.prototype?.analysis?.issues,
        sameResult:!!job?.result_id&&job.result_id===saved.mechanics?.result_id,dispatches:job?.dispatches};
    });
    if(sample.triggerOnly){
      assert.deepEqual(snapshot,{version:draft,ready:false,issues:[{code:"core_action_missing"}],sameResult:true,dispatches:1});
      const step=at('#project-flow [data-step=mechanics][data-status=answer]');
      await step.waitFor();
      assert.match(await step.getAttribute("aria-label"),/已提取，待核对/);
      assert.deepEqual(errors,[]);
      process.stdout.write(JSON.stringify(snapshot));
      return;
    }
    assert.deepEqual(snapshot,{version:draft,ready:true,issues:[],sameResult:true,dispatches:1});
    await at('#project-flow [data-step=mechanics][data-status=done]').waitFor();
    await actions.locator(".action-go").filter({hasText:"核对视觉与交互"}).waitFor();
    assert.match(await chat("-guide-text").innerText(),/下一步 · 核对视觉与交互/);
    assert.doesNotMatch(await actions.innerText(),/开始编写 GDD/);
    stage="multiple briefs";
    const main=at(".ls-inside .ls-item[aria-current=true] button").first();
    const originTitle=await main.getAttribute('title');
    const reopen=async()=>{
      await at(".ls-inside .ls-item button").filter({hasText:originTitle}).first().click();
      await chat("-mode-label").waitFor();
      await options("guide-draft",2);
    };
    const startChat=async()=>{
      await page.getByRole("button",{name:"新建会话 · Harbor",exact:true}).click();
      await chat("-mode-label").waitFor({state:"hidden"});
      await mode("design");
    };
    await startChat();
    await createBrief("Create brief B","Two rooms");
    assert.equal(await options("guide-brief",2),"");
    const count=calls.length;
    await stageRow("draft").click();
    await send("Create GDD B");
    const dialog=page.getByRole("dialog",{name:"使用哪份游戏简报？"});
    await dialog.waitFor();
    assert.equal(await at("#guide-brief-row").isVisible(),false);
    await dialog.locator(".ls-version-list[aria-busy=false]").waitFor();
    assert.equal(await dialog.locator("[data-version]").count(),2);
    assert.equal(calls.length,count);
    await dialog.locator("[data-version='"+brief+"']").click();
    await dialog.waitFor({state:"hidden"});
    assert.equal(await at("#guide-brief").inputValue(),brief);
    await press("另建一版 GDD");
    await actions.getByText(/草稿或引用已保留/).waitFor();
    assert.equal(await chat("-text").inputValue(),"Create GDD B");
    assert.equal(calls.length,count);
    await chat("-text").fill("");
    await saved();
    const allow=page.waitForEvent("dialog").then(async confirm=>{
      assert.match(confirm.message(),/独立版本/);
      await confirm.accept();
    });
    await Promise.all([allow,press("另建一版 GDD")]);
    await artifact("Other dial.");
    stage="original conversation";
    await reopen();
    await stageRow("brief").click();
    await press("切换简报");
    await dialog.locator("[data-version='"+brief+"']").click();
    await dialog.waitFor({state:"hidden"});
    await stageRow("draft").click();
    assert.equal(await options("guide-draft",2),"");
    stage="select original draft";
    const chooseDraft = page.getByRole("dialog",{name:"使用哪份 GDD？"});
    assert.equal(await at("#guide-draft-row").isVisible(),false);
    assert.doesNotMatch(await at("#guide-draft").textContent(),/请选择.*GDD/);
    const beforePick=calls.length;
    await send("Create narrative");
    await chooseDraft.waitFor();
    await chooseDraft.locator(".ls-version-list[aria-busy=false]").waitFor();
    assert.equal(await chooseDraft.locator("button[data-version]").count(),2);
    await chooseDraft.getByRole("button",{name:"取消"}).click();
    assert.equal(await at("#guide-draft").inputValue(),"");
    assert.equal(await chat("-text").inputValue(),"Create narrative");
    await chat("-send").click();
    await chooseDraft.locator("[data-version='"+draft+"']").click();
    await chooseDraft.waitFor({state:"hidden"});
    assert.equal(await chat("-text").inputValue(),"Create narrative");
    assert.equal(calls.length,beforePick);
    await chat("-text").fill("");
    await saved();
    await chat("-guide-text").getByText(/影响/).first().waitFor();
    assert.match(await chat("-guide-text").innerText(),/承诺/);
    stage="switch empty design views";
    const readPins = async () => page.evaluate(() => Object.fromEntries(["brief","draft"].map(slot => {
      const node=document.getElementById("guide-"+slot);
      return [slot,{version_id:node.value,sha256:node.dataset.digest}];
    })));
    const original=await readPins();
    assert.equal(original.brief.version_id,brief);
    assert.equal(original.draft.version_id,draft);
    for (const item of Object.values(original)) assert.match(item.sha256,/^[a-f0-9]{64}$/);
    await saved();
    const atSwitch=calls.length;
    await startChat();
    for (const slot of ["brief","draft"]) {
      const id="guide-"+slot;
      assert.equal(await options(id,2),"");
      const other=(await at("#"+id+" option").evaluateAll(nodes=>nodes.map(n=>n.value)))
        .find(key=>key && key!==original[slot].version_id);
      if (slot === "brief") {
        await stageRow("draft").click();
        await press("另建一版 GDD");
        await dialog.locator("[data-version='"+other+"']").click();
        await dialog.waitFor({state:"hidden"});
      } else {
        await press("切换设计稿");
        await chooseDraft.locator("[data-version='"+other+"']").click();
        await chooseDraft.waitFor({state:"hidden"});
      }
    }
    await saved();
    const alternate=await readPins();
    await reopen();
    const returned=await readPins();
    assert.deepEqual(returned,original);
    assert.equal(await chat("-text").inputValue(),"");
    const switchRequests=calls.length-atSwitch;
    assert.equal(switchRequests,0);
    await send("Create narrative");
    await wait("Plot 1?");
    stage="parallel UX";
    await stageRow("direction").click();
    await page.waitForFunction(id=>document.getElementById("project-flow").readProgress(studioNavigation().active)?.version===id,draft);
    await press("开始视觉与交互设计");
    const answers=["Rotate dial","Show time first","Disable while rotating","Flash when locked"];
    let before, after;
    for (const [i,[step,label]] of Object.entries(sample.labels).entries()) {
      stage="UX "+step;
      await wait(label+" Check "+step+"?");
      if (i===1) {
        before=await measure("before");
        assert.deepEqual(before.answers.map(x=>x.text),[answers[0]]);
        assert.deepEqual(before.uxAnswers,{actions:answers[0]});
        assert.equal(before.branchInput.members[0].version_id,draft);
        assert.equal(before.branchInput.brief.version_id,brief);
        assert.deepEqual(before.plot.input.members,before.branchInput.members);
        point=plot=null;
        await page.reload();
        await wait(label+" Check "+step+"?");
        after=await measure("after");
        assert.deepEqual(await readPins(),original);
        assert.deepEqual(after,before);
      }
      await checkpointReply(answers[i]);
    }
    stage="UX pair";
    await artifact("DESIGN.md");
    await artifact("EXPERIENCE.md");
    assert.equal(await child.getByRole("button",{name:"在主会话继续"}).count(),0);
    await chat("-next-action").filter({hasText:"继续设计任务"}).click();
    for (let i=1;i<=11;i++) {
      stage="plot "+i;
      await wait("Plot "+i+"?");
      await checkpointReply(i===11?"Exit workflow":"c");
    }
    stage="plot saved";
    await artifact("narrative-design.md");
    stage="reveal checks for equal revision drafts";
    const selectedSources=[];
    const prior=calls.length;
    for (const choice of [alternate.draft,original.draft]) {
      await stageRow("draft").click();
      await press("切换设计稿");
      await chooseDraft.locator("[data-version='"+choice.version_id+"']").click();
      await chooseDraft.waitFor({state:"hidden"});
      await saved();
      await page.waitForFunction(v=>document.querySelector(".ls-evidence")?.dataset.version===v,choice.version_id);
      const expected=choice.version_id===draft?1:2;
      await at("[data-prototype-focus]").getByText("experience answer "+expected,{exact:true}).waitFor();
      // AD-8, ADR-0031. Only the first GDD has a completed UX pair, even at equal revisions.
      assert.equal(await stageRow("direction").getAttribute("data-status")==="done",choice.version_id===draft);
      const task = await at("#rule-checks").evaluate(el=>el.evidence.save_evidence.jobs.find(j=>j.kind==="mechanics").task_id);
      await stageRow("mechanics").click();
      await at("#mechanics-agent-"+task+"[data-status=completed]").waitFor();
      assert.equal(await at("#project-view").evaluate(el=>el.open),false);
      await at("#project-chat-mechanism").getByRole("button",{name:"查看本版核验"}).click();
      await at("dialog[data-mechanisms][open]").waitFor();
      await page.keyboard.press("Escape");
      await at("#mechanics-agent-"+task).waitFor();
      selectedSources.push(await at("#rule-check-source").inputValue());
      assert.equal(await at("#guide-brief").inputValue(),brief);
    }
    assert.ok(selectedSources[0] && selectedSources[0]!==selectedSources[1]);
    assert.equal(selectedSources[1],before.branchInput.source_id);
    assert.equal(calls.length,prior);
    assert.deepEqual(errors,[]);
    process.stdout.write(JSON.stringify({brief,draft,mechanics:snapshot,selectedSources,prototypeBySource:true,before,after,original,alternate,returned,switchRequests,restoreRequests:after.requests-before.requests,
      operations:calls.length}));
  } catch(error) {
    const details=await Promise.all(["-note","-guide-note","-child-note","-actions","-child-timeline","-timeline"].map(
      id=>chat(id).textContent({timeout:500}).catch(()=>"")));
    const evidence=await page.evaluate(()=>{
      const flow=document.getElementById('project-flow'),saved=document.getElementById('rule-checks').evidence?.save_evidence;
      const step=flow.querySelector('[data-step=mechanics]');
      return {lamp:step?.dataset.status,label:step?.getAttribute("aria-label"),ready:saved?.mechanics_ready,
        jobs:saved?.jobs.map(j=>[j.kind,j.state,j.diagnostic,j.dispatches]),
        gate:saved?.prototype?.state,issues:saved?.prototype?.analysis?.issues?.slice(0,3),
        roots:flow.delivery?.roots?.map(r=>[r.version_id===saved?.version_id,r.pending_stage,r.prototype?.state]),
        dialog:document.querySelector('dialog[open]')?.innerText.slice(0,210)};
    }).catch(()=>null);
    throw new Error([stage,error,...errors,...details.map(d=>d.slice(-210)),JSON.stringify(evidence)].join("\n"));
  } finally {
    await browser.close();
  }
}
run().catch(e=>{console.error(e.message);process.exitCode=1;}).finally(()=>input.close());
