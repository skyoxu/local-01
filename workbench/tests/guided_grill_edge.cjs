// AD-8/9, ADR-0035. Exercise only the production Studio controls in an ephemeral Edge profile.
const input = require("node:readline").createInterface({input:process.stdin});
const messages = input[Symbol.asyncIterator]();
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");


async function run() {
  const sample = JSON.parse((await messages.next()).value);
  let browser, page, child, inputBox;
  const at = selector => page.locator(selector);
  const chat = id => at("#project-chat" + id);
  const errors = [], calls = [];
  let stage = "pair";
  const measure = async phase => {
    process.stdout.write(phase+"\n");
    return Number((await messages.next()).value);
  };
  async function launch() {
    browser = await chromium.launchPersistentContext(sample.profile,{channel:"msedge",headless:true,
      chromiumSandbox:true,viewport:{width:1540,height:980}});
    page = await browser.newPage();
    child = chat("-child-timeline");
    inputBox = chat("-child-text");
    page.setDefaultTimeout(12500);
    page.on("pageerror", e => errors.push(e.message));
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (path.endsWith("/interview") && !request.postDataJSON()?.action) return;
      if (/\/(send|resume|run|retry|control|replace|design-flow|gds-adapter|fork|hook|interview-next|interview-recovery|interview)$/.test(path)) calls.push(path);
    });
  }
  const action = name => child.getByRole("button",{name});
  const draft = async text => {
    await page.waitForFunction(expected=>document.querySelector("#project-chat-child-text").value===expected,text);
    await saved();
  };
  const question = text => child.getByText(text).first().waitFor();
  const createBrief = async title => {
    await send(title);
    const main = chat("").locator(".chat-actions");
    // Prior briefs remain in the timeline. Wait for the current prompt before replying.
    await chat("").locator(".chat-actions").getByRole("button",{name:"采纳简报",exact:true}).waitFor();
    await main.getByRole("button",{name:"采纳简报",exact:true}).click();
    const invitation = main.getByRole("button",{name:/^进入访谈/});
    await invitation.waitFor();
    assert.deepEqual(await invitation.allTextContents(),["进入访谈"]);
    assert.match(await invitation.getAttribute("title"),/围绕「.+」继续追问/);
    assert.equal(await chat("-guide").locator("button").count(),0);
    assert.equal(await main.locator(".chat-step-help").count(),0);
    assert.match(await chat("-guide-text").innerText(),/访谈.*哪类玩家.*可跳过/);
  };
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

  await launch();
  try {
    await page.goto(sample.bootstrap,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    const folder=at(".ls-folder button[title=Harbor]");
    if (await folder.getAttribute("aria-expanded")==="true") await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id &&
      !document.getElementById("project-chat-threads").disabled,sample.project);
    await mode("design");
    stage="first invitation";
    await createBrief("Create brief A");
    assert.equal(await chat("-children").isVisible(),false);
    await chat("-guide-close").click();
    assert.equal(await chat("-guide").isVisible(),false);
    await chat("").locator(".chat-actions").getByRole("button",{name:/^进入访谈/}).click();
    await chat("-timeline").getByText(/哪类玩家/).first().waitFor();
    let actions = chat("").locator(".chat-actions");
    await actions.getByRole("button",{name:"退出流程",exact:true}).waitFor();
    assert.equal(await actions.getByRole("button",{name:"回答问题",exact:true}).count(),0);
    assert.equal(await chat("-text").isEditable(),true);
    assert.equal(await chat("-guide").isVisible(),false);
    await chat("-checkpoint").getByText(/访谈第 1 \/ 3 轮/).waitFor();
    assert.equal(await at("#guide-brief-row").isVisible(),false);
    assert.equal(await actions.count(),1);
    assert.match(await actions.innerText(),/深入访谈/);
    assert.doesNotMatch(await chat("-timeline").innerText(),/访谈操作|可以直接回答|直接回答当前问题/);
    const hint = chat("-guide-text");
    assert.equal(await chat("-checkpoint").getByText("暂存并看下一组").count(),0);
    const answers=chat("-checkpoint").getByRole("group",{name:"回答选项"});
    assert.equal(await answers.getByRole("button").count(),2);
    assert.equal(await answers.getByRole("button",{name:"Start with one guided turn"}).locator("strong").innerText(),"建议");
    assert.equal(await actions.locator("details,summary").count(),0);
    for (const width of [1540,960]) {
      await page.setViewportSize({width,height:980});
      assert.deepEqual(await actions.getByRole("button").allTextContents(),["退出流程"]);
      const box = await actions.getByRole("button",{name:"退出流程",exact:true}).boundingBox();
      assert.ok(box.x>=0 && box.x+box.width<=width && box.y+box.height<=980);
      assert.ok(await actions.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    }
    await page.setViewportSize({width:1540,height:980});
    if (sample.defer==="complete") {
      stage="completed interview decision";

      const done=actions.getByText("访谈已结束 · 是否采纳回答？",{exact:true});
      for(let n=0;n<3;n++){
        await answers.getByRole("button",{name:"Learn by exploring"}).click();
        if(n<2)await chat("-checkpoint").getByText(new RegExp("访谈第 "+(n+2)+" / 3 轮")).waitFor();
      }
      await done.waitFor();
      const before=calls.length;
      await page.reload();
      await done.waitFor();
      assert.equal(calls.length,before);
      assert.equal(await chat("-timeline").getByRole("button",{name:/采纳/}).count(),0);
      assert.deepEqual(await actions.getByRole("button").allTextContents(),["采纳","不采纳","退出流程"]);
      for(const width of [1540,960]){
        await page.setViewportSize({width,height:980});
        assert.ok(await actions.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
        const decision=actions.locator(".interview-decision");
        const [box,picker,answer]=await decision.evaluate(el=>
          [el,el.querySelector("select"),el.querySelector("span")].map(node=>{
            const {x,y,width,height}=node.getBoundingClientRect();
            return {x,y,width,height};
          }));
        assert.ok(Math.abs(box.width-picker.width)<1 && Math.abs(box.width-answer.width)<1,JSON.stringify({box,picker,answer}));
        assert.ok(answer.y>=picker.y+picker.height && Math.abs(answer.x-picker.x)<1);
        assert.ok(await actions.locator(".action-go").evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight));
      }
      await actions.getByRole("button",{name:"不采纳",exact:true}).click();
      await chat("-timeline").getByText(/未采纳，原文件不变/).first().waitFor();
      assert.equal(calls.length,before+1);
      assert.deepEqual(errors,[]);
      return;
    }
    if (sample.defer) {
      stage="automatic interview deferral";
      if (sample.defer==="button") {
        await answers.getByRole("button",{name:"Learn by exploring"}).click();
        await chat("-checkpoint").getByText(/失败后/).first().waitFor();
        assert.deepEqual(errors,[]);
        return;
      }
      if (sample.defer==="main") await send("Still unsure");
      else {
        await chat("-checkpoint").locator("textarea").fill("Still unsure");
        await chat("-checkpoint").locator("textarea").press("Enter");
      }
      await chat("-checkpoint").getByText(/访谈第 1 \/ 3 轮/).waitFor({state:"hidden",timeout:23000});
      assert.equal(await chat("-text").isEditable(),true);
      assert.deepEqual(errors,[]);
      return;
    }
    const checkpoint=calls.length;
    await actions.getByRole("button",{name:"退出流程"}).click();
    await actions.locator(".chat-step-help").filter({hasText:"原问题已保留"}).waitFor();
    await actions.getByRole("button",{name:"继续上次工作"}).click();
    await chat("-timeline").getByText(/哪类玩家/).first().waitFor();
    assert.equal(await chat("-guide").isVisible(),false);
    await chat("-checkpoint").getByText(/访谈第 1 \/ 3 轮/).waitFor();
    assert.equal(calls.length,checkpoint);
    assert.equal(await chat("-children").isVisible(),false);
    await at("#studio-children-toggle").click();
    await question(/哪类玩家/);
    stage="empty reply and explicit close";
    await draft("");
    const empty = await measure("empty");
    const noSends = calls.length;
    await chat("-child-send").click();
    await draft("");
    const first = await child.getByText(/哪类玩家/).first().innerText();
    assert.match(first,/影响 · .*教程/);
    assert.match(first,/建议 · /);
    await at("#studio-children-toggle").click();
    await at(".ls-summary").waitFor();
    await saved();
    stage="switch project";
    const clock = at(".ls-folder button[title=Clock]");
    if (await clock.getAttribute("aria-expanded")==="true") await clock.click();
    await clock.click();
    await page.waitForFunction(id=>studioNavigation().active===id,sample.foreign);
    if (await folder.getAttribute("aria-expanded")==="true") await folder.click();
    await folder.click();
    await page.waitForFunction(id=>studioNavigation().active===id,sample.project);
    await at(".ls-summary").waitFor();
    assert.equal(await chat("-children").isVisible(),false);
    await at("#studio-children-toggle").click();
    await question(/哪类玩家/);
    assert.equal(await child.getByText(/哪类玩家/).first().innerText(),first);
    await draft("");
    await chat("-checkpoint").getByText(/访谈第 1 \/ 3 轮/).waitFor();
    assert.equal(await measure("returned"),empty);
    assert.equal(calls.length,noSends);
    // ADR-0041. Interview feedback belongs to one active question, even on a finished brief.
    await send("Focus on returning players");
    await chat("-checkpoint").getByText("Which returning players?").waitFor();
    await answers.getByRole("button",{name:"Puzzle veterans"}).waitFor();
    assert.match(await answers.locator(".recommended-answer").innerText(),/Puzzle veterans/);
    await chat("-checkpoint").locator("textarea").fill("同意建议");
    await chat("-checkpoint").getByRole("button",{name:"提交答复"}).click();
    await question(/Puzzle veterans/);
    stage="second round";
    await question(/失败后/);
    await chat("-checkpoint").getByText(/访谈第 2 \/ 3 轮/).waitFor();
    await chat("-checkpoint").getByText(/失败后/).first().waitFor();
    assert.equal(await chat("-checkpoint").getByText("Which returning players?").count(),0);
    await inputBox.fill("Retry hint");
    await saved();
    await chat("-discussion").click();
    await draft("");
    stage="send actual discussion";
    await send("Consider another dial","-child");
    await question(/A separate design discussion/);
    await draft("");
    await inputBox.fill("Separate discussion");
    await saved();
    await chat("-discussion").click();
    await draft("Retry hint");
    assert.deepEqual(await actions.getByRole("button").allTextContents(),["结束访谈，选择回答","退出流程"]);
    assert.doesNotMatch(await actions.innerText(),/收益有限/);
    await action("暂停并返回原步骤").click();
    await actions.getByRole("button",{name:"继续访谈"}).waitFor();
    assert.match(await hint.innerText(),/问题和回答已保留/);
    assert.match(await hint.innerText(),/访谈第 2 \/ 3 轮/);
    assert.equal(await actions.locator("details,summary").count(),0);
    await action("继续访谈").waitFor();
    await draft("Separate discussion");
    stage="different instance";
    await createBrief("Create brief B");
    await page.getByRole("tab",{name:/Create brief B/}).click();
    await action("跳过访谈").click();
    await action(/^重新打开访谈/).waitFor();
    await saved();
    const cursor = await measure("before");
    const old = calls.length;
    stage="reload and reopen";
    await page.reload();
    await action(/^重新打开访谈/).waitFor();
    assert.deepEqual(await action(/^重新打开访谈/).allTextContents(),["重新打开访谈"]);
    assert.match(await action(/^重新打开访谈/).getAttribute("title"),/围绕「.+」继续追问/);
    assert.equal(await action(/^进入访谈/).count(),0);
    await page.getByRole("tab",{name:/Create brief A/}).click();
    await action("继续访谈").waitFor();
    await question(/Puzzle veterans/);
    await question(/失败后/);
    // The main thread still targets B. Viewing A in a side tab must not change that target.
    await child.getByText(/访谈第 2 \/ 3 轮/).first().waitFor();
    assert.doesNotMatch(await chat("-guide-text").textContent(),/访谈第 2 \/ 3 轮/);
    await draft("Separate discussion");
    assert.equal(await measure("after"),cursor);
    stage="same-workspace service restart";
    const second = await child.getByText(/失败后/).first().innerText();
    await browser.close();
    process.stdout.write("restart\n");
    const url = (await messages.next()).value;
    await launch();
    await page.goto(url,{waitUntil:"commit"});
    await action("继续访谈").waitFor();
    await question(/Puzzle veterans/);
    await question(/A separate design discussion/);
    await question(/失败后/);
    await child.getByText(/访谈第 2 \/ 3 轮/).first().waitFor();
    assert.equal(await child.getByText(/失败后/).first().innerText(),second);
    await draft("Separate discussion");
    assert.equal(await measure("reconnected"),cursor);
    const restoreRequests = calls.length-old;
    assert.equal(restoreRequests,0);
    stage="resume";
    await action("继续访谈").click();
    await draft("Retry hint");
    await send("Retry hint","-child");
    await question(/Retry hint/);
    stage="adopt";
    actions=chat("-actions");
    await action("在建议栏选择").click();
    const adopt=actions.getByRole("button",{name:"采纳",exact:true});
    stage="decision controls";
    await adopt.waitFor();
    assert.equal(await child.getByRole("button",{name:/^采纳此回答/}).count(),0);
    assert.equal(await chat("-timeline").getByRole("button",{name:/^采纳/}).count(),0);
    assert.equal(await actions.getByRole("button",{name:"不采纳",exact:true}).count(),1);
    const select=actions.getByRole("combobox",{name:"选择要采纳的访谈回答"});
    await select.locator("option").nth(1).waitFor({state:"attached"});
    assert.equal(await select.locator("option").count(),2);
    assert.equal(await actions.locator(".interview-decision span").innerText(),"Retry hint");
    await select.selectOption({index:0});
    assert.match(await select.locator("option").first().innerText(),/Which returning players/);
    assert.match(await actions.locator(".interview-decision span").innerText(),/同意建议.*Puzzle veterans/);
    await adopt.click();
    await question(/已保存新修订/);
    await draft("Separate discussion");
    assert.deepEqual(errors,[]);
    process.stdout.write(JSON.stringify({edge:browser.browser()?.version(),cursor,restoreRequests,operations:calls.length,emptyReply:true,closed:true,switchedProject:true,discussionSent:true,reconnected:true}));
  } catch(error) {
    const details=await Promise.all(["-actions","-note","-guide-note","-child-note","-child-timeline","-timeline"].map(
      id=>chat(id).textContent({timeout:500}).catch(()=>"")));
    throw new Error([stage,error,...errors,...details.map(d=>d.slice(-300))].join("\n"));
  } finally {
    await browser.close();
  }
}
run().catch(e=>{console.error(e.message);process.exitCode=1;}).finally(()=>input.close());
