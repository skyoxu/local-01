"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

function workbenchFetch(fetch) {
  const context = vm.createContext({ fetch });
  const script = readFileSync(join(__dirname, "../web/workspace-request.js"), "utf8");
  vm.runInContext(script, context);
  return vm.runInContext('bindWorkbenchRequest("paired-fixture")', context);
}

test("network loss has no definitive HTTP status and never replays a write (ADR-0035)", async () => {
  let calls = 0;
  const api = workbenchFetch(async () => { calls++; throw new TypeError("Failed to fetch"); });
  await assert.rejects(api("/api/projects/chat/send",{kind:"research",operation_id:"once"}), error =>
    error.status === undefined && error.code === "connection_interrupted" && error.message.includes("待核对"));
  assert.equal(calls,1);
  await assert.rejects(api("/api/projects/chat/history",{}), /暂时无法连接工作台/);
  assert.equal(calls,2);
  assert.ok(!api.closed);
});

test("paired JSON requests preserve GET, POST, no-store, authorization, and cancellation", async () => {
  const calls = [];
  const api = workbenchFetch(async (...args) => {
    calls.push(args);
    return { ok: true, json: async () => ({ status: "ok" }) };
  });
  const { signal } = new AbortController();
  assert.deepEqual(await api("/api/browser/identity"), { status: "ok" });
  assert.deepEqual(await api("/api/projects/handoff/review", { project_id: "fixture" }, { signal }), { status: "ok" });
  assert.equal(calls[0][0], "/api/browser/identity");
  assert.equal(calls[0][1].method, undefined);
  assert.equal(calls[0][1].body, undefined);
  assert.deepEqual({ ...calls[0][1].headers }, { Authorization: "Local01Browser paired-fixture" });
  assert.equal(calls[1][0], "/api/projects/handoff/review");
  assert.equal(calls[1][1].method, "POST");
  assert.equal(calls[1][1].body, '{"project_id":"fixture"}');
  assert.deepEqual({ ...calls[1][1].headers }, {
    Authorization: "Local01Browser paired-fixture", "Content-Type": "application/json",
  });
  assert.equal(calls[1][1].cache, "no-store");
  assert.equal(calls[1][1].signal, signal);
});

test("raw responses preserve success bytes while error JSON keeps authenticated details", async () => {
  const response = { ok: true, json: () => assert.fail("Parsed a binary success as JSON") };
  const api = workbenchFetch(async () => response);
  assert.equal(await api("/api/projects/handoff/export", {}, { raw: true }), response);
  const details = { status: "review_required", changes: "paired fixture" };
  const failure = workbenchFetch(async () => ({ ok: false, status: 409,
    json: async () => ({ error: { code: "review_changed", message: "Review changed", details } }) }));
  await assert.rejects(failure("/api/projects/handoff/export", {}, { raw: true }), error =>
    error.message === "Review changed" && error.code === "review_changed" && error.status === 409 && error.details === details);
});

test("browser requests cannot send the paired session to another origin or follow redirects", async () => {
  const api = workbenchFetch(async (_url, options) => {
    assert.equal(options.redirect, "error");
    assert.equal(options.mode, "same-origin");
    return { ok: true, json: async () => ({}) };
  });
  for (const route of ["https://example.invalid/api/projects", "//example.invalid", "/api/../other", "/api/files?path=x"]) {
    await assert.rejects(api(route), /仅允许/);
  }
  await api("/api/projects");
  const denied = workbenchFetch(async () => ({ ok: false, status: 403,
    json: async () => ({ error: { code: "restricted_request" } }) }));
  await assert.rejects(denied("/api/projects/chat/send", {}), e => e.status === 403 && e.message.includes("未发送给模型"));
});

// ADR-0035. Exercise the delivered script in separate tab contexts.
function pairedPage(role, reply, local = false, invited = false) {
  const nodes = new Map();
  function get(id) {
    if (!nodes.has(id)) nodes.set(id, {dataset: {}, addEventListener() {}});
    return nodes.get(id);
  }
  const storage = new Map([["local01.session", "old"], ["local01.chat.draft.fixture", "keep"]]);
  let calls = 0;
  const context = vm.createContext({
    location: {protocol: invited ? "https:" : "http:"},
    document: {getElementById: id => id === "project-chat-form" ? null : get(id),
      querySelector: selector => invited && selector === 'script[src="/local01-access.js"]',
      createElement: tag => ({tag})},
    sessionStorage: {getItem: key => storage.get(key), removeItem: key => storage.delete(key)},
    fetch: async route => {
      if (route === "/api/browser/identity" || route === "/api/operation") {
        return {ok: true, json: async () => ({role, local})};
      }
      calls++;
      return reply();
    },
  });
  get("connection").append = (_,link) => {get("connection").link = link;};
  vm.runInContext(readFileSync(join(__dirname, "../web/workspace-request.js"), "utf8"), context);
  const api = context.bindWorkbenchRequest("old");
  return {api, storage, get, count: () => calls,
    start: () => context.connectParticipant(api, () => {get("workspace").hidden = false;}, assert.fail)};
}

test("local editing is distinct from the single remote operator and observer", async () => {
  for (const [role, local, label] of [
    ["operator", true, "已连接 · 本机"], ["operator", false, "已连接 · 主操作人"], ["observer", false, "只读观察"],
  ]) {
    const page = pairedPage(role, assert.fail, local);
    await page.start();
    assert.equal(page.get("connection").textContent, label);
    assert.equal(page.get("workspace").dataset.operation, role);
  }
});

test("terminal denials close both roles once, retain drafts and discard late successes", async () => {
  for (const role of ["observer", "operator"]) {
    for (const reason of ["round_ended", "not_authenticated", "access_expired", null]) {
      let release, stopped = 0;
      const page = pairedPage(role, () => page.count() === 1 ?
        new Promise(resolve => {release = resolve;}) :
        {ok: false, status: 401, json: async () => {
          if (reason === null) throw new SyntaxError("empty reply");
          return {error: {code: reason}};
        }});
      await page.start();
      page.api.onClose(() => stopped++);
      const late = page.api("/api/projects");
      await assert.rejects(page.api("/api/projects"), err =>
        err.status === 401 && err.code === (reason || "not_authenticated"));
      release({ok: true, json: async () => ({projects: []})});
      await assert.rejects(late, /重新登录/);
      await assert.rejects(page.api("/api/projects"), /重新登录/);
      assert.equal(page.count(), 2);
      assert.equal(stopped, 1);
      assert.equal(page.get("workspace").hidden, true);
      assert.equal(page.get("workspace").dataset.operation, undefined);
      assert.equal(page.get("operation-end").hidden, true);
      assert.match(page.get("connection").textContent, /重新登录/);
      assert.equal(page.storage.has("local01.session"), false);
      assert.equal(page.storage.get("local01.chat.draft.fixture"), "keep");
    }
  }
});

test("ordinary refusal stays usable and stale cleanup never removes a new pairing", async () => {
  let status = 403;
  const page = pairedPage("observer", () => ({status, ok: status === 200,
    json: async () => ({error: {code: status === 401 ? "round_ended" : "observer_only"}})}));
  await page.start();
  await assert.rejects(page.api("/api/projects", {}), err => err.code === "observer_only");
  assert.equal(page.get("workspace").hidden, false);
  assert.equal(page.storage.get("local01.session"), "old");
  status = 200;
  await page.api("/api/projects");
  page.storage.set("local01.session", "new");
  status = 401;
  await assert.rejects(page.api("/api/projects"), /重新登录/);
  assert.equal(page.storage.get("local01.session"), "new");
});

test("only a terminal invitation denial retires a paired page", async () => {
  for (const [status, code, retired] of [[403, "invitation_required", true], [403, null, true],
      [403, "observer_only", false], [403, "owner_unverified", false], [413, "invitation_required", false]]) {
    const page = pairedPage("observer", () => new Response(code ? JSON.stringify({error: {code}}) : null, {status}));
    await page.start();
    await assert.rejects(page.api("/api/projects"), error =>
      error.status === status && error.code === (code || "invitation_required"));
    assert.equal(page.get("workspace").hidden, retired);
    assert.equal(page.storage.has("local01.session"), !retired);
    assert.equal(page.storage.get("local01.chat.draft.fixture"), "keep");
  }
});

// ADR-0035. Denial diagnostics are advisory, never credentials or retry instructions.
test("invited pages display only known refs and offer a voluntary same-origin return", async () => {
  for (const [ref, hint] of [["R1","请求来源"],["R2","登录凭证"],["R3","入口配置"],
      ["G1","读取登录身份"],["G2","登录邮箱"],["G3","连接本机网关"],["G4","邀请资格"],
      ["G5","核验结果"],["G6","不一致"],["G7","响应异常"],["private","访问权限"],
      [undefined,"访问权限"],[null,"访问权限"]]) {
    const body = ref === null ? "<html>private</html>" :
      JSON.stringify({error:{code:"invitation_required",ref,message:"private"}});
    const page = pairedPage("operator", () => new Response(body,{status:403}), false, true);
    await page.start();
    await assert.rejects(page.api("/api/projects"), error => error.code === "invitation_required" &&
      error.message === page.get("connection").textContent);
    const notice = page.get("connection").textContent;
    assert.ok(notice.includes(hint));
    assert.doesNotMatch(notice, /private|邀请访问已失效|SyntaxError/);
    if (hint !== "访问权限") assert.ok(notice.includes("排查编号 " + ref));
    else assert.doesNotMatch(notice, /排查编号/);
    assert.equal(page.get("connection").link.href, "/");
    assert.equal(page.get("workspace").hidden, true);
    assert.equal(page.storage.get("local01.chat.draft.fixture"), "keep");
    assert.equal(page.count(), 1);
  }
});

test("transient gateway failures and large submissions retain pairing without replay", async () => {
  for (const [status,body] of [[502,JSON.stringify({error:{code:"gateway_unavailable"}})],
      [503,null],[504,"<html>private</html>"],[413,JSON.stringify({error:{code:"invitation_required"}})]]) {
    const page = pairedPage("operator", () => new Response(body,{status}),false,true);
    await page.start();
    await assert.rejects(page.api("/api/projects"), error => error.status === status &&
      error.message.includes(status === 413 ? "过大" : "暂时无法连接工作台"));
    await assert.rejects(page.api("/api/projects/chat/send",{operation_id:"once"}), error =>
      error.status === status && error.message.includes(status === 413 ? "过大" : "待核对"));
    assert.equal(page.count(),2);
    assert.equal(page.get("workspace").hidden,false);
    assert.equal(page.storage.get("local01.session"),"old");
    assert.equal(page.get("connection").link,undefined);
  }
});

test("retirement during receipt parsing is unknown while a new send is definitively refused", async () => {
  for (const route of ["/api/projects/execution/run", "/api/projects/intake", "/api/projects/execution/resume"]) {
    let parse, ready;
    const parsing = new Promise(resolve => {ready = resolve;});
    const page = pairedPage("operator", () => page.count() === 1 ?
      {ok: true, json: () => new Promise(resolve => {parse = resolve; ready();})} :
      {ok: false, status: 401, json: async () => ({error: {code: "round_ended"}})});
    await page.start();
    const receipt = page.api(route, {operation_id: "original"});
    await parsing;
    await assert.rejects(page.api("/api/projects"), error => error.status === 401);
    parse({operation_id: "original", status: "accepted"});
    await assert.rejects(receipt, error => error.code === "outcome_unknown" && error.status === undefined);
    await assert.rejects(page.api(route, {operation_id: "new"}), error =>
      error.code === "round_ended" && error.status === 401);
    assert.equal(page.count(), 2);
  }
});

// ADR-0035. The tab log is not a transcript or a substitute for the task receipt.
test("activity excludes reads and drafts and distinguishes failed, uncertain and confirmed mutations",async()=>{
  const events=[];
  let reply={project_id:"p"};
  const api=workbenchFetch(async()=>{
    if(!reply)throw Error("offline");
    return {ok:!reply.error,status:reply.error?409:200,json:async()=>reply};
  });
  api.activity=item=>events.push(item);
  for(const route of ["chat/history","execution/events","interview","options","delivery/tree"])
    await api("/api/projects/"+route,{project_id:"p"});
  assert.equal(events.length,0);
  const request=()=>api("/api/projects/navigation",{project_id:"p",action:"rename",value:"PRIVATE"});
  await request();
  reply={error:{code:"conflict"}};
  await assert.rejects(request);
  reply=null;
  await assert.rejects(request);
  reply={project_id:"foreign"};
  await request();
  assert.deepEqual(events.map(e=>e.status),["starting","completed","starting","failed","starting","unknown","starting","unknown"]);
  reply={project_id:"p",turn:{thread_id:"test",operation_id:"op"}};
  await api("/api/projects/chat/send",{thread_id:null,project_id:"p",operation_id:"op",text:"PRIVATE"});
  assert.equal(events.at(-2).label,"创建会话");
  const child={project_id:"p",thread_id:"test",operation_id:"child",kind:"design",text:"PRIVATE"};
  for(const patch of [{},{operation_id:"another"},{thread_id:"other"},{kind:"chat"}]){
    reply={project_id:"p",turn:{...child,...patch}};
    await api("/api/projects/chat/send",child);
  }
  const created=events.filter(item=>item.label==="创建子会话");
  assert.equal(created.length,1);
  assert.equal(created[0].key,"child:child");
  assert.doesNotMatch(JSON.stringify(events),/PRIVATE|paired-fixture/);
});
