// AD-7/12, ADR-0032/35. Exercise the same paired ZIP transport as Studio.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {createHash,webcrypto}=require("node:crypto");
const {readFileSync}=require("node:fs");
const path=require("node:path"),vm=require("node:vm");
const ctx=vm.createContext({Blob,crypto:webcrypto,AbortSignal});
for(const file of ["project-list","workspace-request","conversation-dispatch","handoff-confirmation-records","handoff-export"]){
  const code=readFileSync(path.resolve(__dirname,"../web",file+".js"),"utf8").split("/* Generated from")[0];
  vm.runInContext(code,ctx);
}
const zip=Buffer.from("UEsDBBQAAAAAAAAAIQAFWmamFQAAABUAAAAKAAAAZGVzaWduLnR4dENvbmZpcm1lZCB2MyBmaXh0dXJlClBLAQIUABQAAAAAAAAAIQAFWmamFQAAABUAAAAKAAAAAAAAAAAAAACAAQAAAABkZXNpZ24udHh0UEsFBgAAAAABAAEAOAAAAD0AAAAAAA==","base64");
const digest=createHash("sha256").update(zip).digest("hex");
const signed={status:"confirmed",decision:"H1",revision:3,root_id:"root",combination_id:"combo",project_id:"p",workspace_id:"w",
  snapshot_id:"a".repeat(32),confirmation_id:"b".repeat(32),members_sha256:"c".repeat(64)};
const generation=3,operation_id="one";
const record={...signed,generation,operation_id,status:"generated",sha256:digest,size_bytes:zip.length};
const tree={project_id:"p",workspace_id:"w",root_id:"root",root:{},pins:{},gaps:[],combination_id:"combo",
  owner:{current:signed,can_export:true,history:[signed],exports:[record]}};

test("Generation progress is exclusive to the signed version",()=>{
  assert.equal(ctx.deliveryProgress(tree).export,"done");
  for(const key of ["status","workspace_id","project_id","root_id","snapshot_id","confirmation_id","members_sha256"]){
    const owner={...tree.owner,exports:[{...record,[key]:"wrong"}]};
    assert.equal(ctx.deliveryProgress({...tree,owner}).export,"exportable");
    assert.equal(ctx.deliveryProgress({...tree,owner:{...owner,can_export:false}}).export,undefined);
  }
});
test("An explicit export verifies the ZIP and reads the exact operation before handing it to the browser",async()=>{
  for(const fault of ["","late","digest","workspace_id","project_id","root_id","revision","members_sha256",
                      "generation","operation_id","snapshot_id","confirmation_id","size_bytes","sha256"]){
    let selection=0;
    const routes=[];
    const catalog=ctx.bindArtifactCatalog(async(route,body,options)=>{
      routes.push(route);
      if(route.endsWith("/export")){
        assert.equal(body.snapshot_id,signed.snapshot_id);
        assert.equal(body.export,true);
        assert.equal(body.generation,generation);
        assert.equal(options.raw,true);
        return {headers:new Map(Object.entries({"Content-Type":"application/zip","X-Local01-Workspace":"w",
          "X-Local01-Project":"p","X-Local01-Confirmation":signed.confirmation_id,
          "X-Local01-SHA256":fault==="digest"?"0".repeat(64):digest})),arrayBuffer:async()=>zip};
      }
      if(fault==="late")selection++;
      return {workspace_id:"w",project_id:"p",operation_id,receipt:fault?{...record,[fault]:"wrong"}:record};
    },()=>({id:"p",name:"Harbor"}),()=>selection,()=>"w",{});
    assert.equal(routes.length,0);
    const run=()=>catalog("export",{signed,generation,operation_id});
    if(fault)await assert.rejects(run);
    else assert.deepEqual(Buffer.from(await (await run()).arrayBuffer()),zip);
    assert.equal(routes.filter(route=>route.endsWith("/export")).length,1);
  }
});
test("Only a generation refusal provides a definite reason, never a later receipt error",async()=>{
  const {exportFailure}=await import("../../workbench-ui/src/live/exportFeedback.ts");
  for(const [stage,status,code,expected] of [
    ["export",400,"invalid_confirmation_snapshot",/已拒绝.*快照.*核对/],
    ["export",400,"delivery_changed",/已拒绝.*选材已变更.*刷新/],
    ["export",403,"owner_unverified",/已拒绝.*重新登录/],
    ["export",503,"project_io",/未能确认下载/],
    ["export-receipt",403,"owner_unverified",/未能确认下载/],
    ["export",undefined,undefined,/未能确认下载/],
  ]){
    const catalog=ctx.bindArtifactCatalog(async route=>{
      if(route.endsWith("/"+stage))throw Object.assign(new Error("private details"),{status,code});
      return {headers:new Map(Object.entries({"Content-Type":"application/zip","X-Local01-Workspace":"w",
        "X-Local01-Project":"p","X-Local01-Confirmation":signed.confirmation_id,
        "X-Local01-SHA256":digest})),arrayBuffer:async()=>zip};
    },()=>({id:"p",name:"Harbor"}),()=>0,()=>"w",{});
    await assert.rejects(()=>catalog("export",{signed,generation,operation_id}),error=>{
      assert.match(exportFailure(error),expected);
      assert.doesNotMatch(exportFailure(error),/private details/);
      return true;
    });
  }
});
test("Summary refresh retains the operation only for the paired project and labels the original snapshot",async()=>{
  const {exportNotice}=await import("../../workbench-ui/src/live/exportFeedback.ts");
  const nav={workspace:"w",journalWorkspace:"paired",active:"p",generation:1};
  const saved={...nav,snapshot:signed.snapshot_id,operation:"op-42",message:"导出已拒绝"};
  assert.match(exportNotice(saved,nav,signed.snapshot_id).inline,/已拒绝.*op-42/);
  for(const changed of [undefined,"another"]){
    const result=exportNotice(saved,{...nav,generation:2},changed);
    assert.equal(result.inline,"");
    assert.match(result.summary,/aaaaaaaaaaaa.*已拒绝.*op-42/);
  }
  for(const key of ["workspace","journalWorkspace","active"]){
    assert.deepEqual(exportNotice(saved,{...nav,[key]:"other"},signed.snapshot_id),{inline:"",summary:""});
  }
  assert.match(exportNotice({...saved,message:undefined},{...nav,generation:2}).summary,/未能确认下载.*op-42/);
});
test("Delivery questions offer signed versions without dispatching",async()=>{
  const note={},flow={refreshDelivery:async()=>({...tree,owner:{history:[signed]}})};
  assert.equal(ctx.deliveryQuestion({mode:"chat"},"如何交付？",flow,tree,()=>true,note),true);
  await Promise.resolve();
  assert.match(note.textContent,/只读快照.*修订 3/);
  assert.equal(ctx.deliveryQuestion({mode:"chat"},"continue",flow,tree,()=>true,note),false);
});

test("An overlapping summary refresh keeps the current main-thread delivery answer and retires stale replies",async()=>{
  const {browser,tick}=require("./project-chat-fixture.cjs");
  const page=browser();
  page.chat.update();
  await page.response();
  const flow=page.element("project-flow"),note=page.get("-guide-note");
  // ADR-0055. A tree from another thread is stale even inside the same project.
  flow.delivery={...tree,project_id:"a",thread_id:"other",reason:"Another edition"};
  flow.changedDelivery();
  assert.equal(flow.delivery,undefined);
  const signedView={...tree,project_id:"a",thread_id:null,reason:"修订 3 · 单独导出"};
  flow.delivery=signedView;
  flow.changedDelivery();
  flow.refreshDelivery=async()=>undefined; // Studio already has an in-flight read.
  const ask=async()=>{
    page.get("-text").value="如何交付？";
    await page.get("-form").trigger("submit");
    await tick();
  };
  await ask();
  flow.delivery={...signedView};
  flow.changedDelivery();
  assert.match(note.textContent,/修订 3.*单独导出/);
  let resolve;
  flow.refreshDelivery=()=>new Promise(done=>{resolve=done});
  await ask();
  flow.delivery={...signedView,reason:"修订 4 · 单独导出"};
  flow.changedDelivery();
  resolve(signedView);
  await tick();
  assert.equal(note.textContent,flow.delivery.reason);
  flow.delivery=undefined;
  flow.changedDelivery();
  assert.doesNotMatch(note.textContent,/单独导出/);
  assert.equal(page.calls.length,0);
});
