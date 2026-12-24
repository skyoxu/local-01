// AD-8/10, ADR-0031/35. An available design action is not a dispatched task or a delivery approval.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const {Element}=require("./handoff-browser-fixture.cjs");

function flow(){
  const ctx=vm.createContext({});
  for(const name of ["handoff-confirmation-records.js","research-resume.js","project-chat-activities.js","project-list.js"])
    vm.runInContext(readFileSync(path.join(__dirname,"../web",name),"utf8"),ctx,{filename:name});
  const list=new Element("ol"),summary=new Element("div");
  const select=ctx.bindProjectProgress({
    getElementById:id=>id==="project-flow"?list:summary,
    createElement(tag){
      const el=new Element(tag);
      el.setAttribute=(k,v)=>{el[k]=v;};
      return el;
    },
  });
  const draft={source_id:"A",version_id:"first",sha256:"hash",stage_status:"ready",brief_verified:true};
  const other={...draft,source_id:"B",version_id:"second",sha256:"other"};
  const narrative={choice:"declined"};
  const project={id:"one",name:"Harbor",status:"ready",option_state:{
    project_id:"one",revision:3,choices:{narrative},guide_inputs:{drafts:[draft,other]}}};
  const job={kind:"mechanics",state:"completed",result_id:"result"};
  const checks={project_id:"one",project_revision:3,source_status:"current",
    source:{id:"A",revision:3,sha256:"hash"},layers:{G1:{status:"pass"},G2:{status:"pending"},
      G3:{status:"pending"},G4:{status:"pending"}},
    save_evidence:{version_id:"first",jobs:[job],mechanics_ready:false,mechanics:{result_id:"result"}}};
  select(project,3,1);
  list.observe({designSource:"A",draftVersion:"first",checks});
  const view=()=>list.readProgress("one");
  const row=id=>list.children.find(el=>el.dataset.step===id);
  const progress=()=>ctx.progressText({project},view());
  const next=()=>ctx.designStep(view(),draft);
  return {list,view,row,next,progress,draft,checks,narrative,job,needs:ctx.needsFullMechanics};
}

test("a project note keeps current draft progress without accepting another revision",()=>{
  const {list,view,row,checks,draft}=flow();
  draft.source_revision=0;
  checks.source.revision=0;
  const inspection={projectId:"one",id:"A",current:true,revision:0};
  const uxReads=[];
  list.uxFor=(project,revision)=>{uxReads.push([project,revision]);};
  list.observe({inspection});
  assert.equal(view().version,"first");
  assert.deepEqual(uxReads.at(-1),["one",0]);
  assert.equal(row("mechanics").dataset.status,"answer");
  assert.equal(view().mechanic.state,"completed");
  const task={project_id:"one",base_revision:0,status:"running",mechanics:{source_id:"A"}};
  list.observe({tasks:[task]});
  assert.equal(row("mechanics").dataset.status,"active");
  list.observe({tasks:[{...task,mechanics:{source_id:"B"}}]});
  assert.equal(row("mechanics").dataset.status,"answer");
  const delivery={project_id:"one",root_id:"first",root:{filename:"a.md"},source:{...checks.source},
    pins:{brief:{}},gaps:[{location:"ux"}],direction:{},eligible:false};
  list.observe({delivery});
  assert.equal(row("mechanics").dataset.status,"answer");
  for(const invalid of [{revision:3},{id:"B"},{sha256:"different"}]){
    list.observe({checks:{...checks,source:{...checks.source,...invalid}}});
    assert.equal(row("mechanics").dataset.status,"waiting");
    assert.equal(view().mechanic,undefined);
  }
  list.observe({checks,inspection:{...inspection,revision:3},delivery:null});
  assert.equal(view(),undefined);
  list.observe({checks:{...checks,project_revision:2},inspection});
  assert.equal(row("mechanics").dataset.status,"waiting");
  assert.equal(view().mechanic,undefined);
});

test("oversized mechanics explains the saved source instead of offering a retry",()=>{
  const {list,job,next}=flow();
  Object.assign(job,{state:"failed",diagnostic:"mechanics_input_too_large",retry:true,task_id:null});
  list.observe({});
  assert.match(next().reason,/256 KiB.*精简/);
  assert.doesNotMatch(next().reason,/重试/);
  assert.equal(next().job.retry,false);
  Object.assign(job,{diagnostic:"model_call_failed",retry:true});
  list.observe({});
  assert.match(next().reason,/手动重试/);
});

test("a reviewed or reviewable extraction lights UX only as available until work actually starts",()=>{
  const {row,view,progress,list,next,checks,draft}=flow();
  assert.equal(next().id,"direction");
  assert.ok(next().reviewLater);
  assert.equal(row("mechanics").dataset.status,"answer");
  assert.equal(row("direction").dataset.status,"available");
  assert.match(row("direction")["aria-label"],/可开始/);
  assert.equal(view().steps.find(s=>s.id==="direction").status,"available");
  assert.match(progress(),/下一步.*核对视觉与交互/);
  assert.doesNotMatch(progress(),/无需重复启动|视觉与交互（进行中）/);
  assert.equal(row("review").dataset.status,"waiting");
  checks.save_evidence.mechanics_ready=true;
  list.observe({});
  assert.equal(row("mechanics").dataset.status,"done");
  assert.equal(row("direction").dataset.status,"available");
  const task={project_id:"one",base_revision:3,gds:{workflow_id:"gds-ux",source_id:"A"}};
  for(const [status,expected] of [["running","active"],["awaiting_answer","answer"]]){
    list.observe({tasks:[{...task,status}]});
    assert.equal(row("direction").dataset.status,expected);
  }
  draft.direction_ready=true;
  list.observe({tasks:[]});
  assert.equal(row("direction").dataset.status,"done");
  assert.equal(row("review").dataset.status,"waiting");
});

test("stale, blocked, historical or other version evidence never lights a waiting UX step",()=>{
  const {list,row,job,checks,draft,narrative,next}=flow();
  const ux=()=>row("direction").dataset.status;
  for(const state of ["pending","running","unknown","blocked","failed","stale"]){
    job.state=state;
    list.observe({});
    assert.equal(ux(),"waiting");
  }
  job.state="completed";
  list.observe({designSource:"B",draftVersion:"second"});
  assert.equal(ux(),"waiting");
  list.observe({inspection:{projectId:"one",id:"A",current:true,revision:3}});
  assert.equal(ux(),"waiting");
  list.observe({designSource:"A",draftVersion:"first",inspection:{projectId:"one",id:"A",current:false,revision:3}});
  assert.equal(ux(),"waiting");
  list.observe({inspection:null});
  assert.equal(ux(),"available");
  narrative.choice="enabled";
  list.observe({});
  assert.equal(next().id,"narrative");
  assert.equal(ux(),"waiting");
  draft.narrative_ready=true;
  list.observe({});
  assert.equal(ux(),"available");
  checks.save_evidence.mechanics.result_id="mismatch";
  list.observe({});
  assert.equal(ux(),"waiting");
  checks.save_evidence.mechanics.result_id="result";
  list.observe({delivery:{project_id:"one",root_id:"first",root:{filename:"a.md"},gaps:[{location:"ux"}],
    pins:{brief:{},mechanics:{}},direction:{},eligible:false}});
  assert.equal(ux(),"waiting");
});

// ADR-0046/47. Never infer extraction from a generic preflight failure or a sibling version.
test("the exact pending stage overrides old evidence and clears on a usable result",()=>{
  const {list,next,row,checks,job}=flow();
  checks.save_evidence.mechanics_ready=true;
  const delivery={project_id:"one",roots:[{version_id:"second",pending_stage:"mechanics"},
    {version_id:"first",pending_stage:"direction"}]};
  list.observe({delivery});
  assert.equal(next().id,"direction");
  delivery.roots[1].pending_stage="mechanics";
  list.observe({delivery});
  assert.equal(next().id,"mechanics");
  assert.equal(next().extract,true);
  assert.match(next().reason,/交付预审缺少本版完整机制/);
  job.state="running";
  list.observe({});
  assert.equal(row("mechanics").dataset.status,"active");
  assert.match(next().reason,/无需重复提交/);
  job.state="completed";
  delivery.roots[1].pending_stage=null;
  list.observe({delivery});
  assert.equal(next().id,"direction");
  assert.equal(next().extract,false);
});

test("a pinned selection must explicitly lack a full extraction for this exact source",()=>{
  const {needs,draft}=flow();
  const tree={project_id:"one",root_id:"first",source:{id:"A",sha256:"hash"},
    gaps:[{location:"mechanics",actual:"unavailable"},{location:"mechanics",actual:"full_extraction_required"}]};
  assert.equal(needs(tree,"one",draft),true);
  for(const change of [{snapshot_id:"frozen"},{root_id:"second"},{project_id:"other"},
      {source:{id:"A",sha256:"old"}},{options:{mechanics:[{id:"ready"}]}},
      {gaps:[...tree.gaps,{location:"gdd",actual:"historical"}]},
      ...["conflicting_extractions","ambiguous","mechanic_fact_pending","prototype_blocked","core_action_missing"]
        .map(actual=>({gaps:[tree.gaps[0],{location:"mechanics",actual}]}))])
    assert.equal(needs({...tree,...change},"one",draft),false);
});
