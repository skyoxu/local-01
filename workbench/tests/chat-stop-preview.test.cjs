"use strict";

// AD-8. A live preview must retain the stop button and its exact target.
const assert = require("node:assert/strict");
const {test} = require("node:test");
const {browser, turn} = require("./project-chat-fixture.cjs");

test("the composer stops only the selected generation and rejects stale presses through preview updates", async () => {
  for (const change of [{task_id: "other"}, {operation_id: "other"}, {run: {generation: 4}},
                        {session_id: "other"}, {directory: "other"}]) {
    const page = browser();
    page.chat.update();
    const task = {...turn("running").task, task_id: "task", operation_id: "stable-operation", role: "project-chat",
      base_revision: 4, directory: "fixture", run: {generation: 3}};
    const show = (preview, target) => page.response({thread_id: "thread-a", native_task: target,
      turns: [turn("running", {task: target, preview})]});
    await show(null, task);
    const timeline = page.get("-timeline");
    const status = timeline.children.at(-1);
    const stop = page.get("-send");
    assert.equal(stop.dataset.action,"stop");
    assert.equal(status.children.length,2);
    stop.trigger("pointerdown");
    for (const preview of ["Part one", "Part one and two"]) {
      await page.poll();
      await show(preview, {...task});
      assert.equal(timeline.children[1].children[1].textContent, preview);
      assert.strictEqual(timeline.children.at(-1), status);
      assert.equal(stop.disabled,false);
    }
    await page.poll();
    const latest = {...task,...change};
    await show("Part one and two",latest);
    await stop.trigger("click");
    assert.equal(page.calls.length,0);
    stop.trigger("click");
    stop.trigger("click");
    assert.equal(page.calls.length,1);
    const control=page.calls[0];
    assert.equal(control.route,"/api/projects/execution/control");
    assert.equal(control.body.task_id,latest.task_id);
    assert.equal(control.body.operation_id,latest.operation_id);
    assert.equal(control.body.generation,latest.run.generation);
    assert.equal(control.body.action,"stop");
  }
});

test("late activity cannot undo a final or a newer operation on a completed design turn", async () => {
  const page = browser();
  page.chat.update();
  const parent = {...turn("completed").task, task_id:"parent", operation_id:"launch"};
  const child = {...parent, task_id:"child", operation_id:"answer", status:"completed", run:{generation:2},
    role:"design-child", gds:{workflow_id:"gds-create-game-brief", checkpoint:{id:"checkpoint"}}};
  const show = activity => page.response({thread_id:"thread-a", turns:[turn("completed", {
    kind:"design", operation_id:"launch", task:parent, activity,
  })], skills:[{operation_id:"launch", kind:"design", title:"Brief", sequence:1, activity}]});
  const status = () => page.get("-timeline").children[1].children[1].textContent;
  await show(child);
  for (const changed of [{status:"paused"}, {status:"running",run:{generation:1}}, {status:"unavailable"}]) {
    await page.poll();
    await show({...child, ...changed});
    assert.match(status(), /已完成/);
  }
  const later = {...child, operation_id:"later", status:"running", run:{generation:0}};
  await page.poll();
  await show(later);
  assert.match(status(), /正在执行/);
  await page.poll();
  await show(child);
  assert.match(status(), /正在执行/);
  await page.poll();
  await show({...later, status:"awaiting_answer"});
  assert.match(status(), /等待您确认\.\.\./);
  await page.poll();
  await show({...later, status:"cancelled", run:{generation:1}});
  await page.poll();
  await show({...later, status:"running", run:{generation:1}});
  assert.match(status(), /已取消/);
  await page.poll();
  await show({...later, task_id:"other"});
  assert.match(status(), /正在执行/);
  assert.equal(page.calls.length, 0);
});

test("skill page keeps the newer nested operation and accepts later progress", () => {
  const vm = require("node:vm");
  const context = vm.createContext({});
  vm.runInContext(require("node:fs").readFileSync(__dirname + "/../web/execution-cursors.js", "utf8"), context);
  const activity = {task_id:"task", operation_id:"new", updated_utc:"2026-12-13T09:10:00Z", status:"running"};
  const skill = {operation_id:"parent", kind:"design", activity};
  const state = {skills:[skill], turns:[]};
  context.mergeChatSkills(state, [{...skill, activity:{...activity, operation_id:"old", updated_utc:"2026-12-13T09:00:00Z"}}]);
  assert.equal(state.skills[0].activity.operation_id, "new");
  context.mergeChatSkills(state, [{...skill, activity:{...activity, status:"completed"}}]);
  assert.equal(state.skills[0].activity.status, "completed");
});

// AD-8 / ADR-0031. Exercise both controls in the same live render pass.
test("a child discussion keeps its own stop and recovery across deltas, hiding and late history", async () => {
  const page = browser();
  page.chat.update();
  const task = {...turn("running").task, task_id:"main", operation_id:"main-op", role:"project-chat",
    directory:"one", run:{generation:1}, updated_utc:"01", base_revision:4};
  const child = {...task, task_id:"discussion", operation_id:"ask", session_id:"other", run:{generation:3}};
  const render = (target,preview) => page.response({thread_id:"thread-a",native_task:task,turns:[
    turn("completed",{kind:"design",operation_id:"start",task:{...turn("completed").task,task_id:"workflow"},
      discussion:[turn(target.status,{kind:"child_chat",thread_id:"child:workflow",operation_id:"ask",task:target,preview})]}),
    turn("running",{sequence:2,task,operation_id:"main-op",preview:"Main preview"})]});
  await render(child,"Child");
  page.get("-children-toggle").trigger("click");
  const timeline=page.get("-child-timeline");
  const control=()=>timeline.children.at(-1);
  const main=page.get("-timeline").children.at(-1);
  assert.equal(main.dataset.taskId,"main");
  assert.equal(control().dataset.taskId,"discussion");
  const edit=page.get("-child-text");
  edit.value="Next question";
  edit.trigger("input");
  const stop=control().children[2];
  stop.children[0].trigger("click");
  const confirm=stop.children[1].children[1];
  await page.poll();
  await render(child,"Child preview");
  assert.equal(timeline.children.at(-2).children[1].textContent,"Child preview");
  assert.equal(control().children[2],stop);
  assert.equal(page.focused.at(-1),confirm);
  page.get("-children-close").trigger("click");
  await confirm.trigger("click");
  assert.equal(page.calls.length,0);
  page.get("-children-toggle").trigger("click");
  assert.equal(edit.value,"Next question");
  const fresh=control().children[2];
  fresh.children[0].trigger("click");
  fresh.children[1].children[1].trigger("click");
  assert.deepEqual(structuredClone(page.calls[0].body),{name:"Harbor",project_id:"a",task_id:"discussion",
    operation_id:"ask",generation:3,action:"stop"});
  const paused={...child,status:"paused",run:{generation:3,dispatch_state:"uncertain",stop_checkpoint:{cursor:8,status:"running"}},
    diagnostic:"stopped_outcome_unknown",updated_utc:"02"};
  await page.response(paused);
  await page.poll();
  await render(paused,null);
  assert.match(control().children[1].textContent,/可能已发送/);
  assert.equal(page.get("-child-send").disabled,true);
  assert.equal(edit.disabled,false);
  await page.poll();
  await render(child,"Late");
  assert.match(control().children[1].textContent,/先核对/);
  assert.equal(page.get("-timeline").children.at(-1),main);
  assert.equal(edit.value,"Next question");
  const unsent={...paused,run:{generation:3,dispatch_state:"not_sent"},diagnostic:"dispatch_not_sent",updated_utc:"03"};
  await page.poll();
  await render(unsent,null);
  assert.match(control().children[1].textContent,/重试原任务/);
  await page.poll();
  await render({...child,run:{generation:4}},"Retried");
  assert.equal(control().children[2].children[0].hidden,false);
  await confirm.trigger("click");
  assert.equal(page.calls.length,0);
});

test("interview acknowledgements keep edits and selection independent of the submitted answer", async () => {
  const page=browser();
  page.chat.update();
  const activity={...turn("completed").task,task_id:"brief",operation_id:"stage",role:"design-child",
    gds:{workflow_id:"gds-create-game-brief",checkpoint:{id:"stage",step:"brief"}}};
  const question={id:"one",round:1,status:"awaiting_answer",decision:"Who?",sources:[{line:1}]};
  const session={id:"interview",project_revision:4,version:1,status:"active",source:{filename:"brief.md",version_id:"B"},
    offer:{task_id:"brief"},asked:[question]};
  await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design",activity})],
    guide_inputs:{interviews:{brief:session}}});
  page.get("-children-toggle").trigger("click");
  await page.response({task_id:"brief",status:"completed",history:[],artifacts:[]});
  const input=page.get("-child-text");
  input.value="Players";
  input.trigger("input");
  const sent=page.get("-child-form").trigger("submit");
  assert.equal(page.calls[0].body.answer,"Players");
  assert.equal(input.readOnly,false);
  assert.equal(input.disabled,false);
  assert.equal(page.get("-child-send").disabled,true);
  input.value="Next draft";
  input.trigger("input");
  page.get("-text").value="Main draft";
  page.get("-text").trigger("input");
  await page.response({...session,version:2,operation_id:page.calls[0].body.operation_id,
    asked:[{...question,status:"answered",answer:"Players"}]});
  await sent;
  assert.equal(input.value,"Next draft");
  assert.equal(page.get("-text").value,"Main draft");
  assert.equal(page.calls.length,0);
});

test("either composer rejects non-TXT before reading bytes and keeps unsent text", async () => {
  const page=browser();
  page.chat.update();
  await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design"})]});
  page.get("-children-toggle").trigger("click");
  for (const prefix of ["","-child"]) {
    const field=page.get(prefix+"-text");
    field.value="Unsent "+prefix;
    field.trigger("input");
    const picker=page.get(prefix+"-attachment-file");
    picker.files=[{name:"wrong.txt.html",size:9,arrayBuffer(){assert.fail("unexpected file read");}}];
    await picker.trigger("change");
    assert.match(page.get(prefix+"-attachment-note").textContent,/只接受/);
    assert.equal(field.value,"Unsent "+prefix);
  }
  assert.equal(page.calls.length,0);
});

test("late interview acknowledgement restores newer edits after reload and project switch without replay", async () => {
  for (const switchProject of [false,true]) {
    const storage=new Map();
    const page=browser(storage,"workspace",null,"owner");
    const activity={...turn("completed").task,task_id:"brief",operation_id:"stage",role:"design-child",
      gds:{workflow_id:"gds-create-game-brief",checkpoint:{id:"stage",step:"brief"}}};
    const child=turn("completed",{kind:"design",activity});
    const id=child.operation_id;
    const question={id:"one",round:1,status:"awaiting_answer",decision:"Who?",sources:[{line:1}]};
    const session={id:"interview",project_revision:4,version:1,status:"active",source:{filename:"brief.md",version_id:"B"},
      offer:{task_id:"brief"},asked:[question]};
    const accepted={...session,version:2,asked:[{...question,status:"answered",answer:"Players"}]};
    async function load(target,revision,drafts,interview){
      await target.response({thread_id:"thread-a",turns:[child],guide_inputs:{interviews:{brief:interview}}});
      await target.response({...target.calls[0].body,children:[{id,operation_id:id,title:"Task",kind:"design"}],
        revision,issues:[],references:[],view:{mode:"chat",panel:"child",selected:id,
          discussion:false,right_open:true,hidden:[],reference:null,drafts}});
      if(target.calls[0]?.route.endsWith("/parent-result"))
        await target.response({task_id:"brief",status:"completed",history:[],artifacts:[]});
    }
    page.chat.update();
    await load(page,4,[{slot:"child",child:id,checkpoint:"one",text:"Players",versions:[]}],session);
    const sent=page.get("-child-form").trigger("submit");
    await new Promise(resolve=>setImmediate(resolve));
    const ack=page.calls.shift();
    assert.equal(ack.route,"/api/projects/interview");
    page.get("-child-text").value="Next draft";
    page.get("-child-text").trigger("input");
    page.get("-text").value="Main draft";
    page.get("-text").trigger("input");
    let fresh;
    if(switchProject){
      page.select("b","Clock");
      await page.response({thread_id:"other"});
      await page.response({...page.calls[0].body,children:[],revision:0,issues:[],references:[],view:null});
      page.select("a","Harbor");
      fresh=page;
    }else{
      fresh=browser(storage,"workspace",null,"owner");
      fresh.chat.update();
    }
    await load(fresh,5,[],accepted);
    assert.equal(fresh.get("-child-text").value,"Next draft");
    assert.equal(fresh.get("-text").value,"Main draft");
    const save=fresh.calls[0];
    assert.equal(save.route,"/api/projects/chat/view");
    assert.equal(save.body.revision,5);
    assert.equal(save.body.view.drafts.find(d=>d.child===id).checkpoint,null);
    assert.ok(!save.body.view.drafts.some(d=>d.text==="Players"));
    await fresh.response({...save.body,revision:6});
    ack.resolve({...accepted,project_id:"a",operation_id:ack.body.operation_id,view_revision:5});
    await sent;
    assert.ok(!fresh.calls.some(c=>c.route.endsWith("/interview")));
    assert.equal(fresh.get("-child-text").value,"Next draft");
  }
});

test("a paused or unavailable discussion cannot block an independent interview answer", async () => {
  for (const status of ["paused","missing_session"]) {
    const page=browser();
    page.chat.update();
    const activity={...turn("completed").task,task_id:"brief",operation_id:"stage",role:"design-child",
      gds:{workflow_id:"gds-create-game-brief",checkpoint:{id:"stage",step:"brief"}}};
    const question={id:"one",round:1,status:"awaiting_answer",decision:"Who?",sources:[{line:1}]};
    const session={id:"interview",project_revision:4,version:1,status:"active",source:{filename:"brief.md",version_id:"B"},
      offer:{task_id:"brief"},asked:[question]};
    const discussion=[turn(status,{operation_id:"aside",kind:"child_chat",text:"Aside"})];
    await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design",activity,discussion})],
      guide_inputs:{interviews:{brief:session}}});
    page.get("-children-toggle").trigger("click");
    await page.response({task_id:"brief",status:"completed",history:[],artifacts:[]});
    page.get("-discussion").trigger("click");
    assert.equal(page.get("-child-send").disabled,true);
    page.get("-discussion").trigger("click");
    const input=page.get("-child-text");
    input.value="Players";
    input.trigger("input");
    assert.equal(page.get("-child-send").disabled,false);
    const sent=page.get("-child-form").trigger("submit");
    assert.equal(page.calls[0].route,"/api/projects/interview");
    assert.equal(page.calls[0].body.question_id,"one");
    assert.equal(page.get("-child-send").disabled,true);
    await page.response({...session,version:2,operation_id:page.calls[0].body.operation_id,
      asked:[{...question,status:"answered",answer:"Players"}]});
    await sent;
    assert.equal(page.calls.length,0);
  }
});

test("interview edits retain both drafts and never enter a later question after ACK or reload", async () => {
  for (const mode of ["normal","reload","abort","history"]) {
    const reload=mode==="reload"||mode==="abort";
    const storage=new Map();
    const open=()=>browser(storage,"workspace",null,"owner");
    const activity={...turn("completed").task,task_id:"brief",operation_id:"stage",role:"design-child",
      gds:{workflow_id:"gds-create-game-brief",checkpoint:{id:"stage",step:"brief"}}};
    const child=turn("completed",{kind:"design",activity});
    const id=child.operation_id;
    const question={id:"one",round:1,status:"awaiting_answer",decision:"Who?",sources:[{line:1}]};
    const session={id:"interview",project_revision:4,version:1,status:"active",source:{filename:"brief.md",version_id:"B"},
      offer:{task_id:"brief"},asked:[question]};
    const aside={slot:"child",child:id,checkpoint:null,text:"Separate discussion",versions:[]};
    const initial={...aside,checkpoint:"one",text:"Players"};
    async function load(page,revision,drafts,interview){
      page.chat.update();
      await page.response({thread_id:"thread-a",turns:[child],guide_inputs:{interviews:{brief:interview}}});
      await page.response({...page.calls[0].body,children:[{id,operation_id:id,title:"Task",kind:"design"}],
        revision,issues:[],references:[],view:{mode:"chat",panel:"child",selected:id,
          discussion:false,right_open:true,hidden:[],reference:null,drafts}});
      if(page.calls[0]?.route.endsWith("/parent-result"))
        await page.response({task_id:"brief",status:"completed",history:[],artifacts:[]});
    }
    const original=open();
    await load(original,4,[initial,aside],session);
    const sent=original.get("-child-form").trigger("submit");
    await new Promise(resolve=>setImmediate(resolve));
    const ack=original.calls.shift();
    assert.equal(ack.route,"/api/projects/interview");
    const operation=ack.body.operation_id;
    const answered={...question,status:"answered",answer:"Players",answer_operation_id:operation};
    const accepted={...session,version:2,asked:[answered]};
    const finish=async()=>{
      ack.resolve({...accepted,project_id:"a",operation_id:operation,view_revision:5});
      await sent;
    };
    original.get("-child-text").value="Kept late text";
    original.get("-child-text").trigger("input");
    assert.equal(original.calls.length,0);
    const aborted=mode==="abort"||mode==="history";
    if(aborted){
      ack.reject(new TypeError("Failed to fetch"));
      await sent;
      assert.ok(!original.calls.some(c=>c.body.view));
    }
    const page=reload?open():original;
    if(reload)await load(page,5,[aside],accepted);
    else if(aborted){
      await page.poll();
      await page.response({thread_id:"thread-a",turns:[child],guide_inputs:{interviews:{brief:accepted}}});
    }else await finish();
    assert.equal(page.get("-child-text").value,aside.text);
    assert.match(page.get("-previous-draft").textContent,/可复制.*Kept late text/);
    const save=page.calls[0];
    assert.equal(save.route,"/api/projects/chat/view");
    assert.equal(save.body.revision,5);
    const kept={...aside,checkpoint:"interview-edit:"+operation,text:"Kept late text"};
    assert.deepEqual(structuredClone(save.body.view.drafts),[aside,kept]);
    await page.response({...save.body,revision:6});
    if(mode==="reload")await finish();
    page.get("-text").value="Main still editable";
    page.get("-text").trigger("input");
    const update=page.calls[0];
    assert.equal(update.route,"/api/projects/chat/view");
    assert.equal(update.body.revision,6);
    await page.response({...update.body,revision:7});
    assert.equal(page.calls.length,0);
    const next=open();
    await load(next,7,update.body.view.drafts,{...accepted,version:3,asked:[answered,{...question,id:"two"}]});
    assert.equal(next.get("-child-text").value,"");
    assert.equal(next.get("-text").value,"Main still editable");
    assert.match(next.get("-previous-draft").textContent,/可复制.*Kept late text/);
    assert.ok(!next.calls.some(c=>c.route!=="/api/projects/chat/view"));
    next.get("-discussion").trigger("click");
    assert.equal(next.get("-child-text").value,aside.text);
  }
});
