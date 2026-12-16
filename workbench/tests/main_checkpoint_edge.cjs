// ADR-0041. Main text, a proposed child reply and a saved child draft must stay separate.
const assert = require("node:assert/strict");
const {chromium} = require("../../logs/local01/tooling/browser-test/node_modules/playwright-core");
const file = require("node:fs").readFileSync(0,"utf8");
async function run() {
  const browser = await chromium.launch({channel:"msedge",headless:true,chromiumSandbox:true});
  const page = await browser.newPage({viewport:{width:1450,height:970}});
  const at = s=>page.locator(s), main=at("#project-chat-text"), card=at("#project-chat-checkpoint");
  const reply=card.locator("textarea");
  const sent=[],errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("request",r=>{if(/\/(send|resume)$/.test(r.url())) sent.push(r.postDataJSON());});
  page.setDefaultTimeout(9500);
  const send=async text=>{
    await main.fill(text);
    await at("#project-chat-send").click();
  };
  try {
    await page.goto(file,{waitUntil:"commit"});
    await at("#live-studio .ls-nav").waitFor();
    await at(".ls-folder button[title=Harbor]").click();
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-mode-design").click();
    await send("Create brief");
    await card.getByText("Who plays this game?").waitFor();
    const guide=at(".chat-guide-shell > aside#project-chat-guide");
    await at(".chat-guide-shell > aside#project-chat-guide + #project-chat-checkpoint").waitFor();
    await reply.fill("Unsent child draft");
    await at("#project-chat-guide-close").click();
    assert.ok(await guide.isHidden() && await card.isHidden());
    await send("What time is it?");
    await at("#project-chat-timeline").getByText("Main channel response").first().waitFor();
    assert.ok(await guide.isHidden() && await card.isHidden());
    await at("#project-chat-mode-toggle").click();
    await at("#project-chat-guide-show").click();
    assert.ok(await guide.isVisible() && await card.isVisible());
    assert.equal(await reply.inputValue(),"Unsent child draft");
    assert.equal(sent.length,2);
    assert.equal(sent[1].checkpoint_id,undefined);
    assert.equal(sent[1].child_task_id,undefined);
    await reply.fill("");
    await send("Keep puzzle fans as the audience");
    const fill=card.getByRole("button",{name:/填入建议/});
    await fill.waitFor();
    assert.equal(sent.length,3);
    await main.fill("Another main draft");
    await fill.click();
    assert.equal(await reply.inputValue(),"Puzzle fans");
    assert.equal(sent.length,3);
    await card.getByRole("button",{name:"提交答复"}).click();
    await at("#project-chat-timeline").getByText(/选择「采纳简报」/).first().waitFor();
    assert.equal(await main.inputValue(),"Another main draft");
    assert.equal(sent.length,4);
    assert.equal(sent.at(-1).prompt,"Puzzle fans");
    assert.ok(sent.at(-1).checkpoint_id);
    await card.locator("select").selectOption("采纳简报");
    assert.equal(sent.length,4);
    await page.waitForFunction(()=>!Object.keys(sessionStorage).some(k=>k.startsWith("local01.unsaved.")));
    await page.reload();
    await card.waitFor();
    assert.equal(await main.inputValue(),"Another main draft");
    assert.equal(await reply.inputValue(),"采纳简报");
    assert.equal(sent.length,4);
    // No request reaches the service. Only a new main message may release this stale view.
    await page.route("**/api/projects/execution/resume",route=>route.fulfill({status:503,body:""}),{times:1});
    await card.getByRole("button",{name:"提交答复"}).click();
    await card.getByText(/原答复待核对/).waitFor();
    await send("Keep chatting despite the lost request.");
    await at("#project-chat-timeline").getByText("Plain reply despite pending child").first().waitFor();
    assert.equal(sent.length,6);
    assert.equal(await reply.inputValue(),"采纳简报");
    await card.getByRole("button",{name:"提交答复"}).click();
    await at("#project-chat-timeline").getByText("Readable malformed draft").first().waitFor();
    await card.getByText(/原答复待核对/).waitFor();
    await send("Let's talk about something else.");
    await at("#project-chat-timeline").getByText("Plain reply despite pending child").first().waitFor();
    await at("#project-chat-timeline").getByText("Plain reply despite pending child").nth(1).waitFor();
    assert.equal(sent.length,8);
    assert.equal(sent.at(-1).checkpoint_id,undefined);
    assert.equal(sent.at(-1).child_task_id,undefined);
    assert.deepEqual(errors,[]);
    console.log("PASS Edge: independent main exchange, child suggestion, confirmation, draft restore, no redispatch.");
  } catch(error) {
    console.error(errors,await at("#project-chat").innerText({timeout:500}).catch(()=>""));
    throw error;
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e.message);process.exitCode=1});
