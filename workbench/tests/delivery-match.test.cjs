// AD-11 and ADR-0031/35. Local qualification does not issue a preflight receipt.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const path=require("node:path");
const vm=require("node:vm");
const {readFileSync}=require("node:fs");
const {browser,tick}=require("./project-chat-fixture.cjs");
const context=vm.createContext({});
vm.runInContext(readFileSync(path.join(__dirname,"../web/project-list.js"),"utf8"),context);

test("Only the active project and tree can report delivery readiness",()=>{
  const project={id:"a",status:"ready",option_state:{project_id:"a",revision:4,guide_inputs:{
    drafts:[{source_id:"source",version_id:"root",sha256:"hash"}]}}};
  const delivery={root_id:"root",root:{},project_id:"a",eligible:true,gaps:[],pins:{brief:{},mechanics:{}},
    direction:{visual:true,interaction:true}};
  const state={revision:4,designSource:"source",draftVersion:"root",delivery,review:{
    project_id:"a",project_revision:4,source:{id:"source",revision:4,sha256:"hash"},review_id:"a".repeat(64),
    combination:{ready_for_review:true,blockers:[]},comparison:{status:"no_confirmation"}}};
  const report=()=>context.projectProgress(project,state);
  assert.deepEqual({...report()},{draft:"done",brief:"done",mechanics:"done",direction:"done",review:"ready"});
  delivery.preflight={status:"incomplete",reason:"local"};
  assert.equal(report().review,undefined);
  delivery.preflight={status:"incomplete",reason:"budget"};
  assert.equal(report().review,"ready");
  delivery.gaps.push({location:"ux",actual:"missing_members"});
  delivery.eligible=false;
  assert.equal(report().review,undefined);
  assert.equal(report().direction,undefined);
  delivery.project_id="other";
  assert.equal(report().review,undefined);
  assert.equal(report().sign,undefined);
  assert.equal(report().export,undefined);
});

test("The same main composer explains exact missing material and the manual next action locally",async()=>{
  const page=browser();
  page.chat.update();
  await page.response();
  const flow=page.element("project-flow");
  flow.delivery={root_id:"root",project_id:"a",thread_id:null,reason:"Missing UX pair"};
  flow.changedDelivery();
  assert.equal(page.get("-guide-text").textContent,flow.delivery.reason);
  for(const reason of ["Missing UX pair","Manual preflight"]){
    if(reason==="Manual preflight")delete flow.delivery;
    flow.refreshDelivery=async()=>({reason});
    page.get("-text").value="下一步？";
    await page.get("-form").trigger("submit");
    await tick();
    assert.equal(page.get("-guide-note").textContent,reason);
    assert.equal(page.calls.length,0);
  }
});

test("Only explicit missing-branch sends use the active root and selected brief",async()=>{
  const page=browser();
  // ADR-0055. A declined branch stays closed even when the active edition has another missing pair.
  page.change({option_state:{choices:{narrative:{choice:"declined"}}}});
  page.chat.update();
  await page.response({thread_id:"owned",guide_inputs:{briefs:[{version_id:"second",filename:"Brief.md"}],
    drafts:[{source_id:"source",version_id:"root",filename:"GDD.md",ready:true}]}});
  const flow=page.element("project-flow");
  flow.delivery={root_id:"root",project_id:"a",thread_id:"owned",reason:"Needs UX",pins:{brief:{id:"second"}},gaps:[{location:"ux"}]};
  flow.changedDelivery();
  assert.ok(flow.prepareDelivery());
  assert.equal(page.calls.length,0);
  page.get("-text").value="创建叙事";
  await page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  page.get("-text").value="核对视觉与交互";
  await page.get("-form").trigger("submit");
  await tick();
  assert.deepEqual({...page.calls[0].body.design_selection},{draft:"root",delivery_brief:"second"});
});

test("A delivery query remains local and an explicit send supersedes a background history poll",async()=>{
  const page=browser();
  page.chat.update();
  await page.response();
  const flow=page.element("project-flow");
  flow.delivery={root_id:"root",project_id:"a",thread_id:null,reason:"Last group selected"};
  flow.changedDelivery();
  let reads=0;
  flow.refreshDelivery=async()=>{reads++;return {reason:"Manual preflight"}};
  await page.poll();
  assert.equal(page.calls[0].route,"/api/projects/chat/history");
  assert.equal(page.get("-send").disabled,false);
  page.get("-text").value="下一步？";
  await page.get("-form").trigger("submit");
  await tick();
  assert.equal(reads,1);
  assert.equal(page.get("-guide-note").textContent,"Manual preflight");
  assert.deepEqual(page.calls.map(c=>c.route),["/api/projects/chat/history"]);
  page.get("-text").value="Discuss this design";
  await page.get("-form").trigger("submit");
  assert.deepEqual(page.calls.map(c=>c.route),["/api/projects/chat/history","/api/projects/chat/send"]);
  const send=page.calls[1];
  assert.equal(send.body.text,"Discuss this design");
  await page.response();
  assert.deepEqual(page.calls,[send]);
  assert.equal(reads,1);
});
