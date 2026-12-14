"use strict";

const assert = require("node:assert/strict");
const { test } = require("node:test");
const {browser, turn, tick} = require("./project-chat-fixture.cjs");

async function respondView(page, revision, drafts=[]) {
  assert.equal(page.calls[0].route, "/api/projects/chat/view");
  await page.response({...page.calls[0].body, revision, children:[], references:[], issues:[],
    view:{mode:"chat",discussion:false,right_open:true,panel:"summary",selected:null,hidden:[],reference:null,drafts}});
}

test("A failed view write blocks first dispatch and preserves the text", async () => {
  const page = browser(new Map(), "workspace", null, true);
  page.chat.update();
  await page.response();
  await respondView(page, 3);
  page.get("-text").value = "old";
  page.get("-text").trigger("input");
  page.get("-form").trigger("submit");
  page.calls.shift().reject({code:"operation_conflict", status:409});
  await tick();
  assert.equal(page.calls.length, 0);
  assert.equal(page.get("-text").value, "old");
  assert.equal(page.get("-discard-local").hidden, false);
});

test("A lost existing send reloads the consumed revision without deleting a newer draft", async () => {
  for (const next of ["", "newer", "<i>original</i>"]) {
    const storage = new Map();
    const page = browser(storage, "workspace", null, true);
    page.chat.update();
    await page.response({thread_id:"thread-a"});
    await respondView(page, 3);
    page.get("-text").value = "<i>original</i>";
    page.get("-text").trigger("input");
    page.get("-form").trigger("submit");
    await respondView(page, 4);
    const sent = page.calls.shift();
    assert.equal(sent.body.view_guard.thread_id, "thread-a");
    assert.equal(sent.body.view_guard.revision, 4);
    sent.reject(new Error("Lost response"));
    await tick();
    const reopened = browser(storage, "workspace", null, true);
    reopened.chat.update();
    await reopened.response({turn:turn("completed")});
    await reopened.response({thread_id:"thread-a", turns:[turn("completed")]});
    await respondView(reopened, next ? 6 : 5,
      next ? [{slot:"chat",child:null,checkpoint:null,text:next,versions:[]}] : []);
    assert.equal(reopened.get("-text").value, next);
    assert.equal(reopened.calls.length, 0);
  }
});

test("Switching modes carries plain text but leaves a pinned draft intact", async () => {
  for (const versions of [[],["v"]]) {
    const page = browser(new Map(), "workspace", null, true);
    page.chat.update();
    await page.response();
    await respondView(page, 4, [{slot:"chat",child:null,checkpoint:null,text:"saved",versions}]);
    page.get("-mode-toggle").trigger("click");
    page.get("-mode-design").trigger("click");
    assert.equal(page.get("-text").value, versions.length ? "" : "saved");
    assert.equal(page.calls[0].body.view.drafts.length, 1);
    assert.equal(page.calls[0].body.view.drafts[0].slot, versions.length ? "chat" : "design");
  }
});

test("A first send retains pending edits and explicit closure through reload without taking another page's revision", async () => {
  for (const outcome of ["accepted","lost","conflict"]) {
    const storage = new Map();
    let page = browser(storage, "workspace", null, true);
    page.chat.update();
    await page.response();
    await respondView(page, 0);
    const input = page.get("-text");
    input.value = "<i>original</i>";
    input.trigger("input");
    page.get("-form").trigger("submit");
    assert.equal(input.readOnly, false);
    input.value = "new draft";
    input.trigger("input");
    await respondView(page, 1);
    const sent = page.calls.shift();
    assert.equal(sent.body.view_guard.revision, 1);
    page.get("-mode-toggle").trigger("click");
    page.get("-mode-design").trigger("click");
    input.value = "later";
    input.trigger("input");
    page.get("-right-close").trigger("click");
    assert.equal(page.calls.length, 0);
    const receipt = turn("completed");
    if (outcome === "accepted") {
      sent.resolve({turn:receipt,view_revision:1,workspace_id:"workspace",project_id:"a"});
      await tick();
      await page.poll();
    } else {
      sent.reject(new Error("Lost response"));
      await tick();
      page = browser(storage, "workspace", null, true);
      page.chat.update();
      await page.response({turn:receipt});
    }
    await page.response({thread_id:"thread-a",turns:[receipt]});
    await respondView(page, outcome === "conflict" ? 2 : 1);
    assert.equal(page.get("-text").value, "later");
    assert.equal(page.get("").dataset.right, "closed");
    if (outcome === "conflict") {
      assert.equal(page.calls.length, 0);
      assert.equal(page.get("-discard-local").hidden, false);
    } else {
      assert.equal(page.calls.length, 1);
      assert.equal(page.calls[0].body.revision, 1);
      assert.equal(page.calls[0].body.view.drafts[0].text, "new draft");
      assert.equal(page.calls[0].body.view.mode, "design");
    }
  }
});

test("Re-pairing isolates conflicts, unconfirmed sends and unbound legacy drafts in the same tab", async () => {
  for (const pending of [false,true]) {
    const legacy = 'local01.chat.draft.["workspace","a"].main';
    const storage = new Map([[legacy,JSON.stringify({mode:"chat",drafts:[["chat","legacy"]]})]]);
    const open = id => {
      const page = browser(storage, "workspace", null, id.repeat(64));
      page.chat.update();
      return page;
    };
    const page = open("a");
    assert.equal(page.get("-text").value,"");
    await page.response();
    await respondView(page, 0);
    page.get("-text").value = "private";
    page.get("-text").trigger("input");
    if (pending) {
      page.get("-form").trigger("submit");
      await respondView(page, 1);
      assert.equal(page.calls.shift().route, "/api/projects/chat/send");
    } else {
      page.calls.shift().reject({code:"operation_conflict"});
      await tick();
    }
    const next = open("b");
    assert.equal(next.calls[0].body.operation_id,undefined);
    await next.response();
    await respondView(next, 2);
    assert.equal(next.get("-text").value, "");
    assert.equal(next.calls.length, 0);
    const again = open("a");
    if (pending) assert.equal(again.calls[0].body.operation_id, "stable-operation");
    else {
      await again.response();
      await respondView(again, 2);
      assert.equal(again.get("-text").value, "private");
      assert.equal(again.get("-discard-local").hidden, false);
    }
    assert.match(storage.get(legacy), /legacy/);
  }
});

test("Leaving a loading project preserves private per-mode edits without overwriting unseen work", async () => {
  for (const occupied of [true,false]) {
    const storage = new Map();
    const page = browser(storage,"workspace",null,"owner");
    page.chat.update();
    const edit = text => { page.get("-text").value = text; page.get("-text").trigger("input"); };
    page.chat.focusResearch("topic");
    edit("private topic");
    page.select("b","Other");
    assert.equal(page.get("-text").value,"");
    await page.response({thread_id:"thread-a"});
    assert.equal(page.get("-text").value,"");
    const other = browser(storage,"workspace",null,"other");
    other.chat.update();
    assert.equal(other.get("-text").value,"");
    page.select("a","Harbor");
    assert.equal(page.get("-text").value,"private topic");
    await page.response({thread_id:"thread-b"});
    await page.response({thread_id:"thread-a"});
    const drafts = [{slot:"chat",child:null,checkpoint:null,text:"unrelated",versions:[]}];
    if (occupied) drafts.push({...drafts[0],slot:"research",text:"other page"});
    await respondView(page,8,drafts);
    assert.equal(page.get("-text").value,"private topic");
    if (occupied) {
      assert.equal(page.calls.length,0);
      assert.equal(page.get("-discard-local").hidden,false);
      assert.match(page.get("-note").textContent,/刷新/);
    } else {
      assert.equal(page.calls[0].body.revision,8);
      assert.deepEqual(Array.from(page.calls[0].body.view.drafts,d=>d.text),["unrelated","private topic"]);
      await respondView(page,9);
    }
  }
});

// AD-8, ADR-0035. An unbound browser intent cannot authorize even a manual retry.
test("Reload during the initial view save restores edits but never a guardless operation", async () => {
  for (const revision of [3,4,5]) {
    const storage = new Map();
    const page = browser(storage,"workspace",null,"owner");
    page.chat.update();
    await page.response({thread_id:"thread-a"});
    await respondView(page,3);
    const input = page.get("-text");
    input.value="original";
    input.trigger("input");
    page.get("-form").trigger("submit");
    input.value="still editing";
    input.trigger("input");
    assert.equal([...storage.keys()].some(k=>k.startsWith("local01.chat.pending.")),false);
    const fresh = browser(new Map(storage),"workspace",null,"owner");
    fresh.chat.update();
    assert.equal(fresh.calls[0].body.operation_id,undefined);
    await fresh.response({thread_id:"thread-a"});
    await respondView(fresh,revision,revision === 3 ? [] :
      [{slot:"chat",child:null,checkpoint:null,text:revision === 4 ? "original" : "other page",versions:[]}]);
    assert.equal(fresh.get("-text").value,"still editing");
    assert.equal(fresh.get("-check").hidden,true);
    fresh.get("-check").trigger("click");
    await tick();
    assert.equal(fresh.get("-discard-local").hidden,revision !== 5);
    assert.deepEqual(fresh.calls.map(c=>c.route),revision === 5 ? [] : ["/api/projects/chat/view"]);
    if (revision !== 5) await respondView(fresh,revision+1);
    page.calls.shift().reject({code:"operation_conflict",status:409});
    await tick();
  }
});

test("Older browser operations reconcile before a missing guard is retired", async () => {
  for (const arrived of [true,false]) {
    const key = "local01.chat.pending.workspace.a.owner";
    const storage = new Map([[key,JSON.stringify({operation_id:"stable-operation",thread_id:"thread-a",
      text:"<i>original</i>",base_revision:4})]]);
    const page = browser(storage,"workspace",null,"owner");
    page.chat.update();
    assert.equal(page.calls[0].body.operation_id,"stable-operation");
    const original = turn("completed");
    await page.response({turn:arrived ? original : null});
    await page.response({thread_id:"thread-a",turns:arrived ? [original] : []});
    await respondView(page,7);
    assert.equal(page.get("-text").value,arrived ? "" : original.text);
    assert.equal(page.get("-check").hidden,true);
    assert.equal(storage.has(key),false);
    page.get("-check").trigger("click");
    await tick();
    assert.ok(page.calls.every(call=>call.route === "/api/projects/chat/view"));
    if (page.calls.length) await respondView(page,8);
  }
});

test("Edits made while saving follow the guarded operation through a lost acknowledgement", async () => {
  const storage = new Map();
  const page = browser(storage,"workspace",null,"owner");
  page.chat.update();
  await page.response({thread_id:"thread-a"});
  await respondView(page,3);
  const input = page.get("-text");
  input.value="<i>original</i>";
  input.trigger("input");
  page.get("-form").trigger("submit");
  input.value="later";
  input.trigger("input");
  await respondView(page,4);
  assert.equal(page.calls[0].body.view_guard.revision,4);
  const fresh = browser(new Map(storage),"workspace",null,"owner");
  fresh.chat.update();
  await fresh.response({turn:turn("completed")});
  await fresh.response({thread_id:"thread-a",turns:[turn("completed")]});
  await respondView(fresh,5);
  assert.equal(fresh.get("-text").value,"later");
  assert.deepEqual(fresh.calls.map(call=>call.route),["/api/projects/chat/view"]);
  assert.equal(fresh.calls[0].body.revision,5);
  await respondView(fresh,6);
  page.calls.shift().reject(new Error("lost"));
  await tick();
});

// AD-8, ADR-0035. Studio calls navigate(null) even on a project with no threads yet.
test("Studio New Chat keeps the initial composer but opens an independent one after creation", async () => {
  const page = browser(new Map(),"workspace",null,"owner");
  page.chat.update();
  await page.response();
  await respondView(page,1,[{slot:"chat",child:null,checkpoint:null,text:"first draft",versions:[]}]);
  assert.equal(page.chat.navigate(null),true);
  assert.equal(page.get("-text").value,"first draft");
  assert.equal(page.calls.length,0);
  const created = browser(new Map(),"workspace",null,"owner");
  created.chat.update();
  await created.response({thread_id:"thread-a"});
  await respondView(created,3,[{slot:"chat",child:null,checkpoint:null,text:"main",versions:[]}]);
  created.chat.navigate(null);
  await created.response({thread_id:"thread-a"});
  assert.equal(created.calls[0].body.thread_id,null);
  await respondView(created,0);
  assert.equal(created.get("-text").value,"");
});

test("Initial acknowledgement retargets loading edits and never reorders another tab's selection", async () => {
  for (const slot of ["",null]) for (const other of [false,true]) {
    const storage = new Map();
    const page = browser(storage,"workspace",null,"owner");
    const recovery = page.recover(slot);
    page.chat.update();
    await page.response({thread_id:slot === null ? "existing" : null});
    await respondView(page,0);
    const text = page.get("-text");
    text.value = "<i>original</i>";
    text.trigger("input");
    page.get("-form").trigger("submit");
    await respondView(page,1);
    assert.equal(page.calls[0].body.view_guard.thread_id,slot);
    if (slot === null) {
      text.value = "typing before receipt";
      text.trigger("input");
    }
    if (other) recovery.select({project_id:"a",thread_id:"other"});
    const receipt = turn("completed");
    await page.response({turn:receipt,view_revision:1});
    text.value = "late typing";
    text.trigger("input");
    const snapshot = new Map(storage);
    assert.equal(recovery.get("a").thread_id,other ? "other" : "thread-a");
    await page.poll();
    await page.response({thread_id:"thread-a",turns:[receipt]});
    assert.equal(page.calls[0].body.remember,undefined);
    await respondView(page,1);
    assert.equal(page.get("-discard-local").hidden,true);
    assert.equal(page.calls[0].body.view.drafts[0].text,"late typing");
    await respondView(page,2);
    const fresh = browser(snapshot,"workspace",null,"owner");
    fresh.recover("thread-a");
    fresh.chat.update();
    assert.equal(fresh.get("-text").value,"late typing");
    await fresh.response({thread_id:"thread-a",turns:[receipt]});
    await respondView(fresh,1);
    assert.equal(fresh.get("-text").value,"late typing");
    assert.equal(fresh.calls[0].body.thread_id,"thread-a");
    await respondView(fresh,2);
    assert.ok(![...snapshot.keys()].some(key=>key.startsWith("local01.loading.")));
  }
});

test("Earlier uncreated main drafts remain copyable without overwriting a real thread", async () => {
  const page = browser(new Map(),"workspace",null,"owner");
  page.chat.update();
  await page.response({thread_id:"thread-a"});
  const draft = {slot:"design",child:null,checkpoint:null,text:"older main",versions:["pin"]};
  await page.response({...page.calls[0].body, children:[], revision:4, issues:[], references:[],
    retained:[draft],view:{mode:"chat",panel:"summary",right_open:true,discussion:false,selected:null,hidden:[],
      reference:null,drafts:[{...draft,slot:"chat",text:"newer",versions:[]}]}});
  assert.equal(page.get("-text").value,"newer");
  assert.match(page.get("-resume-warning").textContent,/older main.*pin/);
  assert.equal(page.calls.length,0);
});

test("The first TXT-only send reserves revision one even with a lost receipt and no initial view", async () => {
  for (const outcome of ["received","lost","newer"]) {
    const storage = new Map();
    let page = browser(storage,"workspace",null,"owner");
    page.chat.update();
    await page.response();
    await page.response({...page.calls[0].body, revision:0, children:[], references:[], issues:[], view:null});
    const file = page.get("-attachment-file");
    file.files = [{name:"a.txt",size:4,arrayBuffer:async()=>Buffer.from("test")}];
    await file.trigger("change");
    page.get("-form").trigger("submit");
    assert.equal(page.calls[0].route,"/api/projects/chat/send");
    assert.equal(page.calls[0].body.view_guard.revision,0);
    page.get("-text").value="late edit";
    page.get("-text").trigger("input");
    page.get("-right-close").trigger("click");
    const receipt = turn("completed",{text:"",attachment:{filename:"a.txt"}});
    if (outcome === "received") {
      await page.response({turn:receipt,view_revision:1});
      await page.poll();
    } else {
      page.calls.shift().reject(new Error("lost"));
      await tick();
      page = browser(storage,"workspace",null,"owner");
      page.chat.update();
      await page.response({turn:receipt});
    }
    await page.response({thread_id:"thread-a",turns:[receipt]});
    await respondView(page,outcome === "newer" ? 2 : 1);
    assert.equal(page.get("-text").value,"late edit");
    assert.equal(page.get("").dataset.right,"closed");
    assert.equal(page.get("-discard-local").hidden,outcome !== "newer");
    if (outcome === "newer") assert.equal(page.calls.length,0);
    else {
      assert.equal(page.calls[0].body.revision,1);
      await respondView(page,2);
    }
  }
});
