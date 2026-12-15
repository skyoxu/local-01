"use strict";

// ADR-0035. Test the delivered controller and helper without real invitations.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {join}=require("node:path");
const vm=require("node:vm");
const script=new vm.Script(readFileSync(join(__dirname,"../web/workspace-request.js"),"utf8"));
const identity={instance_id:"b".repeat(32),workspace_id:"a".repeat(64)};
const operator={role:"operator",storage_id:"c".repeat(64)};
const asJson=(body,status=200)=>new Response(JSON.stringify(body),{status});
const deny=()=>new Response(null,{status:403});
const probe=["/api/browser/identity","/api/operation"];

async function page({access=operator,check,reply=deny,delay=setTimeout}={}) {
  const nodes=new Map();
  function get(id) {
    if(!nodes.has(id)) nodes.set(id,{dataset:{},addEventListener(){},append(){}});
    return nodes.get(id);
  }
  let paired=false;
  const signals=[];
  const storage=new Map([["local01.session","marker"],["draft","still here"]]), calls=[];
  const body={dataset:{},inert:false};
  let now=10000;
  const timer={advance:ms=>{now+=ms;}};
  const context=vm.createContext({
    Date:{now:()=>now},
    setInterval:(callback,ms)=>{timer.run=callback;timer.ms=ms;return 7;},
    clearInterval:id=>{assert.equal(id,7);delete timer.run;},
    AbortSignal,setTimeout:delay,location:{protocol:"https:"},
    document:{getElementById:id=>id==="project-chat-form"?null:get(id),body,
      querySelector:key=>key==='script[src="/local01-access.js"]',createElement:()=>({})},
    sessionStorage:{getItem:k=>storage.get(k),removeItem:k=>storage.delete(k)},
    fetch:async(path,opts)=>{
      assert.equal(opts.headers.Authorization,"Local01Browser marker");
      assert.equal(opts.mode,"same-origin");
      assert.equal(opts.redirect,"error");
      assert.equal(opts.cache,"no-store");
      if(paired) calls.push(path);
      if(!probe.includes(path)) return reply(path);
      if (paired) signals.push(opts.signal);
      assert.equal(opts.method||"GET","GET");
      assert.equal(opts.body,undefined);
      const data=path===probe[0]?identity:access;
      return paired && check ? check(path,data) : asJson(data);
    },
  });
  script.runInContext(context);
  const api=context.bindWorkbenchRequest("marker");
  await context.connectParticipant(api,()=>{get("workspace").hidden=false;},assert.fail);
  paired=true;
  return {api,storage,calls,body,get,signals,timer};
}

test("a single unclassified failure rechecks the same invitation without replaying a send",async()=>{
  for(const access of [operator,{role:"observer"}]) {
    for(const response of [deny,()=>asJson({error:{code:"invitation_required"}},403),
      ()=>new Response("<html>private</html>",{status:403})]) {
      const p=await page({access,reply:response});
      const send="/api/projects/chat/send";
      await assert.rejects(p.api(send,{operation_id:"id"}),e=>e.code==="outcome_unknown" && !e.status);
      assert.deepEqual(p.calls,[send,...probe]);
      assert.equal(p.storage.get("local01.session"),"marker");
      assert.equal(p.get("workspace").hidden,false);
      assert.equal(p.body.inert,false);
      assert.ok(!p.api.closed);
    }
  }
});

test("concurrent rejections share one check and do not dispatch while unverified",async()=>{
  let release;
  const pending=new Promise(resolve=>{release=resolve;});
  const p=await page({check:async(_,data)=>{await pending;return asJson(data);},
    reply:path=>path==="/api/projects/open"?asJson({status:"ok"}):deny()});
  const path="/api/projects";
  const lost=[1,2].map(()=>assert.rejects(p.api(path),e=>e.code==="connection_interrupted"));
  await new Promise(setImmediate);
  assert.equal(p.body.inert,true);
  assert.equal(p.body.dataset.verifying,"true");
  const later=p.api("/api/projects/open");
  assert.deepEqual(p.calls,[path,path,probe[0]]);
  release();
  await Promise.all(lost);
  assert.equal((await later).status,"ok");
  assert.deepEqual(p.calls,[path,path,...probe,"/api/projects/open"]);
  assert.equal(p.body.dataset.verifying,undefined);
});

test("failed, mismatched or revoked verification closes the page and retains draft",async()=>{
  for(const check of [deny,()=>asJson({error:{code:"round_ended"}},401),
    ()=>{throw new TypeError("offline");},()=>asJson({...identity,instance_id:"other"}),
    ()=>asJson({...identity,workspace_id:"other"}),
    ...[{role:"observer"},{...operator,storage_id:"other"},{...operator,local:true}].map(bad=>
      (path,data)=>asJson(path===probe[0]?data:bad))]) {
    const p=await page({check});
    await assert.rejects(p.api("/api/projects"));
    assert.equal(p.api.closed,true);
    assert.equal(p.get("workspace").hidden,true);
    assert.equal(p.storage.get("draft"),"still here");
    assert.equal(p.storage.has("local01.session"),false);
    assert.equal(p.body.inert,false);
    assert.ok(p.calls.length<=(check===deny ? 4 : 3));
  }
});

test("failed rechecks give bounded reasons without forwarding upstream text",async()=>{
  for(const [check,reason] of [[deny,"P1"],[()=>{throw Error("private");},"P2"],
    [()=>asJson({...identity,instance_id:"stale"}),"P3"],[()=>new Response("<html>private</html>",{status:403}),"P4"],
    [()=>asJson({error:{ref:"G4",message:"private"}},403),"G4"],[()=>new Response(null,{status:401}),"重新登录"]]){
    const p=await page({check});
    await assert.rejects(p.api("/api/projects"));
    const message=p.get("connection").textContent;
    assert.ok(message.includes(reason),message);
    assert.doesNotMatch(message,/private|<html>/);
    assert.equal(p.calls.length,check===deny ? 4 : 2);
    assert.equal(p.api.closed,true);
  }
});

test("explicit denials, replaced markers and business errors never trigger a challenge",async()=>{
  for(const [status,code,ref] of [[401,"access_expired"],[403,"invitation_required","G4"],[403,"observer_only"]]){
    const p=await page({reply:()=>asJson({error:{code,ref}},status)});
    await assert.rejects(p.api("/api/projects"));
    assert.equal(p.calls.length,1);
    assert.equal(!!p.api.closed,code!=="observer_only");
  }
  const p=await page();
  p.storage.set("local01.session","replacement");
  await assert.rejects(p.api("/api/projects"));
  assert.equal(p.storage.get("local01.session"),"replacement");
  assert.equal(p.calls.length,1);
  assert.equal(p.api.closed,true);
});

test("independent read deadlines and a single transient retry do not replay the original mutation",async()=>{
  for(const [failed,cause] of [[0,"net"],[1,"timeout"],[0,503],[1,524]]) {
    let transient=true;
    const p=await page({check:(path,data)=>{
      if (path===probe[failed] && transient) {
        transient=false;
        if(cause==="net")throw new TypeError("offline");
        if(cause==="timeout")throw Object.assign(new Error("slow"),{name:"TimeoutError"});
        return new Response(null,{status:cause});
      }
      return asJson(data);
    }});
    const send="/api/projects/chat/send";
    await assert.rejects(p.api(send,{operation_id:"once"}),e=>e.code==="outcome_unknown" && !e.status);
    assert.deepEqual(p.calls,[send,probe[0],probe[failed],probe[1]]);
    assert.equal(p.signals.length,3);
    assert.equal(new Set(p.signals).size,3);
    assert.equal(p.storage.get("local01.session"),"marker");
    assert.equal(p.body.inert,false);
    assert.ok(!p.api.closed);
  }
});

test("one budget across both probes, precise stage, no retry on explicit refusal or bad data",async()=>{
  for(const [fail,reason,attempts] of [
    [()=>new Response(null,{status:503}),"P2-ID-503",2],
    [()=>{throw new TypeError("secret");},"P2-ID-NET",2],
    [(path,data)=>path===probe[0]?asJson(data):new Response("private"),"P2-ROLE-DATA",2],
    [(path,data,n)=>n===2?asJson(data):new Response(null,{status:502}),"P2-ROLE-502",3],
    [(path,data)=>path===probe[0]?asJson(data):new Response(null,{status:429}),"P2-ROLE-429",2],
    [(_,data,n)=>n===1?new Response(null,{status:503}):deny(),"P1",2],
    [(path,data)=>path===probe[0]?asJson(data):Promise.reject(Object.assign(new Error(),{name:"TimeoutError"})),"P2-ROLE-TIME",3]
  ]){
    let n=0;
    const p=await page({check:(path,data)=>fail(path,data,++n)});
    await assert.rejects(p.api("/api/projects"));
    assert.equal(n,attempts);
    const message=p.get("connection").textContent;
    assert.ok(message.includes(reason),message);
    assert.doesNotMatch(message,/secret|private/);
    assert.equal(p.api.closed,true);
    assert.equal(p.get("workspace").hidden,true);
    assert.equal(p.storage.has("local01.session"),false);
    assert.equal(p.storage.get("draft"),"still here");
  }
});

test("a changed pairing during the backoff prevents any further use of the old marker",async()=>{
  const p=await page({check:()=>new Response(null,{status:503})});
  const failed=assert.rejects(p.api("/api/projects"));
  await new Promise(setImmediate);
  assert.equal(p.body.inert,true);
  p.storage.set("local01.session","new");
  await failed;
  assert.equal(p.calls.length,2);
  assert.equal(p.api.closed,true);
  assert.equal(p.storage.get("local01.session"),"new");
  assert.match(p.get("connection").textContent,/P3/);
});

test("a short unclassified 403 burst recovers in place with no original send replay",async()=>{
  for(const failed of probe) {
    const delays=[];
    let attempts=0;
    const p=await page({delay:(done,ms)=>{delays.push(ms); setImmediate(done);},check:(path,data)=>{
      if(path===failed && ++attempts<=2) return attempts===1 ? deny() : asJson({error:{code:"invitation_required"}},403);
      return asJson(data);
    }});
    const send="/api/projects/execution/resume";
    await assert.rejects(p.api(send,{operation_id:"once"}),e=>e.code==="outcome_unknown");
    assert.deepEqual(delays,[1200,3000]);
    assert.deepEqual(p.calls,[send,probe[0],failed,failed,probe[1]]);
    assert.equal(p.storage.get("local01.session"),"marker");
    assert.equal(p.storage.get("draft"),"still here");
    assert.equal(p.get("workspace").hidden,false);
    assert.equal(p.body.inert,false);
    assert.ok(!p.api.closed);
  }
});

test("unclassified grace is shared across stages and stops on explicit denial or changed pairing",async()=>{
  for(const reason of ["P1","G4","P3"]) {
    const delays=[];
    let n=0;
    const p=await page({delay:(done,ms)=>{delays.push(ms);setImmediate(done);},check:(_,data)=>{
      if(++n===1) return deny();
      if(reason==="G4") return asJson({error:{code:"invitation_required",ref:"G4"}},403);
      return n===2 ? asJson(data) : deny();
    }});
    const done=assert.rejects(p.api("/api/projects"));
    await new Promise(setImmediate);
    assert.equal(p.body.inert,true);
    if(reason==="P3") p.storage.set("local01.session","changed");
    await done;
    assert.equal(p.api.closed,true);
    assert.equal(p.get("workspace").hidden,true);
    assert.ok(p.get("connection").textContent.includes(reason));
    assert.equal(p.storage.get("local01.session"),reason==="P3"?"changed":undefined);
    assert.equal(p.storage.get("draft"),"still here");
    assert.equal(delays.length,reason==="P1"?2:1);
    assert.equal(n,reason==="P1"?4:reason==="G4"?2:1);
  }
});

test("late ambiguous responses share the completed check but do not authorize a later request",async()=>{
  let release;
  const slow=new Promise(resolve=>{release=resolve;});
  const path="/api/projects/chat/history";
  const p=await page({reply:url=>url===path ? slow : deny()});
  assert.equal(p.api.invitedIdleMs,15000);
  const lost=assert.rejects(p.api(path),e=>e.code==="connection_interrupted");
  await assert.rejects(p.api("/api/projects"),e=>e.code==="connection_interrupted");
  release(deny());
  await lost;
  assert.deepEqual(p.calls,[path,"/api/projects",...probe]);
  await assert.rejects(p.api("/api/projects"),e=>e.code==="connection_interrupted");
  assert.deepEqual(p.calls,[path,"/api/projects",...probe,"/api/projects",...probe]);
  assert.equal(p.body.inert,false);
  const local=await page({access:{...operator,local:true}});
  assert.equal(local.api.invitedIdleMs,undefined);
});

test("a late explicit revocation still retires the paired workspace",async()=>{
  let release;
  const slow=new Promise(resolve=>{release=resolve;});
  const path="/api/projects/chat/history";
  const p=await page({reply:url=>url===path ? slow : deny()});
  const lost=assert.rejects(p.api(path),e=>e.code==="invitation_required");
  await assert.rejects(p.api("/api/projects"),e=>e.code==="connection_interrupted");
  release(asJson({error:{code:"invitation_required",ref:"G4"}},403));
  await lost;
  assert.equal(p.api.closed,true);
  assert.equal(p.get("workspace").hidden,true);
  assert.deepEqual(p.calls,[path,"/api/projects",...probe]);
});

test("only an idle public operator pulses and a missed signal never resets the page",async()=>{
  for (const access of [{role:"observer"},{...operator,local:true}]) {
    const p=await page({access});
    assert.equal(p.timer.run,undefined);
  }
  let attempt=0;
  const p=await page({check:(_path,data)=>{
    if (++attempt===1) throw new TypeError("offline");
    if (attempt===2) return deny();
    if (attempt===3) return asJson(data);
    return asJson({error:{code:"round_ended"}},401);
  },reply:()=>asJson({status:"ok"})});
  assert.equal(p.timer.ms,60000);
  p.timer.advance(50000);
  await p.api("/api/projects");
  p.timer.advance(10000);
  await p.timer.run();
  assert.deepEqual(p.calls,["/api/projects"]);
  for (let i=0;i<3;i++){
    p.timer.advance(60000);
    await p.timer.run();
    assert.ok(!p.api.closed);
    assert.equal(p.body.inert,false);
    assert.equal(p.storage.get("local01.session"),"marker");
  }
  assert.deepEqual(p.calls,["/api/projects",...Array(3).fill("/api/operation")]);
  p.timer.advance(60000);
  await p.timer.run();
  assert.equal(p.api.closed,true);
  assert.equal(p.timer.run,undefined);
  assert.equal(p.storage.get("draft"),"still here");
});

test("slow pulse is not duplicated and does not block the foreground",async()=>{
  let resume;
  const p=await page({check:()=>new Promise(resolve=>{resume=resolve;}),reply:()=>asJson({ready:true})});
  p.timer.advance(60000);
  const pending=p.timer.run();
  p.timer.advance(60000);
  await p.timer.run();
  assert.equal((await p.api("/api/projects")).ready,true);
  assert.deepEqual(p.calls,["/api/operation","/api/projects"]);
  resume(asJson(operator));
  await pending;
  p.api.close("round_ended");
  assert.equal(p.timer.run,undefined);
});
