// AD-8/10, ADR-0031/35. UX publications are scoped to one source and one result.
const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
function load() {
  const context=vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname,"../web/project-options.js"),"utf8"),context);
  return context;
}
const project={id:"p",name:"Harbor"}, draft={source_id:"s",version_id:"gdd"};
const pair = ["DESIGN.md","EXPERIENCE.md"].map((native_name,i)=>({
  project_id:"p",base_revision:3,workflow_id:"gds-ux",source_id:"s",publication:"current",status:"candidate",
  result_id:"r",task_id:"t",operation_id:"o",version_id:"v"+i,sha256:"hash"+i,native_name
}));
test("require both distinct members of a single current UX result for this GDD",()=>{
  const {publishedUx}=load();
  const result=items=>publishedUx(items,"p",3,draft)?.result;
  assert.equal(result(pair),"r");
  assert.equal(result(pair.map(a=>({...a,status:"signed"}))),"r");
  assert.equal(result(pair.slice(1)),undefined);
  for (const patch of [{project_id:"other"},{base_revision:4},{source_id:"new"},{workflow_id:"other"},
      {status:"review"},{publication:"late"},{origin_status:"unverified"},{native_name:"DESIGN.md"},
      {task_id:"other"},{operation_id:"other"},{result_id:"other"},{sha256:""},{version_id:"v0"}]) {
    assert.equal(result([pair[0],{...pair[1],...patch}]),undefined,JSON.stringify(patch));
  }
});
test("ignore late project reads and use a new publication after completion without request loops",async()=>{
  const {bindUxProgress}=load();
  let token=0, refreshes=0;
  const requests=[], api=()=>new Promise(resolve=>requests.push(resolve));
  api.pairedWorkspace="w";
  const flow={observe(){refreshes++;}};
  bindUxProgress(flow,api,()=>project,()=>token);
  const read=(tasks=[])=>flow.uxFor("p",3,draft,tasks);
  const answer=async(i,artifacts,scope={})=>{
    requests[i]({workspace_id:"w",project_id:"p",artifacts,...scope});
    await new Promise(resolve=>setImmediate(resolve));
  };
  read();read();
  assert.equal(requests.length,1);
  token++;
  read();
  await answer(0,pair);
  assert.equal(refreshes,0);
  await answer(1,[]);
  assert.ok(!read());
  const done=[{project_id:"p",base_revision:3,status:"completed",gds:{workflow_id:"gds-ux"},operation_id:"o"}];
  read(done);
  await answer(2,pair);
  assert.equal(read(done).result,"r");
  assert.equal(requests.length,3);
  assert.equal(refreshes,2);
  const check=flow.checkUx("p",draft);
  assert.equal(read(done).result,"r");
  await answer(3,pair,{workspace_id:"other"});
  assert.equal(await check,undefined);
  assert.ok(!read(done));
});
test("never submit a stale, unverified, busy, cancelled or double-clicked UX suggestion",async()=>{
  const web=load();
  let tasks=0, asks=0, accept=false, active=true, answer, busy=false;
  const state={project,mode:"design",guideInputs:{drafts:[draft]},guideSource:"s"};
  const flow={readProgress:()=>({version:"gdd",steps:[{id:"direction",status:"available"}],uxBusy:busy}),
    checkUx:async()=>answer};
  web.confirm=()=>{asks++;return accept;};
  const launch=previous=>web.requestUx(flow,state,previous,()=>active,()=>{},()=>tasks++);
  await launch();
  answer={result:"r"};
  await launch();
  await launch("other");
  busy=true;
  await launch("r");
  busy=false;
  assert.equal(asks,0);
  await launch("r");
  assert.equal(asks,1);
  assert.equal(tasks,0);
  accept=true;
  await Promise.all([launch("r"),launch("r")]);
  assert.equal(tasks,1);
  answer=null;
  active=false;
  await launch();
  assert.equal(tasks,1);
  active=true;
  await Promise.all([launch(),launch()]);
  assert.equal(tasks,2);
});
