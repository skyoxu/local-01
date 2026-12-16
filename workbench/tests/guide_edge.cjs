// AD-8/9, ADR-0035. Exercise only the production Studio controls in an ephemeral Edge profile.
const {readFileSync} = require("node:fs");
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const sample = JSON.parse(readFileSync(0,"utf8"));

async function run() {
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1540,height:980}});
  const at = selector => page.locator(selector);
  const chat = id => at("#project-chat" + id);
  const child = chat("-child-timeline");
  const checkpointReply=async text=>{
    const card=page.locator("#project-chat-checkpoint");
    await card.locator("textarea").fill(text);
    await card.getByRole("button",{name:"提交答复",exact:true}).click();
  };
  const main = chat("-timeline");
  const tab = name => page.getByRole("tab",{name:new RegExp(name)});
  const button = name => page.getByRole("button",{name,exact:true});
  const errors = [], calls = [], reports = {};
  let stage = "pair", point, research, researchTurn;
  page.setDefaultTimeout(11000);
  page.on("pageerror", e => errors.push(e.message));
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (/\/(send|resume|run|retry|control|replace|design-flow|gds-adapter|fork|hook)$/.test(path)) calls.push(path);
  });
  page.on("response", async response => {
    if (!response.url().endsWith("/api/projects/chat/history")) return;
    const data = await response.json().catch(()=>null);
    for (const t of data?.turns || []) {
      const a = t.activity;
      if (a?.gds?.workflow_id === "gds-domain-research") { research = a; researchTurn = t.operation_id; }
      if (a?.gds?.mode === "guided" && a.status === "awaiting_answer") {
        point = {thread:t.thread_id,task:a.task_id,operation:a.operation_id,session:a.session_id,
          checkpoint:a.gds.checkpoint.id,question:a.gds.checkpoint.question,answers:(a.replies||[]).map(x=>x.operation_id),
          answerTexts:(a.replies||[]).map(x=>x.text),brief:a.gds.checkpoint.brief};
      }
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
  const wait = async text => child.getByText(text,{exact:true}).first().waitFor();
  const select = async name => {
    const folder=at(".ls-folder button[title="+name+"]");
    if (await folder.getAttribute("aria-expanded") === "true") await folder.click();
    await folder.click();
    await page.waitForFunction(id => studioNavigation().active === id &&
      !document.getElementById("project-chat-threads").disabled,sample.projects[name].project_id);
  };
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    await select("Harbor");
    stage="ordinary keyword and ambiguity";
    await send("Keyword brief");
    await main.getByText("Talk only Keyword brief",{exact:true}).waitFor();
    assert.equal(await chat("-mode-label").isVisible(),false);
    await page.getByRole("region",{name:"创作操作"}).getByRole("button",{name:"开始GDD创作"}).click();
    await page.getByRole("button",{name:"创建游戏简报",exact:true}).waitFor();
    assert.equal(await chat("-next-action").innerText(),"填写公开研究主题");
    await send("帮我设计");
    await main.getByText("Talk only 帮我设计",{exact:true}).waitFor();
    assert.equal(calls.length,2);
    await chat("-mode-exit").click();
    await saved();
    await mode("design");
    assert.equal(await chat("-next-action").innerText(),"填写公开研究主题");
    assert.match(await chat("-guide-text").innerText(),/^建议先进行公开研究/);
    await send("先不要生成简报，只讨论核心循环 One idea only");
    await main.getByText("Talk only 先不要生成简报，只讨论核心循环 One idea only",{exact:true}).waitFor();
    assert.equal(await chat("-mode-label").isVisible(),true);
    await chat("-text").fill("Tide clocks PRIVATE draft");
    await saved();
    stage="public research";
    await mode("research");
    assert.equal(await chat("-text").inputValue(),"");
    const beforeProgress=calls.length;
    await send("当前什么阶段，什么进度，下一步需要做什么？");
    await main.getByText(/已完成 0\/7 步.*游戏简报.*下一步/s).last().waitFor();
    assert.equal(calls.length,beforeProgress);
    await send(sample.topic);
    let researchTask;
    for (let n=1;n<=6;n++) {
      stage="research step "+n;
      await main.getByText("Confirm step "+n+"?",{exact:false}).first().waitFor();
      assert.equal(await chat("-children").isVisible(),false);
      researchTask ??= research.task_id;
      assert.equal(researchTask,research.task_id);
      await checkpointReply(n%2?"continue":"c");
    }
    stage="full report";
    await main.getByText("https://example.com/tides",{exact:true}).first().waitFor();
    assert.ok((await main.locator("pre").first().innerText()).endsWith(sample.report));
    assert.doesNotMatch(await main.innerText(),/TinyFish|domain-steps|PRIVATE/);
    const activity=at("#studio-activity");
    for(const state of ["awaiting_answer","completed"])
      await activity.locator('[data-state="'+state+'"]').filter({hasText:"子智能体 · 公开研究"}).first().waitFor();
    assert.doesNotMatch(await activity.innerText(),/PRIVATE|example\.com|Confirm step/);
    const created=activity.getByText("「Harbor」 · 已创建子会话",{exact:true});
    await created.waitFor();
    await created.click();
    assert.equal(await at(".ls-summary").isVisible(),true);
    assert.equal(await at(".ls-summary > button").count(),0);
    await button("子智能体").click();
    await tab(sample.topic).click();
    await wait("https://example.com/tides");
    for (const name of ["Harbor","Clock"]) {
      stage=name+" route";
      if (name==="Clock") await select("Clock");
      await mode("design");
      assert.notEqual(await chat("-next-action").innerText(),"填写公开研究主题");
      if (name==="Harbor") {
        stage="main discussion, clear and reload";
        const toggle=chat("-ask-child");
        await toggle.click();
        assert.match(await chat("-reference-title").innerText(),/Tide clocks/);
        assert.equal(await toggle.getAttribute("aria-pressed"),"true");
        const ask=async (message,reference) => {
          const sent=page.waitForRequest(req=>req.url().endsWith("/api/projects/chat/send"));
          await send(message);
          const body=(await sent).postDataJSON();
          assert.equal(body.kind,undefined);
          assert.equal(body.skill_reference,reference);
          assert.equal(body.view_guard.discussion_slot,"design");
          await main.getByText("Talk only "+message,{exact:true}).waitFor();
          assert.equal(await chat("-reference").isVisible(),false);
          assert.equal(await toggle.getAttribute("aria-pressed"),"false");
          assert.equal(await chat("-mode-label").isVisible(),true);
        };
        assert.ok(researchTurn);
        await send("目前是什么阶段？");
        await main.getByText(/已完成 0\/7 步.*游戏简报/s).last().waitFor();
        assert.equal(await toggle.getAttribute("aria-pressed"),"true");
        await ask("这个机制怎么调整？",researchTurn);
        await toggle.click();
        await chat("-text").fill("我想试试另一种玩法");
        await saved();
        await chat("-reference-clear").click();
        await saved();
        const count=calls.length;
        await page.reload();
        await chat("-mode-label").waitFor();
        await page.waitForFunction(()=>!document.getElementById("project-chat-threads").disabled);
        assert.equal(await chat("-text").inputValue(),"我想试试另一种玩法");
        assert.equal(await chat("-reference").isVisible(),false);
        assert.equal(await toggle.getAttribute("aria-pressed"),"false");
        assert.equal(calls.length,count);
        await ask("我想试试另一种玩法",undefined);
        await toggle.click();
        assert.match(await chat("-reference-title").innerText(),/Tide clocks/);
        stage=name+" route";
      }
      await send("Create brief");
      stage=name+" question";
      if (name==="Harbor") {
        await main.getByText("Who plays",{exact:true}).first().waitFor();
        await main.getByText("Who plays this game?",{exact:true}).first().waitFor();
      }
      await main.getByText(/Who plays this game.*puzzle fans/).first().waitFor();
      await main.getByRole("button",{name:"打开子会话",exact:true}).last().click();
      await wait("Who plays this game? Example: puzzle fans.");
      assert.match(await main.innerText(),/游戏简报/);
      assert.doesNotMatch(await main.innerText(),/gds-create-game-brief/i);
      if (name === "Harbor") {
        await checkpointReply("New players");
        const operation = page.getByRole("region",{name:"创作操作"});
        const back = operation.getByRole("button",{name:"上一步",exact:true});
        await back.waitFor();
        const original = calls.length;
        await back.click();
        const modal = page.getByRole("dialog",{name:"修改上一步"});
        const answer = modal.getByLabel("上一步的回答");
        assert.equal(await answer.inputValue(),"New players");
        await answer.fill("Puzzle fans");
        await modal.getByText("返回当前问题").click();
        await back.click();
        assert.equal(await answer.inputValue(),"Puzzle fans");
        assert.equal(calls.length,original);
        if (process.env.LOCAL01_STEP_PREVIEW) await page.screenshot({path:process.env.LOCAL01_STEP_PREVIEW});
        const checkpoint = point.checkpoint;
        await modal.getByText("提交修改").click();
        await modal.waitFor({state:"hidden"});
        await main.getByText("Puzzle fans",{exact:true}).last().waitFor();
        assert.notEqual(point.checkpoint,checkpoint);
        assert.equal(calls.length,original+1);
      } else await send("Puzzle fans","-child");
      const question="What repeats? Example: rotate and test.";
      await wait(question);
      const before = point;
      assert.equal(before.question,question);
      assert.deepEqual(before.answerTexts,name==="Harbor"?["New players","Puzzle fans"]:["Puzzle fans"]);
      assert.deepEqual(before.brief,{players:"Puzzle fans",loop:"",scope:"One room",pillars:"Readable feedback"});
      stage=name+" progress at checkpoint";
      const preStatus=calls.length;
      await send("现在到哪一步了？","-child");
      await child.getByText(/已完成.*游戏简报.*下一步/s).last().waitFor();
      assert.equal(calls.length,preStatus);
      assert.equal(point.checkpoint,before.checkpoint);
      stage=name+" discussion";
      await chat("-discussion").click();
      await send("Explore unrelated","-child");
      await wait("Talk only Explore unrelated");
      await chat("-discussion").click();
      await chat("-child-text").fill("Rotate and test");
      await saved();
      const count=calls.length;
      if (name==="Harbor") {
        stage="interruption and new chat";
        await tab(sample.topic).click();
        await wait("https://example.com/tides");
        await button("新建会话 · Harbor").click();
        await chat("-mode-label").waitFor({state:"hidden"});
        await send("Ordinary away");
        await main.getByText("Talk only Ordinary away",{exact:true}).waitFor();
        await at('.ls-inside button[title="Keyword brief"]').click();
        await tab("Create brief").click();
      }
      stage=name+" restore";
      await saved();
      point=null;
      await page.reload();
      await wait(question);
      assert.deepEqual(point,before);
      assert.equal(await chat("-child-text").inputValue(),"Rotate and test");
      assert.equal(calls.length-count,name==="Harbor"?1:0);
      reports[name]={before,after:point,restoreDispatches:0};
      stage=name+" revision";
      await chat("-child-send").click();
      await child.getByText(/输入「采纳简报」/).first().waitFor();
      const prior=calls.length;
      await send("c","-child");
      await chat("-child-note").getByText(/请明确输入/).waitFor();
      assert.equal(calls.length,prior);
      await send("Two rooms","-child");
      await child.locator("pre").filter({hasText:"Two rooms"}).first().waitFor();
      stage=name+" adoption";
      await send("采纳简报","-child");
      await child.locator("details pre").filter({hasText:"Two rooms"}).waitFor();
      await send("下一步？");
      assert.match(await chat("-guide-note").innerText(),/选择简报版本/);
      assert.equal(await chat("-mode-name").innerText(),"开始GDD创作");
      assert.equal(await page.evaluate(()=>studioNavigation().thread),before.thread);
      await chat("-mode-exit").click();
      await saved();
      if (name==="Clock") {
        await mode("research");
        assert.equal(await chat("-text").inputValue(),"");
      }
    }
    assert.deepEqual(errors,[]);
    process.stdout.write(JSON.stringify({reports,operations:calls.length,researchTask,streamPrefixes:2}));
  } catch(error) {
    const details=await Promise.all(["-note","-guide-note","-child-note","-child-timeline","-timeline"].map(
      id=>chat(id).textContent({timeout:500}).catch(()=>"")));
    throw new Error([stage,error,...errors,...details.map(d=>d.slice(-300))].join("\n"));
  } finally {
    await browser.close();
  }
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
