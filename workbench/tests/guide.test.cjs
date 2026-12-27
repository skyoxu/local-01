"use strict";

// AD-8, AD-9, ADR-0035/55. No model, network, or filesystem inputs.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser,turn,tick} = require("./project-chat-fixture.cjs");

function choose(page, mode) {
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-" + mode).trigger("click");
}
function write(page, text) {
  page.get("-text").value = text;
  page.get("-text").trigger("input");
}

test("Onboarding answers locally on submit, leaving the design composer ready for discussion", async () => {
  for (const q of ["你是谁，你能做什么？","我要如何开始工作？","请介绍一下你自己","你能帮我做些什么？",
    "你好，我该从哪里开始？","你有哪些功能？","工作流程是什么？","How do I get started?"]) {
    const page = browser();
    page.chat.update();
    await page.response();
    write(page,q);
    assert.equal(page.get("-mode-label").hidden,true);
    page.get("-form").trigger("submit");
    assert.equal(page.calls.length,0,q);
    assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
    assert.equal(page.get("-text").value,"");
    const rows=page.get("-timeline").children;
    assert.equal(rows.length,2);
    assert.equal(rows[0].children[1].textContent,q);
    const answer=rows[1].children[1].textContent;
    assert.match(answer,/讨论.*创建简报/);
    assert.doesNotMatch(answer,/bmad|gds|skill|grill-me|workflow_id|\.(?:md|txt|json|py)\b/i);
    if (q.includes("你是谁")) assert.match(answer,/Local 01.*[\s\S]*比较方案/);
    write(page,"讨论 我想做一个解谜游戏");
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.kind,undefined);
  }
});

test("Onboarding respects explicit modes, mixed requests and a separate unsent design draft", async () => {
  for (const q of ["NPC问你是谁？","你是谁？帮我写一段对白","我要如何开始工作坊的剧情？","你好"]) {
    const page=browser();
    page.chat.update();
    await page.response();
    write(page,q);
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.kind,undefined);
    assert.equal(page.calls[0].body.text,q);
  }
  const page=browser();
  page.chat.update();
  await page.response({research:{choice:"enabled",generation:1}});
  choose(page,"design");
  write(page,"private draft");
  page.get("-mode-exit").trigger("click");
  write(page,"你是谁？");
  page.get("-form").trigger("submit");
  assert.equal(page.get("-text").value,"private draft");
  page.get("-mode-exit").trigger("click");
  assert.equal(page.get("-text").value,"");
  choose(page,"research");
  write(page,"你是谁？");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.match(page.get("-timeline").children.at(-1).children[1].textContent,/尚未启动新的公开研究.*确认主题后才会搜索/);
  write(page,"《你是谁》这款游戏的市场表现如何？");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind,"research");
  assert.equal(page.calls[0].body.text,"《你是谁》这款游戏的市场表现如何？");
});

// AD-4, ADR-0031. The old receipt remains readable without resubmitting it.
test("Closed public research opens a fresh composer without dispatch", async()=>{
  const page=browser();
  const saved={task_id:"a1",current:true,status:"unavailable"};
  page.change({option_state:{research_task:saved}});
  page.chat.update();
  const activity={...turn("unavailable").task,...saved,diagnostic:"gds_research_search_unavailable",
    gds:{workflow_id:"gds-domain-research",blocker_message:"No relevant sources.",
      checkpoint:{step:"scope",choices:[],id:"point",question:""}}};
  await page.response({thread_id:"thread-a",research:{choice:"enabled",generation:1},
    turns:[turn("unavailable",{kind:"research",activity})]});
  assert.equal(page.get("-next-action").textContent,"新建公开研究");
  page.get("-next-action").trigger("click");
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.equal(page.get("-text").value,"");
  assert.equal(page.calls.length,0);
  page.get("-mode-exit").trigger("click");
  page.chat.focusResearch();
  assert.equal(page.get("-mode-name").textContent,"公开研究");
  assert.equal(page.calls.length,0);
});

test("An attached document keeps its intended route even for a greeting question",async()=>{
  const page=browser();
  page.chat.update();
  await page.response();
  const picker=page.get("-attachment-file");
  picker.files=[{name:"draft.txt",size:3,arrayBuffer:async()=>new TextEncoder().encode("txt").buffer}];
  await picker.trigger("change");
  write(page,"你是谁？");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.attachment.filename,"draft.txt");
});

test("Ordinary ideas and questions stay in chat while the design workflow remains active", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  write(page, "研究和简报是什么？");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind, undefined);
  await page.response({turn:turn("completed",{kind:"chat",text:"研究和简报是什么？"})});
  choose(page, "design");
  assert.match(page.get("-guide-text").textContent, /Harbor.*本次输入.*失败/);
  for (const text of ["c", "continue", "下一步？"]) {
    write(page,text);
    page.get("-form").trigger("submit");
    assert.ok(page.get("-guide-note").textContent);
    assert.equal(page.calls.length,0);
    assert.equal(page.get("-text").value,text);
  }
  for (const text of ["暂不创建简报","先别生成简报","Do not draft a brief"]) {
    write(page,text);
    page.get("-form").trigger("submit");
    assert.equal(page.calls.length,0);
    assert.equal(page.get("-text").value,text);
    assert.match(page.get("-guide-note").textContent,/尚未派工/);
  }
  for (const text of ["帮我设计","生成","请帮我创建一下","create","简报和头脑风暴哪个合适","做点什么",
    "我的设计稿想用回合制","机制怎么调整？","如何创建简报","生成 GDD 需要什么吗","这个机制我想再修改一下","我希望简报里突出合作机制","先不要生成简报，只讨论核心循环","先讨论核心循环，不要生成简报","只讨论简报结构","Don't draft the brief, just discuss it"]) {
    write(page,text);
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.kind,undefined);
    await page.response({turn:turn("completed",{kind:"chat",text})});
    assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
  }
  write(page,"讨论一次战斗");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind,undefined);
  await page.response({turn:turn("completed",{kind:"chat",text:"讨论一次战斗"})});
  assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
  assert.equal(page.get("-text").value,"");
  write(page,"创建简报");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind,"design");
  await page.response({turn:turn("completed",{kind:"design",text:"创建简报"})});
  assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
  page.get("-mode-exit").trigger("click");
  assert.equal(page.get("-mode-label").hidden,true);
});
async function referencedDesign(designFirst) {
  const page = browser();
  page.chat.update();
  await page.response({thread_id:"thread-a", turns:[
    turn("completed", {kind:"design", operation_id:"design-child", text:"Harbor design"}),
  ]});
  page.get("-children-toggle").trigger("click");
  if (designFirst) choose(page, "design");
  page.get("-ask-child").trigger("click");
  if (!designFirst) choose(page, "design");
  return page;
}

test("Progress questions stay local across modes and never consume the next child reference", async () => {
  for (const mode of ["chat","design","research"]) {
    const page=await referencedDesign(true);
    if (mode==="research") choose(page,"research");
    if (mode==="chat") page.get("-mode-exit").trigger("click");
    const flow=page.element("project-flow");
    flow.readProgress=id=>id==="a" && {source:"Harbor GDD",steps:[
      {id:"brief",title:"游戏简报",status:"done",label:"已完成"},
      {id:"draft",title:"设计稿",status:"answer",label:"待回复"}]};
    for(const question of ["当前什么阶段，什么进度，下一步需要做什么？","现在到哪一步了","目前进度如何","目前项目进展到哪了","当前到哪个阶段了","进度查询","下一步？","What should we do next?"]) {
      write(page,question);
      page.get("-form").trigger("submit");
      assert.equal(page.calls.length,0,question);
      assert.equal(page.get("-text").value,"");
      const answer=page.get("-timeline").children.at(-1).children[1].textContent;
      assert.match(answer,/1\/2.*Harbor GDD/);
      assert.match(answer,/设计稿（待回复）/);
      assert.match(answer,/下一步.*子会话/);
      assert.equal(page.get("-reference").hidden,mode==="research");
    }
    flow.readProgress=()=>undefined;
    write(page,"当前进度");
    page.get("-form").trigger("submit");
    assert.match(page.get("-timeline").children.at(-1).children[1].textContent,/暂时无法核对/);
    if(mode!=="research"){
      write(page,"玩家下一步需要做什么？");
      page.get("-form").trigger("submit");
      assert.equal(page.calls[0].body.skill_reference,"design-child");
    }
  }
});

test("A running task queues text but answers progress locally without a second dispatch",async()=>{
  const page=browser();
  page.chat.update();
  await page.response({thread_id:"thread-a",turns:[turn("running")]});
  const flow=page.element("project-flow");
  flow.readProgress=()=>({source:"Current GDD",steps:[{id:"draft",title:"设计稿",status:"active",label:"进行中"}]});
  write(page,"创建简报");
  assert.equal(page.get("-send").disabled,false);
  assert.equal(page.get("-send").title,"发送（加入队列）");
  page.get("-form").trigger("submit");
  assert.equal(page.get("-text").value,"");
  assert.equal(page.get("-queue-list").children.length,1);
  assert.equal(page.calls.length,0);
  write(page,"现在进度怎么样？");
  assert.equal(page.get("-send").disabled,false);
  page.get("-form").trigger("submit");
  assert.match(page.get("-timeline").children.at(-1).children[1].textContent,/无需重复启动/);
  assert.equal(page.get("-send").disabled,true);
  assert.equal(page.get("-queue-list").children.length,1);
  assert.equal(page.calls.length,0);
});

test("Main discussion with GDD sends ordinary input once in either activation order", async () => {
  for (const designFirst of [true,false]) {
    for (const text of ["我觉得应该改成回合制", "这个机制怎么调整？", "玩家下一步需要做什么？", "我希望简报里突出合作机制"]) {
      const page = await referencedDesign(designFirst);
      write(page,text);
      page.get("-form").trigger("submit");
      assert.equal(page.calls.length,1,text);
      const {body} = page.calls[0];
      assert.equal(body.kind,undefined);
      assert.equal(body.text,text);
      assert.equal(body.skill_reference,"design-child");
      await page.response({turn:turn("completed",{sequence:2,text})});
      assert.equal(page.get("-text").value,"");
      assert.equal(page.get("-reference").hidden,true);
      assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
    }
  }
});

test("Clearing or toggling off main discussion preserves the design draft without a reference", async () => {
  for (const control of ["-reference-clear","-ask-child"]) {
    const page = await referencedDesign(true);
    write(page,"创建简报");
    page.get(control).trigger("click");
    assert.equal(page.get("-reference").hidden,true);
    assert.equal(page.get("-reference-title").textContent,"");
    assert.equal(page.get("-text").value,"创建简报");
    assert.equal(page.calls.length,0);
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.kind,"design");
    assert.equal(page.calls[0].body.skill_reference,undefined);
  }
});

test("Research never inherits private drafts, saved topics, or a design reference", async () => {
  const page = browser();
  page.chat.update();
  await page.response({research:{choice:"enabled",generation:1}});
  write(page,"Public topic PRIVATE");
  page.chat.focusResearch("Public topic PRIVATE");
  assert.equal(page.get("-text").value,"");
  write(page,"Public topic");
  page.get("-mode-exit").trigger("click");
  assert.equal(page.get("-text").value,"Public topic PRIVATE");
  choose(page,"design");
  assert.equal(page.get("-next-action").textContent,"填写公开研究主题");
  page.get("-next-action").trigger("click");
  assert.equal(page.get("-text").value,"Public topic");
  page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls[0].body.kind,"research");
  assert.doesNotMatch(JSON.stringify(page.calls[0].body), /PRIVATE|skill_reference|attachment/);
});
test("Explicit activation recommends research even after a previous hint", async () => {
  const page = browser();
  page.chat.update();
  await page.response({research:{choice:"enabled",generation:1},research_suggested:true});
  choose(page,"design");
  assert.equal(page.get("-next-action").textContent,"填写公开研究主题");
  assert.match(page.get("-guide-text").textContent,/^建议先进行公开研究/);
  assert.equal(page.get("-research-skip").hidden,false);
});

test("Re-entering shows the hint without sending anything", async () => {
  const page = browser();
  page.chat.update();
  await page.response({research:{choice:"enabled",generation:3}});
  choose(page,"design");
  assert.equal(page.get("-next-action").textContent,"填写公开研究主题");
  page.get("-mode-exit").trigger("click");
  choose(page,"design");
  assert.equal(page.get("-next-action").textContent,"填写公开研究主题");
  assert.equal(page.calls.length,0);
});

test("A TXT cannot stand in for the design intent and survives clarification", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  choose(page,"design");
  const picker = page.get("-attachment-file");
  picker.files = [{name:"draft.txt",size:3,arrayBuffer:async()=>new TextEncoder().encode("txt").buffer}];
  await picker.trigger("change");
  write(page,"帮我设计");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  assert.equal(page.get("-text").value,"帮我设计");
  assert.match(page.get("-attachment-name").textContent,/draft.txt/);
  write(page,"头脑风暴：选择 red or blue");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind,"design");
  assert.equal(page.calls[0].body.attachment.filename,"draft.txt");
});

test("Automatic guidance checks project-wide research, not only the visible conversation",async()=>{
  for (const [choice,task,offer] of [
    ["enabled",null,true],["skipped",null,false],["undecided",null,false],
    ["enabled",{task_id:"done",current:true,status:"completed"},false],
    ["enabled",{task_id:"old",current:false,status:"completed"},false],
    ["enabled",{task_id:"busy",current:true,status:"running"},false],
  ]) {
    const page=browser();
    page.change({option_state:{research_task:task}});
    page.chat.update();
    await page.response({research:{choice,generation:1},research_suggested:true});
    write(page,"我要如何开始工作？");
    page.get("-form").trigger("submit");
    const answer=page.get("-timeline").children.at(-1).children[1].textContent;
    assert.equal(answer.startsWith("建议先进行公开研究"),offer);
    assert.equal(page.get("-guide-text").textContent.startsWith("建议先进行公开研究"),offer);
    assert.equal(page.get("-next-action").textContent==="填写公开研究主题",offer);
    assert.equal(page.calls.length,0);
  }
});

test("Saving the brief supersedes the first research offer while design stays active", async () => {
  const page = browser(), research = {choice:"enabled",generation:1};
  page.chat.update();
  await page.response({thread_id:"thread-a",research});
  choose(page,"design");
  assert.equal(page.get("-next-action").textContent,"填写公开研究主题");
  const activity = {...turn("completed").task,gds:{workflow_id:"gds-create-game-brief"}};
  await page.poll();
  await page.response({thread_id:"thread-a",research,research_suggested:true,
    guide_inputs:{briefs:[{filename:"Tide.md",version_id:"current"}]},
    turns:[turn("completed",{kind:"design",activity})]});
  assert.equal(page.get("-mode-name").textContent,"开始GDD创作");
  assert.equal(page.get("-next-action").textContent,"继续设计");
  assert.match(page.get("-guide-text").textContent,/简报已保存/);
});
test("A non-main design composer cannot offer or acknowledge project research", async () => {
  const page = browser();
  page.chat.update();
  const threads = ["thread-a","other"].map((thread_id,i)=>({thread_id,sequence:i+1,title:thread_id}));
  await page.response({thread_id:"thread-a",threads});
  page.get("-threads").value="other";
  page.get("-threads").trigger("change");
  const away = {thread_id:"other",main_thread_id:"thread-a",threads};
  await page.response({...away,research:{choice:"enabled",generation:1}});
  choose(page,"design");
  assert.notEqual(page.get("-next-action").textContent,"填写公开研究主题");
  await page.poll();
  await page.response({...away,research:{choice:"undecided",generation:0}});
  assert.equal(page.get("-research-skip").hidden,true);
  page.get("-research-skip").trigger("click");
  assert.equal(page.calls.length,0);
});

test("GDD input rejects ambiguous history until the owning thread supplies one exact brief", async () => {
  const page = browser(), a = {filename:"Tide.md",version_id:"a".repeat(64)}, b = {...a,version_id:"b".repeat(64)};
  page.chat.update();
  const respond = briefs => page.response({guide_inputs:{briefs}});
  await respond([]);
  choose(page,"design");
  write(page,"生成 GDD");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  assert.match(page.get("-guide-note").textContent,/简报/);
  const picker = page.element("guide-brief");
  await page.poll();
  await respond([a,b]);
  assert.equal(picker.value,"");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  assert.equal(page.get("-text").value,"生成 GDD");
  assert.equal(page.element("guide-brief-row").hidden,true);
  await page.poll();
  await respond([b]);
  assert.equal(picker.value,b.version_id);
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.design_selection.brief,b.version_id);
});

test("a further GDD generation needs consent before sending and cancellation keeps the prompt",async()=>{
  const page=browser(), item={filename:"Tide.md",version_id:"a".repeat(64),ready:true};
  page.chat.update();
  const draft = {...item,version_id:"b".repeat(64)};
  await page.response({guide_inputs:{briefs:[item],drafts:[draft]}});
  choose(page,"design");
  write(page,"生成 GDD");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  assert.equal(page.get("-text").value,"生成 GDD");
  page.approve();
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,1);
  assert.equal(page.calls[0].body.design_selection.brief,item.version_id);
  assert.equal(page.calls[0].body.design_selection.replace_gdd,draft.version_id);
});

test("a new brief request pins the visible previous brief",async()=>{
  const page=browser(), item={filename:"Brief.md",version_id:"c".repeat(64)};
  page.chat.update();
  await page.response({guide_inputs:{briefs:[item],drafts:[]}});
  choose(page,"design");
  write(page,"创建游戏简报");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.design_selection.replace_brief,item.version_id);
});

test("A new verified head in the current thread supersedes its previous brief", async () => {
  const page=browser(), a={filename:"One.md",version_id:"a"}, b={filename:"Two.md",version_id:"b"};
  page.chat.update();
  await page.response({guide_inputs:{briefs:[a]}});
  choose(page,"design");
  assert.equal(page.element("guide-brief").value,"a");
  await page.poll();
  await page.response({guide_inputs:{briefs:[b]}});
  assert.equal(page.element("guide-brief").value,"b");
  assert.equal(page.element("guide-brief-row").hidden,true);
});

test("A second GDD invalidates an automatic branch default and incomplete choices never dispatch", async () => {
  const page=browser(), a={filename:"A.md",version_id:"a",ready:true}, b={filename:"B.md",version_id:"b",ready:false};
  page.chat.update();
  await page.response({guide_inputs:{briefs:[],drafts:[a]}});
  choose(page,"design");
  const pick=page.element("guide-draft");
  assert.equal(pick.value,"a");
  assert.equal(page.element("guide-draft-row").hidden,true);
  await page.poll();
  await page.response({guide_inputs:{briefs:[],drafts:[b,a]}});
  assert.equal(pick.value,"");
  write(page,"Create UX");
  for (const id of ["","b"]) {
    if(id){await page.poll();await page.response({guide_inputs:{briefs:[],drafts:[b]}})}
    assert.equal(pick.value,id);
    page.get("-form").trigger("submit");
    assert.equal(page.calls.length,0);
    assert.match(page.get("-guide-note").textContent,/GDD/);
  }
  await page.poll();
  await page.response({guide_inputs:{briefs:[],drafts:[a]}});
  assert.equal(pick.value,"a");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.design_selection.draft,"a");
});

test("The requested document takes priority over descriptive branch terms", async () => {
  for (const [text,key] of [["基于已采纳的《单键信标》简报创建精简完整的 GDD 草稿。无需叙事或额外功能。","brief"],
    ["生成一份包含视觉反馈的 GDD","brief"],["创建带有叙事选择的设计稿","brief"],
    ["Create a GDD with UX","brief"],["请参考刚创建的 GDD。核对视觉与交互。","draft"],["基于 GDD 创建叙事","draft"],["核对 GDD 的视觉与交互","draft"],
    ["核对视觉与交互规范","draft"],["核对项目交互标准","draft"],["Check UX standard","draft"],
    ["Create UX for the GDD","draft"],["根据简报生成 GDD","brief"],["基于简报创建叙事","draft"],
    ["Create UX from the brief","draft"],["根据简报核对视觉","draft"]]) {
    const page=browser(), input={filename:"Tide.md",version_id:"a".repeat(64),ready:true};
    page.chat.update();
    await page.response({guide_inputs:{briefs:[input],drafts:[input]}});
    page.approve();
    choose(page,"design");
    write(page,text);
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.design_selection[key],input.version_id,text);
  }
});

test("Switching GDD updates the next action without waiting for a project revision", async () => {
  const page=browser();
  page.chat.update();
  const drafts=["A","B"].map(id=>({filename:id+".md",version_id:id,source_id:id,ready:true}));
  const activity={...turn("awaiting_answer").task,task_id:"ux-a",base_revision:4,
    gds:{workflow_id:"gds-ux",source_id:"A",checkpoint:{id:"first",question:"Action?",choices:[],branch_input:{source_id:"A"}}}};
  const picker=page.element("guide-draft");
  for (const [i,id] of ["A","B","A"].entries()) {
    if(i)await page.poll();
    await page.response({thread_id:"thread-a",guide_inputs:{briefs:[],drafts:drafts.filter(d=>d.source_id===id)},
      turns:[turn("completed",{kind:"design",activity})]});
    if(!i)choose(page,"design");
    assert.equal(picker.value,id);
    assert.equal(page.get("-next-action").textContent==="继续设计任务",id==="A");
  }
});

test("An unlinked working GDD directs the creator to its own summary without sending", async () => {
  const page=browser();
  page.chat.update();
  const draft={filename:"gdd.md",version_id:"a",ready:false,brief_verified:false};
  const brief={filename:"brief.md",version_id:"b"};
  await page.response({guide_inputs:{briefs:[brief],drafts:[draft]}});
  choose(page,"design");
  write(page,"Create UX");
  page.get("-form").trigger("submit");
  assert.match(page.get("-guide-note").textContent,/摘要.*确认简报关联/);
  assert.equal(page.calls.length,0);
});

test("An unlinked TXT asks for a verified brief instead of rewriting the original", async () => {
  const page=browser();
  page.chat.update();
  const draft={filename:"Old.txt",version_id:"a",ready:false,brief_verified:false};
  await page.response({guide_inputs:{briefs:[],drafts:[draft]}});
  choose(page,"design");
  write(page,"Create UX");
  page.get("-form").trigger("submit");
  assert.match(page.get("-guide-note").textContent,/复用简报/);
  assert.equal(page.calls.length,0);
});

test("Explicit game briefs ignore design terms with or without an available draft", async () => {
  const draft={filename:"Tide.md",version_id:"a".repeat(64),ready:true};
  for (const drafts of [[],[draft]]) {
    for (const text of ["创建一份叙事解谜游戏简报","创建简报，核心玩法是叙事解谜","创建视觉交互游戏简报",
      "Create a game brief with UX and narrative","生成游戏简报，之后再讨论 GDD"]) {
      const page=browser();
      page.chat.update();
      await page.response({guide_inputs:{briefs:[],drafts}});
      choose(page,"design");
      write(page,text);
      page.get("-form").trigger("submit");
      assert.equal(page.calls.length,1,text);
      assert.equal(page.calls[0].body.kind,"design");
      assert.equal(page.calls[0].body.design_selection,undefined);
    }
  }
});

test("Saved legacy pins never substitute for current thread heads after switching projects", async () => {
  const page=browser(new Map(),"workspace",null,true);
  const a={filename:"A.md",version_id:"a".repeat(64),sha256:"1".repeat(64),ready:true};
  const b={...a,filename:"B.md",version_id:"b".repeat(64)};
  const pin={version_id:a.version_id,sha256:a.sha256};
  const original={brief:pin,draft:pin};
  async function load(project,choices,pins) {
    page.select(project,project);
    await page.response({thread_id:"t",guide_inputs:choices});
    assert.equal(page.calls[0].route,"/api/projects/chat/view");
    await page.response({...page.calls[0].body, revision:3, children:[],references:[],issues:[],
      view:{mode:"design",discussion:false,right_open:false,panel:"summary",selected:null,
        hidden:[],reference:null,drafts:[],...(pins && {design_inputs:pins})}});
  }
  const current={briefs:[a],drafts:[a]};
  const ambiguous={briefs:[b,a],drafts:[b,a]};
  for (const [project,choices,expected] of [["a",current,a.version_id],["b",ambiguous,""],
    ["a",current,a.version_id],["b",{briefs:[],drafts:[]},""]]) {
    await load(project,choices,original);
    for (const id of ["brief","draft"]) {
      assert.equal(page.element("guide-"+id).value,expected);
      assert.equal(page.element("guide-"+id+"-row").hidden,true);
    }
    assert.equal(page.calls.length,0);
  }
  await load("a",{briefs:[b],drafts:[{...a,sha256:"2".repeat(64)}]},original);
  assert.equal(page.element("guide-brief").value,b.version_id);
  assert.equal(page.element("guide-draft").dataset.digest,"2".repeat(64));
  assert.equal(page.calls.length,0);
});

test("The checks action refuses a missing source and reveals only the selected GDD", async () => {
  const page=browser(), checks=page.element("rule-checks"), requested=[];
  const drafts=["A","B"].map(id=>({version_id:"v"+id,filename:id+".md",source_id:id,ready:true}));
  page.change({design_inputs:drafts.map(d=>({id:d.source_id,revision:4}))});
  page.chat.update();
  await page.response({guide_inputs:{drafts,briefs:[]}});
  choose(page,"design");
  checks.tagName="DETAILS";
  checks.selectSource=id=>{ requested.push(id); return id==="B"; };
  assert.notEqual(page.get("-next-action").textContent,"查看 GDD 核验");
  assert.equal(page.element("guide-draft-row").hidden,true);
  assert.equal(page.element("guide-draft").value,"");
  assert.deepEqual(requested,[]);
  for (const id of ["A","B"]) {
    await page.poll();
    await page.response({guide_inputs:{briefs:[],drafts:drafts.filter(d=>d.source_id===id)}});
    assert.equal(page.element("guide-draft").value,"v"+id);
    assert.equal(page.get("-next-action").textContent,"查看 GDD 核验");
    page.get("-next-action").trigger("click");
    assert.equal(checks.open,id==="B");
    if (id==="A") assert.match(page.get("-guide-note").textContent,/重选/);
    else assert.equal(page.get("-guide-note").textContent,"");
  }
  assert.deepEqual(requested,["A","B"]);
  assert.equal(page.calls.length,0);
});

test("Only a verified guide head sets flow progress without opening an inspection", async () => {
  const page=browser(), calls=[];
  const drafts=["A","B"].map(id=>({version_id:"v"+id,filename:id+".md",source_id:id,ready:true}));
  const observed=[];
  page.element("project-flow").observe=v=>observed.push(v);
  page.element("rule-checks").selectSource=id=>{calls.push(id);return true;};
  page.chat.update();
  await page.response({guide_inputs:{drafts,briefs:[]}});
  choose(page,"design");
  assert.equal(observed.at(-1).designSource,undefined);
  for (const id of ["A","A","B"]) {
    await page.poll();
    await page.response({guide_inputs:{drafts:drafts.filter(d=>d.source_id===id),briefs:[]}});
    write(page,"Unsent");
    assert.equal(observed.at(-1).designSource,id);
    assert.equal(observed.at(-1).draftVersion,"v"+id);
    assert.equal(page.get("-text").value,"Unsent");
  }
  assert.deepEqual(calls,[]);
  assert.equal(page.calls.length,0);
});

test("public fact questions stay in design and only the corresponding service receipt is shown", async () => {
  const text = "游戏交互中的潮钟周期是多少？请核实公开资料 https://example.org/tide.txt";
  const page = browser();
  page.chat.update();
  await page.response({guide_inputs:{drafts:[],briefs:[]}});
  choose(page,"design");
  write(page,text);
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,1);
  assert.equal(page.calls[0].body.kind,"design");
  assert.equal(page.calls[0].body.text,text);
  assert.equal(page.calls[0].body.url,undefined);
  assert.equal(page.calls[0].body.design_selection,undefined);
  const material = {outcome:"read",source:"https://example.org/tide.txt",excerpt:"<b>Tide</b>"};
  const receipt = turn("completed",{kind:"design",text,material});
  await page.response({turn:receipt});
  const row = page.get("-timeline").children[1];
  assert.equal(row.dataset.materialOutcome,"read");
  assert.match(row.children[1].textContent,/<b>Tide<\/b>.*\n来源 https:\/\/example.org\/tide.txt\n仅读取，未保存文件。/);
  assert.equal(page.calls.length,0);
});

test("the service distinguishes failure, refusal, uncertainty and confirmed retention", async () => {
  for (const [outcome, expected] of [["failed",/获取失败/],["refused",/查证被拒绝/],
    ["unknown",/无法确认/],["saved",/已保存资料/]]) {
    const page=browser();
    page.chat.update();
    const material={outcome,excerpt:"Quoted",source:"https://example.org/actual.txt",file:"actual.txt"};
    await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design",material})]});
    const row=page.get("-timeline").children[1];
    assert.equal(row.dataset.materialOutcome,outcome);
    assert.match(row.children[1].textContent,expected);
    assert.doesNotMatch(row.children[1].textContent,/downloads\//);
    if(outcome==="saved") {
      await row.children[2].trigger("click");
      assert.match(page.get("-child-timeline").children[1].children[1].textContent,/downloads\/actual.txt/);
    }
    if(outcome!=="saved") assert.doesNotMatch(row.children[1].textContent,/已保存|actual.txt|Quoted/);
  }
});

test("using a public report for a GDD still requires its selected brief", async () => {
  for (const text of ["根据公开研究报告生成 GDD","Create a GDD from a public report about how clocks work"]) {
    const page = browser();
    page.chat.update();
    await page.response({guide_inputs:{drafts:[],briefs:[]}});
    choose(page,"design");
    write(page,text);
    page.get("-form").trigger("submit");
    assert.match(page.get("-guide-note").textContent,/还没有可用简报/);
    assert.equal(page.calls.length,0);
  }
});

test("Chinese restrictions following a URL survive normalization", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  choose(page,"design");
  const goal = "请核实公开 tide 周期 https://example.org/tide.txt";
  write(page,goal+"，禁止联网");
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,0);
  const text = goal+"，只读不要留档";
  write(page,text);
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind,"design");
  assert.equal(page.calls[0].body.text,text);
});

test("explicit discussion takes precedence over public fact checking", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  choose(page,"design");
  const text = "Let's talk about how to verify public tide facts https://example.org/tide.txt";
  write(page,text);
  page.get("-form").trigger("submit");
  assert.equal(page.calls.length,1);
  assert.equal(page.calls[0].body.kind,undefined);
  assert.equal(page.calls[0].body.text,text);
});

test("binary receipts report retention without claiming relevance", async () => {
  const page = browser();
  page.chat.update();
  const material={outcome:"binary",focus:"tide",source:"https://example.org/chart.pdf",file:"chart.pdf",bytes:123};
  await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design",material})]});
  const body=page.get("-timeline").children[1].children[1].textContent;
  assert.match(body,/关联尚未核实/);
  assert.doesNotMatch(body,/downloads\/chart.pdf/);
  await page.get("-children-toggle").trigger("click");
  assert.match(page.get("-child-timeline").children[1].children[1].textContent,/downloads\/chart.pdf/);
  assert.doesNotMatch(body,/相关的资料|tide|相关原文/);
});

test("external standards and URL-first questions use the verification route", async () => {
  for (const text of ["核对 WCAG 2.2 交互标准", "核实国家标准中的交互要求", "Check external UX standards",
    "https://example.org/harbor.txt，核实交互中的 tide 周期是多少？"]) {
    const page = browser();
    page.chat.update();
    await page.response({guide_inputs:{drafts:[],briefs:[]}});
    choose(page,"design");
    write(page,text);
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].body.kind,"design");
    assert.equal(page.calls[0].body.design_selection,undefined);
    assert.equal(page.calls[0].body.text,text);
  }
});
