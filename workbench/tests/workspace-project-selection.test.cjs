"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");
const { Element } = require("./handoff-browser-fixture.cjs");

const tick = () => new Promise(resolve => setImmediate(resolve));

test("opening projects renders the main status and materials and updates the sidebar selection", async () => {
  const elements = new Map();
  const makeElement = tag => {
    const element = new Element(tag);
    element.reset = () => {};
    element.setAttribute = (name, value) => { element[name] = value; };
    element.classList = { toggle() {} };
    return element;
  };
  const get = id => {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  };
  const storage = new Map([["local01.session", "fixture-session"]]);
  const projects = [
    { name: "Harbor", id: "harbor", status: "ready", revision: 2, design_source: "gdd.txt",
      design_preview: { status: "ready", text: "Harbor design." } },
    { name: "Clock", status: "needs_initialization" },
  ];
  const controller = () => ({ update() {} });
  const context = vm.createContext({
    document: { getElementById: get, querySelectorAll: () => [], createElement: makeElement },
    sessionStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    bindWorkbenchRequest: () => async (route, input) => {
      if (route === "/api/opencode/login") return { workspace_id: "home", status: "connected" };
      if (route === "/api/operation") return {role: "operator", can_confirm: false, storage_id:"c".repeat(64)};
      if (route === "/api/browser/identity") return { workspace_id: "home" };
      if (route === "/api/projects") return { root_id: "root", projects };
      assert.equal(route, "/api/projects/open");
      assert.equal(input.root_id, "root");
      return { project: projects.find(project => project.name === input.name) };
    },
    bindModelPicker: () => () => {}, bindLocalLogin: controller, bindArtifactCatalog: controller,
    bindExecution: () => ({ ...controller(), observedRevision: project => project.revision }),
    bindProjectChatPanels: controller, bindProjectOptions: controller, bindInterview: controller,
    bindHandoffReview: controller, bindProjectChat: controller,
    newerOptionState: () => null, mergeDesignInputs: () => [],
  });
  const fixtureRequest = context.bindWorkbenchRequest;
  vm.runInContext(readFileSync(path.join(__dirname, "../../workbench-ui/src/live/workspace-request.js"), "utf8"), context);
  context.bindWorkbenchRequest = fixtureRequest;
  for (const name of ["handoff-confirmation-records.js","research-resume.js", "project-list.js", "conversation-dispatch.js", "conversation-state.js", "workspace.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, "../web", name), "utf8"), context, { filename: name });
  }

  await tick();
  assert.equal(get("local01-chatgpt-login").hidden, true);
  const open = async index => {
    get("projects").children[index].children[0].trigger("click");
    await tick();
    assert.equal(get("app-error").hidden, true, get("app-error").textContent);
  };
  await open(0);
  assert.equal(get("active-title").textContent, "Harbor");
  assert.equal(get("active-note").textContent, "已就绪");
  assert.equal(get("summary-project").textContent, "Harbor");
  assert.equal(get("summary-revision").textContent, "v2");
  assert.equal(get("source-name").textContent, "gdd.txt");
  assert.equal(get("design-preview-text").textContent, "Harbor design.");
  assert.equal(get("projects").children[0].children[0]["aria-current"], "true");

  await open(1);
  assert.equal(get("active-note").textContent, "待初始化");
  assert.equal(get("summary-project").textContent, "Clock");
  assert.equal(get("initialize").hidden, false);
  assert.equal(get("projects").children[0].children[0]["aria-current"], "false");
  assert.equal(get("projects").children[1].children[0]["aria-current"], "true");
});

// AD-6/10, ADR-0031. A step is reported only for the selected, published root.
function workflow() {
  const context = vm.createContext({});
  for (const file of ["handoff-confirmation-records.js","research-resume.js","project-list.js"])
    vm.runInContext(readFileSync(path.join(__dirname,"../web",file),"utf8"),context);
  const list = new Element("ol"), summary = new Element("div");
  const select = context.bindProjectProgress({
    getElementById: id => id === "project-flow" ? list : summary,
    createElement(tag) {
      const el = new Element(tag);
      el.setAttribute = (key, value) => { el[key] = value; };
      return el;
    },
  });
  const drafts = ["A","B"].map(id => ({filename:"gdd.md", source_id:id, version_id:id+"v", sha256:id+"hash",
    ready:id==="A", brief_verified:id==="A", direction_ready:id==="A", narrative_ready:id==="A"}));
  const options = {project_id:"clock", revision:4, choices:{narrative:{choice:"undecided",generation:2}},
    narrative_suggestion:{source:{source_id:"A"}}, guide_inputs:{drafts,briefs:[{version_id:"brief"}]}};
  const project = {id:"clock",status:"ready",option_state:options};
  select(project,4,1);
  const row = key => list.children.find(node => node.dataset.step === key);
  const pick = id => list.observe({designSource:id,draftVersion:id && id+"v"});
  return {list,summary,row,project,options,select,pick};
}

test("workflow only inserts enabled narrative and numbers applicable steps without false running states", () => {
  const {list,summary,row,options,pick,select} = workflow();
  const order = () => list.children.map(item=>item.dataset.step);
  assert.deepEqual(order(),["brief","draft","mechanics","direction","review","sign","export"]);
  assert.equal(row("brief").dataset.status,"waiting");
  assert.equal(row("draft").dataset.status,"waiting");
  pick("A");
  assert.equal(row("brief").dataset.status,"done");
  assert.equal(row("draft").dataset.status,"done");
  assert.equal(row("direction").dataset.status,"done");
  assert.equal(row("mechanics").dataset.status,"waiting");
  assert.equal(row("review").dataset.status,"waiting");
  assert.ok(summary.children.slice(-3).every(item=>item.disabled));
  options.choices.narrative.choice = "enabled";
  list.observe({});
  assert.deepEqual(order(),["brief","draft","mechanics","narrative","direction","review","sign","export"]);
  assert.equal(list.readProgress("other"),undefined);
  assert.deepEqual(Array.from(list.readProgress("clock").steps, step=>step.status),
    list.children.map(item=>item.dataset.status));
  assert.equal(row("narrative").dataset.status,"done");
  for (const [i,item] of list.children.entries()) {
    assert.equal(item.children[0].className,"flow-icon");
    assert.equal(item.children[1].textContent,String(i+1)+".");
    assert.equal(item.children[2].className,"flow-title");
  }
  options.choices.narrative.choice = "declined";
  list.observe({});
  assert.equal(row("narrative"),undefined);
  assert.equal(row("direction").children[1].textContent,"4.");
  select({id:"harbor",status:"ready"},0,2);
  assert.equal(list.readProgress("clock"),undefined);
  assert.equal(list.readProgress("harbor"),undefined);
  assert.equal(row("direction").dataset.status,"waiting");
  assert.doesNotMatch(summary.children[0].textContent,/gdd.md/);
});

test("review identity is not approval, historical H1 and same-revision evidence never transfer", () => {
  const {list,row,pick,options} = workflow();
  const source={id:"A",revision:4,sha256:"Ahash"};
  const review={project_id:"clock",project_revision:4,source,review_id:"same",comparison:{
    baseline:{review_id:"same",confirmation_id:"one"}},combination:{blockers:[],ready_for_review:true}};
  const checks={project_id:"clock",project_revision:4,source,source_status:"current",save_evidence:{
    version_id:"Av",mechanics_ready:true,mechanics:{result_id:"ok"},jobs:[{kind:"mechanics",state:"completed",result_id:"ok"}]}};
  pick("A");
  list.observe({review,checks,exported:"one"});
  assert.equal(row("mechanics").dataset.status,"done");
  for (const step of ["review","sign","export"]) assert.equal(row(step).dataset.status,"waiting");
  checks.save_evidence.mechanics_ready=false;
  list.observe({});
  assert.equal(row("mechanics").dataset.status,"answer");
  assert.match(row("mechanics").title,/已提取，待核对/);
  checks.save_evidence.mechanics.result_id="foreign";
  list.observe({});
  assert.equal(row("mechanics").dataset.status,"waiting");
  checks.save_evidence.mechanics_ready=true;
  checks.save_evidence.mechanics.result_id="ok";
  checks.save_evidence.jobs[0].state="stale";
  list.observe({});
  assert.equal(row("mechanics").dataset.status,"waiting");
  checks.save_evidence.jobs[0].state="completed";
  options.choices.narrative.choice = "enabled";
  const task = {project_id:"clock",base_revision:4,choice_window:{scope:"narrative",generation:2,revision:4},
    status:"running",gds:{workflow_id:"gds-create-narrative",source_id:"B"}};
  list.observe({tasks:[task]});
  assert.equal(row("narrative").dataset.status,"done");
  pick("B");
  assert.equal(row("draft").dataset.status,"active");
  for (const key of ["brief","mechanics","direction"]) assert.equal(row(key).dataset.status,"waiting");
  assert.equal(row("narrative").dataset.status,"active");
  for (const patch of [{project_id:"different"},{base_revision:3},{option_current:false},
    {choice_window:{...task.choice_window,generation:1}},{status:"completed"}]) {
    list.observe({tasks:[{...task,...patch}]});
    assert.equal(row("narrative").dataset.status,"waiting");
  }
  list.observe({tasks:[{...task,status:"awaiting_answer"}]});
  assert.equal(row("narrative").dataset.status,"answer");
  pick(null);
  assert.equal(row("narrative").dataset.status,"waiting");
  list.observe({revision:5});
  assert.equal(row("narrative"),undefined);
});

test("new project dialog saves the research preference without entering research", async () => {
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/project-list.js"), "utf8"), context);
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const dialog = get("new-project-dialog");
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  const name = get("project-name");
  name.focus = () => { name.focused = true; };
  const selection = { value: "" };
  const form = get("project-form");
  form.elements = { namedItem: key => key === "project-research" && selection };
  form.reset = () => { name.value = selection.value = ""; };
  let requests = 0, research = 0;
  context.bindProjectCreation({ getElementById: get }, async (title, choice, report) => {
    requests++;
    assert.equal(choice, selection.value);
    if (title === "bad?") return report(new Error("invalid name"));
    return title === "Old" ? "exists" : "created";
  }, () => {
    assert.equal(dialog.open, false);
    research++;
  });
  const open = () => get("new-project").trigger("click");
  open();
  assert.ok(dialog.open && name.focused);
  name.value = "Canceled";
  get("cancel-project").trigger("click");
  assert.equal(dialog.open, false);
  assert.equal(requests, 0);
  open();
  assert.equal(name.value, "");
  name.value = "bad?";
  selection.value = "start";
  await form.trigger("submit");
  assert.ok(dialog.open && !name.disabled);
  assert.equal(get("project-form-error").textContent, "invalid name");
  assert.equal(name.value, "bad?");
  assert.equal(selection.value, "start");
  name.value = "New";
  const pending = form.trigger("submit");
  assert.equal(get("create-project").disabled, true);
  form.trigger("submit");
  await pending;
  assert.equal(requests, 2);
  assert.equal(research, 0);
  for (const [title, choice] of [["Old", "start"], ["Skip", "skip"], ["Later", ""]]) {
    open();
    name.value = title;
    selection.value = choice;
    await form.trigger("submit");
    assert.equal(dialog.open, false);
    assert.equal(research, 0);
  }
});

test("observer does not mount editors, probe login or restore prior selections (ADR-0035)", async () => {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element(id));
    return elements.get(id);
  };
  const reads = [], paths = [];
  const context = vm.createContext({
    document: {getElementById: get},
    sessionStorage: {getItem(key) { reads.push(key); return "paired"; }},
    fetch: async path => {
      paths.push(path);
      return {ok: true, json: async () => path === "/api/operation" ?
        {role: "observer", can_confirm: false} : {workspace_id: "controlled"}};
    },
  });
  for (const name of ["../../workbench-ui/src/live/workspace-request.js", "../web/workspace.js"]) {
    vm.runInContext(readFileSync(path.join(__dirname, name), "utf8"), context);
  }
  await tick();
  assert.deepEqual(paths, ["/api/browser/identity", "/api/operation"]);
  assert.deepEqual(reads, ["local01.session"]);
  assert.equal(get("workspace").dataset.operation, "observer");
  assert.equal(get("connection").textContent, "只读观察");
  assert.equal(get("operation-end").listeners.size, 0);
  assert.equal(context.studioNavigation, undefined);
});

test("inspection follows a same-revision source without replacing the selected generation draft", () => {
  const {pick,row,list,summary}=workflow();
  pick("A");
  const inspect=(id,current=true)=>list.observe({inspection:{projectId:"clock",id,revision:4,current}});
  inspect("B");
  assert.equal(row("draft").dataset.status,"active");
  assert.match(summary.children[0].textContent,/仅浏览/);
  assert.doesNotMatch(summary.children[0].textContent,/Bv/);
  pick("A");
  assert.equal(summary.children[0].children[0].children[1].textContent,"Bv");
  inspect("A",false);
  assert.match(summary.children[0].textContent,/历史核验/);
  assert.equal(row("draft").dataset.status,"waiting");
  inspect("A");
  assert.equal(row("draft").dataset.status,"done");
  assert.doesNotMatch(summary.children[0].textContent,/仅浏览/);
});

test("only an exact current review, matching saved H1 and its export finish delivery", () => {
  const {list,row,pick,summary}=workflow();
  pick("A");
  const source={id:"A",revision:4,sha256:"Ahash"};
  const review_id="c".repeat(64), confirmation_id="f".repeat(32);
  const baseline={review_id,confirmation_id,project_revision:4,source_revision:4,
    confirmed_utc:"2026-12-12T00:00:00Z",creator:"Fixture"};
  const review={project_id:"clock",project_revision:4,source,review_id,comparison:{status:"unchanged",baseline},
    combination:{mechanics:{},blockers:[],ready_for_review:true}};
  const check=(count,change={},exported=confirmation_id)=>{
    list.observe({review:change===null?null:{...review,...change},exported});
    for (const [i,id] of ["review","sign","export"].entries())
      assert.equal(row(id).dataset.status,i<count?"done":"waiting",id);
    assert.ok(summary.children.slice(-3).every(item=>item.disabled));
  };
  // AD-11: a legacy local review, without a matching historical H1, grants no preflight.
  check(0,{comparison:{status:"no_confirmation",baseline:null}});
  check(0,{comparison:{status:"changed",baseline}});
  check(0,{review_id:"d".repeat(64)});
  check(0,{comparison:{status:"unchanged",baseline:{...baseline,source_revision:3}}});
  check(2,{},"e".repeat(32));
  check(3);
  assert.match(summary.children[0].textContent,/本稿最近签认/);
  assert.match(summary.children[1].title,/已有签认和导出记录/);
  assert.ok(summary.children.slice(-3).every(item=>item.title.includes("已有记录") && !item.textContent.includes("已有记录")));
  check(0,null);
  check(0,{project_id:"other"});
  check(0,{project_revision:3});
  check(0,{source:{...source,sha256:"wrong"}});
  check(0,{source:{...source,id:"B"}});
  check(0,{combination:{...review.combination,blockers:[{code:"stale"}]}});
  pick("B");
  check(0);
  assert.match(summary.children[0].textContent,/项目最近签认/);
  assert.doesNotMatch(summary.children[0].textContent,/本稿最近签认/);
});

// AD-8/10/11, ADR-0031/32. Live feedback cannot confer eligibility.
test("the selected delivery version keeps its own running and awaiting-answer states", () => {
  const {list,row,pick} = workflow();
  const status = key => row(key).dataset.status;
  const tree = id => ({project_id:"clock",root_id:id+"v",root:{version_id:id+"v",filename:"gdd.md"},
    source:{id,revision:4,sha256:id+"hash"},direction:{},gaps:[{location:"ux"},{location:"mechanics"}],
    pins:{brief:{}},eligible:false,narrative:{choice:"enabled"}});
  const base={project_id:"clock",base_revision:4};
  const task={...base,mechanics:{source_id:"A"},status:"running"};
  const ux={...base,gds:{workflow_id:"gds-ux",checkpoint:{branch_input:{source_id:"A"}}},status:"awaiting_answer"};
  const narrative={...base,gds:{workflow_id:"gds-create-narrative",source_id:"B"},status:"running"};
  pick("B");
  list.observe({tasks:[task,ux,narrative],delivery:tree("A")});
  assert.deepEqual(["mechanics","direction","narrative"].map(status),["active","answer","waiting"]);
  assert.match(row("direction")["aria-label"],/待回复/);
  for(const k of ["review","sign","export"])assert.equal(status(k),"waiting");
  list.observe({delivery:tree("B")});
  assert.deepEqual(["mechanics","direction","narrative"].map(status),["waiting","waiting","active"]);
  for(const change of [{project_id:"other"},{base_revision:3},{option_current:false},{status:"completed"}]){
    list.observe({delivery:tree("A"),tasks:[{...task,...change}]});
    assert.equal(status("mechanics"),"waiting");
  }
  const checks={source:tree("A").source,project_id:"clock",project_revision:4,source_status:"current",
    save_evidence:{version_id:"Av",jobs:[{kind:"mechanics",state:"running"}]}};
  list.observe({checks});
  assert.equal(status("mechanics"),"active");
  for(const change of [{snapshot_id:"signed"},{gaps:[{location:"gdd"}]},{source:tree("B").source}]){
    list.observe({delivery:{...tree("A"),...change},tasks:[task,ux]});
    assert.equal(status("mechanics"),"waiting");
    assert.equal(status("direction"),"waiting");
  }
  list.observe({delivery:undefined,tasks:[task,ux]});
  assert.equal(status("mechanics"),"waiting");
  pick("A");
  assert.equal(status("mechanics"),"active");
});

test("delivery waits for prerequisites and only an unresolved preflight blocks its own step",()=>{
  const {list,row,summary}=workflow();
  const tree={project_id:"clock",root_id:"Av",root:{version_id:"Av",filename:"gdd.md"},gaps:[],pins:{},eligible:true};
  const states=()=>["review","sign","export"].map(k=>row(k).dataset.status);
  for(const [preflight,expected] of [
    [{status:"incomplete",reason:"local"},"waiting"],
    [{status:"ready"},"ready"],
    [{status:"running"},"active"],
    [{status:"conflict"},"blocked"],
    [{status:"incomplete",operation_id:"run",reason:"interrupted"},"blocked"],
    [{status:"incomplete",operation_id:"run",reason:"recheck"},"ready"],
    [{status:"passed",review_id:"checked"},"done"],
  ]){
    list.observe({delivery:{...tree,preflight}});
    assert.deepEqual(states(),[expected,"waiting","waiting"]);
    assert.ok(summary.children.slice(-2).every(button=>button.disabled));
  }
});
