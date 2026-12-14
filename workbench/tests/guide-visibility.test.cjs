// AD-9, ADR-0035. Dismissal stays local to the active conversation.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser,turn} = require("./project-chat-fixture.cjs");
function waiting(id) {
  const activity = {...turn("awaiting_answer").task,task_id:"task",gds:{workflow_id:"gds-domain-research",
    checkpoint:{id,question:"Which genre?",choices:[],step:"scope"}}};
  return {thread_id:"thread-a",turns:[turn("awaiting_answer",{activity,kind:"research"})]};
}
test("closing the guide survives refresh until a new AI question arrives", async()=>{
  const storage = new Map();
  let page = browser(storage);
  page.chat.update();
  await page.response(waiting("a"));
  page.get("-guide-close").trigger("click");
  assert.equal(page.get("-guide").hidden,true);
  page = browser(storage);
  page.chat.update();
  await page.response(waiting("a"));
  assert.equal(page.get("-guide").hidden,true);
  await page.poll();
  await page.response(waiting("b"));
  assert.equal(page.get("-guide").hidden,false);
  page.get("-guide-close").trigger("click");
  await page.poll();
  await page.response(waiting("b"));
  assert.equal(page.get("-guide").hidden,true);
  page.get("-mode-toggle").trigger("click");
  page.get("-guide-show").trigger("click");
  assert.equal(page.get("-guide").hidden,false);
  assert.equal(page.calls.length,0);
});
test("the next-step preference never crosses projects",async()=>{
  const page=browser();
  page.chat.update();
  await page.response();
  page.get("-guide-close").trigger("click");
  page.select("b","Clock");
  await page.response();
  assert.equal(page.get("-guide").hidden,false);
  page.select("a","Harbor");
  await page.response();
  assert.equal(page.get("-guide").hidden,true);
});
