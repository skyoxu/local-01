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
  const checkpointReply=async text=>{
    const card=page.locator("#project-chat-checkpoint");
    await card.locator("textarea").fill(text);
    await card.getByRole("button",{name:"提交答复",exact:true}).click();
  };
  const checkOrder = async answer => {
    const rows = chat("timeline").locator("[data-role]");
    const status = rows.filter({has:page.locator("button.chat-child-open")});
    assert.equal(await status.count(),1);
    const label = status.locator(".project-chat-content");
    const open = status.getByRole("button",{name:"打开子会话",exact:true});
    assert.equal(await label.innerText(),"等待您确认...");
    assert.equal(await open.innerText(),"");
    assert.equal(await open.getAttribute("title"),"打开子会话");
    assert.equal(await status.getByRole("button",{name:"在主会话继续"}).count(),0);
    // Read both rectangles in the same layout frame while the new reply scrolls into view.
    const [a,b]=await status.evaluate(row=>[".project-chat-content","button.chat-child-open svg"]
      .map(selector=>row.querySelector(selector).getBoundingClientRect().toJSON()));
    assert.ok(b.x>=a.x+a.width && b.x-a.x-a.width<16 && Math.abs(a.y+a.height/2-b.y-b.height/2)<1,
      JSON.stringify({a,b}));
    const previous = status.locator("xpath=preceding-sibling::*[1]");
    assert.equal(await previous.getAttribute("data-role"),"creator");
    assert.ok((await previous.innerText()).includes(answer));
    assert.equal(await status.locator("xpath=following-sibling::*[1]").getAttribute("data-role"),"assistant");
  };
  try {
    await page.goto(file, {waitUntil:"commit"});
    await page.locator("#live-studio .ls-nav").waitFor();
    await page.locator(".ls-folder button[title=Harbor]").click();
    await chat("mode-toggle").click();
    await chat("mode-research").click();
    await say("C");
    await chat("note").filter({hasText:/当前没有可确认的研究步骤/}).waitFor();
    assert.equal(await chat("text").inputValue(),"C");
    await say("你是谁？");
    await chat("timeline").getByText(/尚未启动新的公开研究/).waitFor();
    // ADR-0035. Hold the background poll through the click, then lose its response.
    const history = "**/api/projects/chat/history";
    let stale;
    await page.route(history, route => { stale = route; }, {times:1});
    await page.waitForRequest(history);
    await say("Discuss a game");
    await wait("Which game shall we research?");
    assert.ok(stale);
    await stale.abort("failed");
    assert.equal(await chat("children").isVisible(),false);
    await say("X");
    await chat("mode-label").waitFor({state:"hidden"});
    await say("继续上次工作");
    await chat("mode-name").filter({hasText:"开始GDD创作"}).waitFor();
    await chat("mode-toggle").click();
    await chat("mode-research").click();
    await chat("mode-name").filter({hasText:"公开研究"}).waitFor();
    assert.doesNotMatch(await chat("note").textContent(),/Failed to fetch/);
    // ADR-0035. A plain reply revises a proposal without any action or search confirmation.
    await checkpointReply("继续");
    await chat("checkpoint").filter({hasText:/还没有待确认的主题/}).waitFor();
    await checkpointReply("Harbor game");
    await wait("待确认的公开检索主题 · Harbor game");
    await checkOrder("Harbor game");
    const confirmSearch = chat("checkpoint").getByRole("button",{name:"确认并开始公开搜索"});
    const suggest = page.getByRole("button",{name:"修改建议",exact:true});
    await confirmSearch.waitFor();
    assert.equal(await suggest.count(),0);
    await checkpointReply("Tide game");
    await wait("待确认的公开检索主题 · Tide game");
    await checkOrder("Tide game");
    await page.reload();
    await wait("待确认的公开检索主题 · Tide game");
    await wait("Which game shall we research?");
    await chat("timeline").getByText("Tide game",{exact:true}).first().waitFor();
    await confirmSearch.waitFor();
    assert.equal(await suggest.count(),0);
    await checkOrder("Tide game");
    const draft = "Unsent feedback. Keep private.";
    await chat("text").fill(draft);
    await confirmSearch.click();
    await wait("Review Tide game");
    assert.equal(await chat("text").inputValue(),draft);
    await page.reload();
    await wait("Review Tide game");
    assert.equal(await chat("text").inputValue(),draft);
    assert.equal(await suggest.count(),0);
    await chat("timeline").getByRole("button",{name:"打开子会话",exact:true}).first().click();
    await chat("child-timeline").waitFor();
    const tab = chat("children-list").getByRole("tab",{selected:true});
    const metrics = await tab.evaluate(node=>{
      const style = getComputedStyle(node);
      return {width:node.offsetWidth/parseFloat(style.fontSize), clipped:node.scrollWidth>node.clientWidth,
        overflow:style.textOverflow, full:node.title===node.textContent && node.title.includes("Discuss a game")};
    });
    assert.deepEqual(metrics,{width:8,clipped:true,overflow:"ellipsis",full:true});
    // Closing a tab must not discard the question or either draft.
    const childDraft="Keep this unsent child draft";
    await chat("child-text").fill(childDraft);
    await chat("children-list").getByRole("button",{name:/^关闭标签/}).click();
    const section=page.locator(".ls-child-sessions");
    const restore=section.getByRole("button",{name:/Discuss a game/});
    await restore.waitFor();
    // Size the scroll viewport with synthetic labels only, never create extra tasks.
    const sizes=await section.locator(".ls-child-list").evaluate(list=>{
      const items=Array.from({length:11},()=>list.firstElementChild.cloneNode(true));
      list.append(...items);
      const result=[list.clientHeight,list.firstElementChild.offsetHeight,list.scrollHeight];
      items.forEach(item=>item.remove());
      return result;
    });
    assert.deepEqual(sizes,[320,32,384]);
    await section.locator("summary").click();
    await restore.waitFor({state:"hidden"});
    await section.locator("summary").click();
    await restore.waitFor();
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    await page.reload();
    await restore.waitFor();
    assert.equal(await page.locator("#studio-children-toggle").count(),0);
    await restore.click();
    await tab.waitFor();
    assert.equal(await chat("child-text").inputValue(),childDraft);
    assert.equal(await chat("text").inputValue(),draft);
    await say("What does scope mean?",true);
    await wait("Scope means coverage.");
    await wait("当前主题 · Tide game");
    await page.locator("#studio-children-toggle").click();
    await checkpointReply("改题：Puzzle game");
    await wait("待确认的公开检索主题 · Puzzle game");
    await checkpointReply("continue");
    await wait("Review Puzzle game");
    await wait("当前主题 · Puzzle game");
    await chat("text").fill(draft);
    // ADR-0035. The server saved the checkpoint draft but its response was interrupted.
    const actions=page.getByRole("region",{name:"创作操作"});
    const advance=actions.getByRole("button",{name:"继续",exact:true});
    let saves=0, resumes=0, release;
    const stalled=new Promise(resolve=>{release=resolve;});
    page.on("request",r=>{if (r.url().endsWith("/execution/resume")) resumes++;});
    await page.route("**/api/projects/chat/view",async route=>{
      const body=route.request().postDataJSON();
      if (!body.view?.drafts.some(d=>d.slot==="child" && d.text==="C")) return route.continue();
      saves++;
      const response=await route.fetch();
      if (!response.ok()) return route.fulfill({response});
      await stalled;
      return route.fulfill({status:503,body:""});
    });
    await advance.click();
    await actions.getByRole("status").filter({hasText:"正在提交"}).waitFor();
    assert.equal(await advance.isDisabled(),true);
    assert.equal(resumes,0);
    release();
    await wait("Competitive Landscape");
    // ADR-0035. A previous report section must survive refresh in both histories.
    await page.reload();
    await wait("Competitive Landscape");
    await chat("timeline").getByRole("button",{name:"打开子会话",exact:true}).first().click();
    await chat("child-timeline").waitFor();
    for (const name of ["timeline","child-timeline"]) {
      const history = await chat(name).innerText();
      const prior = "https://example.com/games/2";
      assert.equal(history.split(prior).length,2, name + " should show step 2 exactly once");
      assert.ok(history.indexOf(prior) < history.indexOf("Competitive Landscape"));
    }
    assert.equal(saves,1);
    assert.equal(resumes,1);
    assert.equal(await chat("text").inputValue(),draft);
    const timeline = await chat("timeline").innerText();
    assert.ok(!timeline.includes(draft));
    assert.match(timeline,/改题：Puzzle game/);
    assert.doesNotMatch(timeline,/What does scope mean|TinyFish|domain-steps|gds-domain-research/);
    assert.deepEqual(errors,[]);
    console.log("PASS Edge: discovery, reload, confirmation, aside, topic change and reconfirmation.");
  } catch (error) {
    console.error(String(error),errors, (await chat("timeline").innerText()).slice(-500),await chat("note").textContent());
    if (await chat("child-timeline").isVisible()) console.error((await chat("child-timeline").innerText()).slice(-500));
    process.exitCode = 1;
  } finally { await browser.close(); }
}
run().catch(error=>{console.error(error.message);process.exitCode=1;});
