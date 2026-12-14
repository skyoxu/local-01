// AD-11, ADR-0031/35. Status alone cannot qualify a selection or initiate a call.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const path=require("node:path"),vm=require("node:vm");
const ctx=vm.createContext({});
for(const file of ["project-list.js","workspace-request.js"]){
  const code=readFileSync(path.resolve(__dirname,"../web",file),"utf8").split("/* Generated from")[0];
  vm.runInContext(code,ctx);
}
test("Progress uses the operator's live review ID, never granting H1",()=>{
  const report={root:{},pins:{},gaps:[],eligible:true,preflight:{status:"running"}};
  assert.equal(ctx.deliveryProgress(report).review,"active");
  report.preflight.status="passed";
  assert.equal(ctx.deliveryProgress(report).review,"ready");
  report.preflight.review_id="verified";
  assert.equal(ctx.deliveryProgress(report).review,"done");
  assert.equal(ctx.deliveryProgress(report).sign,undefined);
  report.eligible=false;
  assert.equal(ctx.deliveryProgress(report).review,undefined);
});
test("Review and interview requests bind to the currently paired project",async()=>{
  let epoch=1;
  const seen=[];
  const catalog=ctx.bindArtifactCatalog(async(route,body)=>{seen.push(route);assert.equal(body.project_id,"a");return {}},
    ()=>({name:"Harbor",id:"a"}),()=>epoch,()=>"scope",{});
  for(const action of ["grill","question","preflight","reconcile"])await catalog(action,{project_id:"other"});
  epoch++;
  await assert.rejects(catalog("preflight"));
  assert.deepEqual(seen,["interview","execution/interview-next","delivery/preflight","execution/control"]
    .map(path=>"/api/projects/"+path));
});
