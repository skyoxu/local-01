// AD-7/11/12, ADR-0031/35. Only service-verified receipts count in the flow.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const path=require("node:path"),vm=require("node:vm");
const ctx=vm.createContext({});
for(const file of ["project-list.js","workspace-request.js","conversation-dispatch.js"]){
  const code=readFileSync(path.resolve(__dirname,"../web",file),"utf8").split("/* Generated from")[0];
  vm.runInContext(code,ctx);
}
test("Only a scoped decision counts, never permission or a mismatched historical record",()=>{
  const view={root_id:"root",root:{},project_id:"p",combination_id:"current",eligible:true,pins:{},gaps:[],
    preflight:{status:"passed",review_id:"approved"},owner:{can_confirm:true}};
  assert.equal(ctx.deliveryProgress(view).sign,undefined);
  view.owner.seen="reviewed";
  assert.equal(ctx.deliveryProgress(view).sign,"signable");
  view.owner.can_confirm=false;
  assert.equal(ctx.deliveryProgress(view).sign,undefined);
  const receipt={decision:"H1",root_id:"root",status:"confirmed",snapshot_id:"snapshot",project_id:"p",combination_id:"current"};
  for(const field of ["decision","root_id","status","project_id","combination_id","snapshot_id"]){
    view.owner.current={...receipt,[field]:""};
    assert.equal(ctx.deliveryProgress(view).sign,undefined,field);
  }
  view.owner.current=receipt;
  assert.equal(ctx.deliveryProgress(view).sign,"done");
  assert.equal(ctx.deliveryProgress(view).export,undefined);
});
test("Confirm and readback are distinct, paired operations and reject a late response",async()=>{
  let epoch=1;
  const calls=[];
  const catalog=ctx.bindArtifactCatalog(async(route,body)=>{
    calls.push(route);
    assert.equal(body.name,"Harbor");
    assert.equal(body.project_id,"a");
    if(calls.length===2)epoch++;
    return {workspace_id:"scope",project_id:"a"};
  },()=>({name:"Harbor",id:"a"}),()=>epoch,()=>"scope",{});
  assert.equal(calls.length,0);
  await catalog("confirm",{project_id:"b",confirmed:true});
  await assert.rejects(catalog("receipt",{operation_id:"once"}));
  await assert.rejects(catalog("confirm"));
  assert.deepEqual(calls,["/api/projects/delivery/confirm","/api/projects/delivery/receipt"]);
});
test("Next-step guidance only consults the tree, never signs or exports",async()=>{
  const state={mode:"chat"},tree={reason:"Choose export"},notice={};
  let reads=0;
  const flow={refreshDelivery:async()=>{reads++;return tree}};
  for(const command of ["continue","c","H1"])
    assert.equal(ctx.deliveryQuestion(state,command,flow,tree,()=>true,notice),false);
  assert.equal(ctx.deliveryQuestion(state,"下一步？",flow,tree,()=>true,notice),true);
  await Promise.resolve();
  assert.equal(notice.textContent,"Choose export");
  assert.equal(reads,1);
  assert.match(ctx.mentionLabel({publication:"snapshot",filename:"file",native_name:"gdd.md"},"abc"),/只读/);
});
