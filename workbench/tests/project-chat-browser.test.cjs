"use strict";

const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");
const {browser, turn, tick, waitForChildRequest} = require("./project-chat-fixture.cjs");

test("ordinary OpenCode chat shows sign-in and retries the exact saved message", async () => {
  const page = browser();
  page.chat.update();
  const task = { workspace_id: "workspace", project_id: "a", executor: "opencode", role: "project-chat",
    task_id: "a".repeat(32), operation_id: "stable-operation", status: "paused", session_id: "native-a",
    diagnostic: "opencode_chat_login_required", run: { generation: 3, dispatch_state: "not_sent" } };
  await page.response({ thread_id: "thread-a", turns: [turn("paused", { task })], native_task: task });
  const rows = page.get("-timeline").children;
  const buttons = rows[1].children[2].children;
  assert.deepEqual(buttons.map(button => button.textContent), ["登录 ChatGPT", "重试这条消息"]);
  assert.equal(page.get("-send").disabled, true);
  buttons[0].trigger("click");
  assert.equal(page.calls[0].route, "/api/projects/chat/opencode-login");
  assert.equal(page.calls[0].body.operation_id, task.operation_id);
  await page.response({ ...task, status: "login_window_started" });
  assert.match(rows[1].children[3].textContent, /完成登录/);
  buttons[1].trigger("click");
  assert.equal(page.calls[0].route, "/api/projects/execution/control");
  assert.equal(page.calls[0].body.operation_id, task.operation_id);
  assert.equal(page.calls[0].body.generation, 3);
  await page.response({ ...task, status: "queued" });
});

test("the chat shows a retry on an unverified OpenCode scope only when the request was unsent", async () => {
  for (const dispatch_state of ["not_sent", "uncertain"]) {
    const page = browser();
    page.chat.update();
    const task = { workspace_id: "workspace", project_id: "a", executor: "opencode", role: "project-chat",
      task_id: "a".repeat(32), operation_id: "stable-operation", status: "unavailable", session_id: "native-a",
      diagnostic: "executor_scope_unverified", run: { generation: 1, dispatch_state } };
    await page.response({ thread_id: "thread-a", turns: [turn("unavailable", { task })], native_task: task });
    const status = page.get("-timeline").children[1];
    assert.match(status.children[1].textContent, /权限范围尚未通过校验/);
    const actions = status.children[2];
    if (dispatch_state === "uncertain") {
      assert.equal(actions, undefined);
      continue;
    }
    const [retry] = actions.children;
    assert.equal(retry.textContent, "重试这条消息");
    retry.trigger("click");
    assert.equal(page.calls[0].route, "/api/projects/execution/control");
    assert.equal(page.calls[0].body.task_id, task.task_id);
    assert.equal(page.calls[0].body.operation_id, task.operation_id);
    assert.equal(page.calls[0].body.generation, 1);
    await page.response({ ...task, status: "queued" });
  }
});

test("central composer shows literal streaming and ignores a response from a deselected project", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  const input = page.get("-text");
  input.value = "<i>original</i>";
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].route, "/api/projects/chat/send");
  assert.equal(page.calls[0].body.operation_id, "stable-operation");
  assert.equal(page.calls[0].body.kind, undefined);
  assert.equal(page.get("-timeline").children[0].children[1].textContent, "<i>original</i>");
  await page.response({ turn: turn("queued") });
  await page.poll();
  await page.response({ thread_id: "thread-a", turns: [turn("running", { preview: "<b>part" })] });
  const story = page.get("-timeline");
  assert.equal(story.children[1].children[1].textContent, "<b>part");
  assert.equal(story.children[1].children[1].children.length, 0);
  assert.equal(page.get("-send").disabled, true);

  await page.poll();
  page.select("b", "Clock");
  assert.equal(story.children.length, 0);
  await page.response({ thread_id: "thread-a", turns: [turn("completed", { reply: "Late reply" })] });
  await page.response();
  assert.equal(story.children.length, 0);
  assert.equal(page.get("-text").value, "");
  assert.equal(page.get("-send").disabled, false);
});

test("a lost send receipt is looked up by the original operation", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  page.get("-text").value = "<i>original</i>";
  page.get("-form").trigger("submit");
  page.calls.shift().reject(new Error("Lost response"));
  await tick();
  assert.equal(page.get("-check").hidden, false);
  await page.poll();
  assert.equal(page.calls[0].route, "/api/projects/chat/history");
  assert.equal(page.calls[0].body.operation_id, "stable-operation");
  await page.response({ turn: turn("completed", { reply: "Recovered reply" }) });
  await page.response({ thread_id: "thread-a", turns: [turn("completed", { reply: "Recovered reply" })] });
  assert.equal(page.get("-timeline").children[1].children[1].textContent, "Recovered reply");
  assert.equal(page.get("-check").hidden, true);
  assert.equal(page.calls.length, 0);
});

test("the design action submits the same composer text and shows only verified delegation details", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  const text = "  Develop this fictional tide clock.  ";
  page.get("-text").value = text;
  const toggle = page.get("-mode-toggle");
  toggle.trigger("click");
  assert.equal(toggle["aria-expanded"], "true");
  assert.equal(page.get("-mode-label").hidden, true);
  assert.strictEqual(page.focused.at(-1), page.get("-mode-upload"));
  page.get("-mode-picker").listeners.get("keydown")({ key: "Escape", preventDefault() {} });
  assert.equal(toggle["aria-expanded"], "false");
  assert.strictEqual(page.focused.at(-1), toggle);
  toggle.trigger("click");
  page.clickOutside();
  assert.equal(toggle["aria-expanded"], "false");
  toggle.trigger("click");
  page.get("-mode-design").trigger("click");
  assert.equal(page.calls.length, 0);
  assert.equal(page.get("-text").value, text);
  assert.equal(page.get("-mode-name").textContent, "开始GDD创作");
  assert.equal(toggle["aria-expanded"], "false");
  assert.strictEqual(page.focused.at(-1), page.get("-text"));
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind, "design");
  assert.equal(page.calls[0].body.text, text);
  const routed = turn("completed", {
    kind: "design", text, delegation: { workflow_id: "gds-create-game-brief", child_task_id: "a".repeat(32) },
  });
  await page.response({ turn: routed });
  await page.poll();
  await page.response({ thread_id: "thread-a", turns: [routed] });
  const rows = page.get("-timeline").children;
  assert.equal(rows[0].children[1].textContent, text);
  assert.match(rows[1].children[1].textContent, /已完成/);
  assert.equal(page.get("-children").hidden, true);
  await page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-heading").textContent, "项目主对话");
  assert.match(page.get("-child-title").textContent, /GDD 创作/);
  const handoff = page.get("-child-timeline").children[1];
  assert.match(handoff.children[1].textContent, /游戏简报/);
  assert.doesNotMatch(handoff.children[1].textContent + rows[1].children[1].textContent, /gds-/i);
  assert.equal(handoff.children[2].href, "#execution-task-" + "a".repeat(32));
  await handoff.children[2].trigger("click");
  assert.deepEqual(page.opened, [["workspace", "a".repeat(32), "gds-create-game-brief"]]);
  assert.doesNotMatch(rows.map(row => row.children[1].textContent).join(" "), /gds-|已委派/);
});

test("authentication loss preserves an ambiguous send until its original receipt is verified", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  page.get("-text").value = "<i>original</i>";
  page.get("-form").trigger("submit");
  page.calls.shift().reject(new Error("Lost write response"));
  await tick();
  page.get("-check").trigger("click");
  const retry = page.calls.shift();
  assert.equal(retry.body.operation_id, "stable-operation");
  retry.reject(Object.assign(new Error("Pairing expired"), { status: 401, code: "not_authenticated" }));
  await tick();
  await page.poll();
  assert.equal(page.calls[0].route, "/api/projects/chat/history");
  assert.equal(page.calls[0].body.operation_id, "stable-operation");
  page.calls.shift().reject(Object.assign(new Error("Origin blocked"), { status: 403, code: "invalid_origin" }));
  await tick();
  await page.poll();
  const lookup = await page.response({ turn: turn("completed", { reply: "Original reply" }) });
  assert.equal(lookup.route, "/api/projects/chat/history");
  assert.equal(lookup.body.operation_id, "stable-operation");
  await page.response({ thread_id: "thread-a", turns: [turn("completed", { reply: "Original reply" })] });
  assert.equal(page.get("-timeline").children[1].children[1].textContent, "Original reply");
  assert.equal(page.calls.length, 0);
});

test("an exact child lookup checks workspace, project, task, role, and workflow without the current page", () => {
  const context = vm.createContext({});
  vm.runInContext(readFileSync(path.join(__dirname, "../web/execution-cursors.js"), "utf8"), context);
  const request = { projectId: "a", workspaceId: "workspace", tasks: new Map() };
  const task = { task_id: "a".repeat(32), project_id: "a", workspace_id: "workspace", role: "design-child",
    gds: { workflow_id: "gds-create-game-brief" } };
  const result = { project_id: "a", workspace_id: "workspace", task };
  const verify = value => context.verifyDelegatedTask(request, value, "workspace", task.task_id, task.gds.workflow_id);
  assert.equal(verify(result), task);
  for (const change of [{ project_id: "b" }, { workspace_id: "other" }, { task_id: "b".repeat(32) },
    { role: "project-chat" }, { gds: { workflow_id: "gds-gdd" } }]) {
    assert.throws(() => verify({ ...result, task: { ...task, ...change } }));
  }
});

test("confirmed missing history uses the same task-bound replacement after loss of its response", async () => {
  const page = browser();
  const originalTask = {
    ...turn("missing_session").task, task_id: "old-task", session_id: "old-native",
    operation_id: "missing-operation", history_gap: { original_session_id: "old-native" },
  };
  const missing = turn("missing_session", { operation_id: "missing-operation", task: originalTask });
  page.chat.update();
  await page.response({ thread_id: "thread-a", turns: [missing], native_task: originalTask });
  assert.equal(page.get("-replace").hidden, false);
  assert.equal(page.get("-send").disabled, true);
  const first = page.get("-replace").trigger("click");
  const originalRequest = page.calls.shift();
  assert.equal(originalRequest.route, "/api/projects/execution/replace-session");
  assert.equal(originalRequest.body.task_id, "old-task");
  assert.equal(originalRequest.body.operation_id, "missing-operation");
  assert.equal(originalRequest.body.session_id, "old-native");
  originalRequest.reject(new Error("Lost replacement response"));
  await first;
  const repeated = page.get("-replace").trigger("click");
  const retry = page.calls.shift();
  assert.deepEqual(retry.body, originalRequest.body);
  retry.resolve({
    workspace_id: "workspace", project_id: "a", operation_id: originalRequest.body.replacement_id,
    replacement: { original_task_id: "old-task", operation_id: "missing-operation", original_session_id: "old-native" },
  });
  await repeated;
  await page.poll();
  const native = { ...turn("completed").task, task_id: "new-task", session_id: "new-native" };
  await page.response({
    thread_id: "thread-a", native_task: native,
    turns: [{ ...missing, task: native, original_task: originalTask, reply: "Recovered reply" }],
  });
  assert.equal(page.get("-replace").hidden, true);
  assert.equal(page.get("-timeline").children[1].dataset.originalTaskId, "old-task");
  assert.equal(page.get("-timeline").children[2].children[1].textContent, "Recovered reply");
  assert.equal(page.get("-send").disabled, false);
});

test("project entry returns to the server-owned main thread after browsing older conversations", async () => {
  const page = browser();
  const threads = [{ thread_id: "newest", title: "Old alternate", sequence: 2 }];
  page.chat.update();
  assert.equal(page.calls[0].body.thread_id, undefined);
  await page.response({ thread_id: "main-a", main_thread_id: "main-a", threads });
  assert.equal(page.get("-heading").textContent, "项目主对话");
  assert.equal(page.get("-threads").value, "main-a");

  page.get("-mode-toggle").trigger("click");
  page.get("-mode-research").trigger("click");
  assert.equal(page.get("-mode-name").textContent, "公开研究");
  page.get("-threads").value = "newest";
  page.get("-threads").trigger("change");
  assert.equal(page.calls[0].body.thread_id, "newest");
  await page.response({ thread_id: "newest", main_thread_id: "main-a", threads });
  // ADR-0055. A selected secondary conversation has its own working version.
  assert.equal(page.get("-heading").textContent, "项目主对话");
  assert.equal(page.get("-guide").hidden, false);
  assert.equal(page.get("-mode-label").hidden, true);
  assert.equal(page.get("-mode-research").hidden, true);

  // ADR-0055. A request for the default conversation still has an exact owner while history loads.
  assert.equal(page.chat.navigate("main-a"), true);
  assert.equal(page.chat.selectedThread(), "main-a");
  assert.equal(page.calls[0].body.thread_id, "main-a");
  await page.response({ thread_id: "main-a", main_thread_id: "main-a", threads });
  assert.equal(page.chat.selectedThread(), "main-a");

  page.select("b", "Clock");
  await page.response();
  page.select("a", "Harbor");
  assert.equal(page.calls[0].body.thread_id, undefined);
  await page.response({ thread_id: "main-a", main_thread_id: "main-a", threads });
  assert.equal(page.get("-threads").value, "main-a");
});

test("named research sends the observed choice with the topic and keeps rejected drafts", async () => {
  for (const name of ["GDD.md", "Active.md"]) {
    const page = browser();
    page.chat.update();
    await page.response({ research: { choice: "skipped", generation: 1 } });
    page.get("-mode-toggle").trigger("click");
    page.get("-mode-research").trigger("click");
    const draft = "Public topic\n文件名：" + name;
    editDraft(page, draft);
    page.get("-form").trigger("submit");
    await tick();
    assert.equal(page.calls.length, 1);
    const call = page.calls.shift();
    assert.equal(call.route, "/api/projects/chat/send");
    assert.equal(call.body.text, "Public topic");
    assert.equal(call.body.artifact_filename, name);
    assert.deepEqual({ ...call.body.research_choice }, { choice: "skipped", generation: 1 });
    call.reject({ status: 409, code: "artifact_name_conflict" });
    await tick();
    assert.equal(page.get("-text").value, draft);
    assert.equal(page.calls.length, 0);
  }
});

test("the main conversation launches research, resumes the exact checkpoint and shows failures in chat", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  assert.equal(page.get("-guide").hidden, false);
  assert.equal(page.get("-research-skip").hidden, false);
  const text = "Public puzzle conventions";
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-research").trigger("click");
  page.get("-text").value = text;
  assert.equal(page.calls.length, 0);
  assert.equal(page.get("-text").value, text);
  assert.equal(page.get("-mode-name").textContent, "公开研究");
  page.get("-form").trigger("submit");
  await tick();
  assert.equal(page.calls[0].route, "/api/projects/chat/send");
  assert.equal(page.calls[0].body.main, true);
  assert.equal(page.calls[0].body.kind, "research");
  assert.equal(page.calls[0].body.text, text);
  assert.deepEqual({ ...page.calls[0].body.research_choice }, { choice: "undecided", generation: 0 });
  const task = { ...turn("queued").task, task_id: "a".repeat(32), operation_id: "research-first",
    role: "design-child", directory: "isolated", gds: { workflow_id: "gds-domain-research",
      checkpoint: { id: "first", step: "scope", choices: ["C"], question: "Confirm scope?" } } };
  const initial = turn("queued", { kind: "research", text, activity: task });
  await page.response({ turn: initial });
  await page.poll();
  const waiting = { ...task, status: "awaiting_answer" };
  await page.response({ thread_id: "thread-a", main_thread_id: "thread-a",
    research: { choice: "enabled", generation: 1 }, turns: [{ ...initial, task: waiting, activity: waiting }] });
  assert.equal(page.get("-research-skip").hidden, true);
  assert.equal(page.get("-children").hidden, true);
  await page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-heading").textContent, "项目主对话");
  assert.match(page.get("-timeline").children[2].children[1].textContent, /Confirm scope/);
  const card = page.get("-child-timeline").children[1];
  assert.match(card.children[1].textContent, /等待您确认\.\.\./);
  assert.equal(card.children[2].children[0].textContent, "Confirm scope?");
  assert.equal(card.children[2].children.some(node => ["form", "select", "button"].includes(node.tagName)), false);
  assert.equal(page.get("-mode-label").hidden, false);
  assert.equal(page.get("-mode-toggle").disabled, false);
  page.get("-child-text").value = "continue";
  page.get("-child-text").trigger("input");
  page.get("-child-form").trigger("submit");
  await waitForChildRequest(page);
  const next = page.calls.shift();
  assert.equal(next.route, "/api/projects/execution/resume");
  assert.equal(next.body.task_id, waiting.task_id);
  assert.equal(next.body.session_id, waiting.session_id);
  assert.equal(next.body.checkpoint_id, "first");
  assert.equal(next.body.prompt, "continue");
  next.resolve({ ...task, operation_id: next.body.operation_id });
  await tick();
  assert.equal(page.get("-child-text").value, "");
  await page.poll();
  const failed = { ...waiting, status: "retryable", operation_id: next.body.operation_id,
    diagnostic: "opencode_research_login_required", gds: { ...waiting.gds, pending_reply: "continue" },
    replies: [{ operation_id: next.body.operation_id, text: "continue" }] };
  await page.response({ thread_id: "thread-a", main_thread_id: "thread-a",
    research: { choice: "enabled", generation: 1 }, turns: [{ ...initial, task: failed, activity: failed }] });
  assert.equal(page.get("-child-timeline").children[1].children[1].textContent, "continue");
  assert.strictEqual(page.get("-child-timeline").children[2], card);
  assert.match(card.children[1].textContent, /Local 01 的 ChatGPT/);
  const input = page.get("-child-text");
  const retry = page.get("-child-retry");
  assert.equal(input.disabled, false);
  assert.notEqual(input.readOnly, true);
  assert.equal(retry.hidden, false);
  assert.equal(retry.disabled, false);
  assert.equal(page.get("-child-send").disabled, false);
  input.value = "Keep this new draft during the retry";
  input.trigger("input");
  assert.equal(page.calls.length, 0);
  const retrying = retry.trigger("click");
  await waitForChildRequest(page);
  const retried = page.calls.shift();
  assert.equal(retried.route, "/api/projects/execution/resume");
  assert.equal(retried.body.task_id, waiting.task_id);
  assert.equal(retried.body.prompt, "continue");
  retried.resolve({ ...waiting, operation_id: retried.body.operation_id });
  await retrying;
  assert.equal(input.value, "Keep this new draft during the retry");
  assert.equal(page.opened.length, 0);
});

test("an explicit skill can be exited and resumed without routing ordinary chat into it", async () => {
  const page = browser();
  page.chat.update();
  const task = { ...turn("running").task, task_id: "a".repeat(32), operation_id: "research-op",
    status: "running", role: "design-child", directory: "isolated",
    gds: { workflow_id: "gds-domain-research",
      checkpoint: { id: "first", step: "scope", choices: [], question: "Confirm scope?" } } };
  const research = turn("running", { kind: "research", operation_id: "research-op", task, activity: task });
  const history = { thread_id: "thread-a", research: { choice: "enabled", generation: 1 } };
  await page.response({ ...history, turns: [research] });
  const input = page.get("-text");
  const send = page.get("-send");
  const label = page.get("-mode-label");
  const plus = page.get("-mode-toggle");
  const exit = page.get("-mode-exit");
  assert.equal(label.hidden, true);
  plus.trigger("click");
  page.get("-mode-research").trigger("click");
  assert.equal(label.hidden, false);
  assert.equal(send.disabled, false);
  exit.trigger("click");
  assert.equal(label.hidden, true);
  assert.equal(send.disabled, false);

  page.get("-children-toggle").trigger("click");
  const childInput = page.get("-child-text");
  assert.equal(childInput.disabled, false);
  assert.notEqual(childInput.readOnly, true);
  assert.equal(page.get("-child-send").disabled, false);
  childInput.value = "Keep the scope draft";
  childInput.trigger("input");
  page.get("-children-close").trigger("click");

  const waiting = { ...task, status: "awaiting_answer" };
  const checkpoint = { ...research, task: waiting, activity: waiting };
  await page.poll();
  await page.response({ ...history, turns: [checkpoint] });
  assert.equal(label.hidden, true);
  page.get("-next-action").trigger("click");
  assert.equal(page.get("-children").hidden, true);
  assert.equal(label.hidden, false);
  exit.trigger("click");
  await page.get("-children-toggle").trigger("click");
  assert.equal(childInput.value, "Keep the scope draft");
  page.get("-children-close").trigger("click");
  assert.equal(page.get("-children").hidden, true);
  assert.equal(input.value, "");
  const text = "continue the public research";
  input.value = text;
  input.trigger("input");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].route, "/api/projects/chat/send");
  assert.equal(page.calls[0].body.kind, undefined);
  assert.equal(page.calls[0].body.text, text);
  assert.equal(page.calls[0].body.previous_operation, research.operation_id);
  const ordinary = turn("completed", { sequence: 2, text, reply: "Ordinary reply" });
  await page.response({ turn: ordinary });
  await page.poll();
  await page.response({ ...history, turns: [checkpoint, ordinary] });
  assert.equal(label.hidden, true);
  page.get("-children-toggle").trigger("click");
  assert.equal(childInput.value, "Keep the scope draft");
  // AD-8: the operator explicitly answers after leaving their separate discussion.
  assert.match(childInput.placeholder, /提问/);
  page.get("-discussion").trigger("click");
  assert.equal(childInput.value, "");
  assert.match(childInput.placeholder, /回复当前步骤/);
  childInput.value = "Explicit answer";
  childInput.trigger("input");
  page.get("-child-form").trigger("submit");
  await waitForChildRequest(page);
  const resume = page.calls.shift();
  assert.equal(resume.route, "/api/projects/execution/resume");
  assert.equal(resume.body.task_id, task.task_id);
  assert.equal(resume.body.session_id, task.session_id);
  assert.equal(resume.body.prompt, "Explicit answer");
  assert.equal(send.disabled, false);
  input.value = "A separate draft";
  input.trigger("input");
  resume.resolve({ ...task, operation_id: resume.body.operation_id });
  await tick();
  assert.equal(label.hidden, true);
  assert.equal(input.value, "A separate draft");
  assert.equal(childInput.value, "");
});

test("switching child tabs during a send preserves each draft and its task binding", async () => {
  const page = browser();
  page.chat.update();
  function checkpoint(kind, id, sequence) {
    const task = { ...turn("awaiting_answer").task, task_id: id.repeat(32), operation_id: kind + "-step",
      role: "design-child", directory: id + "-dir", session_id: id + "-native",
      gds: { workflow_id: kind === "research" ? "gds-domain-research" : "gds-create-game-brief",
        checkpoint: { id: kind + "-checkpoint", step: "scope", choices: [], question: kind + " question" } } };
    return turn("awaiting_answer", { kind, sequence, operation_id: kind + "-start", text: kind + " topic", activity: task });
  }
  const research = checkpoint("research", "a", 1);
  const design = checkpoint("design", "b", 2);
  await page.response({ thread_id: "thread-a", turns: [research, design] });
  const main = page.get("-text");
  main.value = "Main draft";
  main.trigger("input");
  page.get("-children-toggle").trigger("click");
  const tabs = page.get("-children-list");
  const child = page.get("-child-text");
  assert.equal(tabs.children[0].children[0]["aria-selected"], "true");
  child.value = "Draft for design only";
  child.trigger("input");
  page.get("-child-form").trigger("submit");
  await waitForChildRequest(page);
  const sent = page.calls.shift();
  assert.equal(sent.body.task_id, design.activity.task_id);
  assert.equal(sent.body.prompt, "Draft for design only");
  assert.equal(child.disabled, false);
  assert.notEqual(child.readOnly, true);
  child.value = "A second design draft during the send";
  child.trigger("input");
  await tabs.children[1].children[0].trigger("click");
  assert.equal(child.value, "");
  child.value = "Draft for research only";
  child.trigger("input");
  sent.resolve({ ...design.activity, operation_id: sent.body.operation_id });
  await tick();
  assert.equal(child.value, "Draft for research only");
  assert.equal(main.value, "Main draft");
  assert.equal(tabs.children[1].children[0]["aria-selected"], "true");
  await tabs.children[0].children[0].trigger("click");
  assert.equal(child.value, "A second design draft during the send");
  assert.equal(tabs.children[0].children[0]["aria-selected"], "true");
  await tabs.children[1].children[0].trigger("click");
  assert.equal(child.value, "Draft for research only");
});

test("closing selected and background tabs keeps every child and its draft",async()=>{
  const page=browser();
  page.chat.update();
  const turns=Array.from({length:12},(_,i)=>turn("completed",{kind:"design",sequence:i+1,operation_id:"tab-"+i,text:"Brief "+i}));
  await page.response({thread_id:"thread-a",turns});
  page.get("-children-toggle").trigger("click");
  const list=page.get("-children-list"), input=page.get("-child-text");
  assert.equal(list.children.length,12);
  input.value="My note";input.trigger("input");
  await list.children[1].children[1].trigger("click");
  assert.equal(list.children[1].hidden,true);
  assert.equal(input.value,"My note");
  await list.children[0].children[1].trigger("click");
  assert.equal(list.children[2].children[0]["aria-selected"],"true");
  assert.equal(input.value,"");
  await list.children[0].children[0].trigger("click");
  assert.equal(list.children[0].hidden,false);
  assert.equal(input.value,"My note");
  assert.equal(page.calls.length,0);
});

test("a completed task opens its own verified report and citations inside the conversation", async () => {
  const page = browser();
  page.chat.update();
  const task = { ...turn("completed").task, task_id: "a".repeat(32), operation_id: "final-step",
    gds: { workflow_id: "gds-domain-research", checkpoint: { id: "last", step: "complete" } } };
  await page.response({ thread_id: "thread-a", turns: [turn("completed", { kind: "research", activity: task })] });
  assert.match(page.get("-timeline").children[1].children[1].textContent, /已完成/);
  page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-children").hidden, false);
  const card = page.get("-child-timeline").children[1];
  assert.match(card.children[1].textContent, /已完成/);
  const panel = card.children[3];
  assert.equal(panel.open, true);
  assert.equal(page.calls[0].route, "/api/projects/execution/parent-result");
  assert.equal(page.calls[0].body.task_id, task.task_id);
  const url = "https://example.com/verified";
  await page.response({ task_id: task.task_id, status: "completed", history: [{ citations: [url] }],
    artifacts: [{ workspace_id: "workspace", project_id: "a", task_id: task.task_id, name: "domain-research.md",
      base_revision: 4, markdown: "<b>literal research report</b>" }] });
  const report = page.get("-timeline").children[2].children[1];
  assert.equal(report.children[1].textContent, "<b>literal research report</b>");
  assert.equal(report.children[2].textContent, url);
  assert.equal(panel.children[1].children[1].textContent, "<b>literal research report</b>");
  assert.equal(panel.children[1].children[2].textContent, url);
  assert.equal(panel.children[1].children[2].href, undefined);
  const draft = page.get("-child-text");
  assert.equal(draft.disabled, false);
  assert.notEqual(draft.readOnly, true);
  assert.equal(page.get("-child-send").disabled, false);
  draft.value = "Return to this saved report";
  draft.trigger("input");
  page.get("-children-close").trigger("click");
  assert.equal(page.get("-children").hidden, true);
  page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-children").hidden, false);
  assert.equal(draft.value, "Return to this saved report");
  assert.equal(page.get("-children-list").children.length, 1);
  assert.equal(panel.children[1].children[2].textContent, url);
  assert.equal(panel.children[1].children[2].href, undefined);
  assert.equal(page.calls.length, 0);
  panel.open = false;
  panel.trigger("toggle");
  panel.open = true;
  panel.trigger("toggle");
  assert.equal(page.calls[0].route, "/api/projects/execution/parent-result");
  await page.response({ task_id: task.task_id, status: "completed",
    history: [{ publication: "unverified", citations: [url] }], artifacts: [] });
  assert.match(panel.children[1].children[0].textContent, /待核对/);
  assert.equal(panel.children[1].children.length, 1);
  assert.equal(report.children.length, 1);
  assert.match(report.children[0].textContent, /待核对/);
  const file = page.get("-child-attachment-file");
  file.files = [{ name: "notes.txt", size: 4, arrayBuffer: async () => Buffer.from("tide") }];
  await file.trigger("change");
  const sending = page.get("-child-form").trigger("submit");
  const request = page.calls[0];
  assert.equal(request.route, "/api/projects/chat/send");
  assert.equal(request.body.child_task_id, task.task_id);
  assert.equal(request.body.attachment.filename, "notes.txt");
  const item = turn("completed", { kind: "child_chat", thread_id: "child:" + task.task_id,
    text: draft.value, attachment: { filename: "notes.txt" }, reply: "Child discussion reply." });
  await page.response({ turn: item });
  await sending;
  assert.equal(draft.value, "");
  assert.equal(page.get("-child-timeline").children.at(-1).children[1].textContent, item.reply);
  assert.equal(page.get("-timeline").children.length, 3);
  assert.doesNotMatch(page.get("-timeline").children.map(r => r.children[1].textContent).join(" "), /Child discussion reply/);
  assert.equal(page.opened.length, 0);
});

test("the child history can open an older task without borrowing another thread's receipts", async () => {
  const page = browser();
  page.chat.update();
  const owner = { thread_id: "thread-a", main_thread_id: "thread-a" };
  const parent = turn("completed", { sequence: 3, reply: "Main-only conversation" });
  const item = { operation_id: "older", sequence: 2, kind: "design", title: "Earlier design" };
  await page.response({ ...owner, turns: [parent], skills: [], skills_before: 3 });
  assert.equal(page.get("-children-toggle").hidden, true);
  await page.poll();
  await page.response({ ...owner, turns: [parent],
    skills: [{ operation_id: "recent", sequence: 4, kind: "research", title: "Recent research" }], skills_before: 4 });
  page.get("-children-toggle").trigger("click");
  const recent = turn("awaiting_answer", { kind: "research", operation_id: "recent", sequence: 4, text: "Recent research" });
  await page.response({ turn: recent });
  const load = page.get("-more-children").trigger("click");
  const request = await page.response({ ...owner, skills: [item], skills_before: null });
  assert.equal(request.body.skills_before, 4);
  await load;
  const list = page.get("-children-list");
  assert.equal(list.children.length, 2);
  const button = list.children[1].children[0];
  const denied = button.trigger("click");
  await page.response({ turn: turn("completed", { ...item, thread_id: "foreign", text: "Do not show this" }) });
  await denied;
  assert.equal(page.get("-mode-label").hidden, true);
  const opened = button.trigger("click");
  await page.response({ turn: turn("completed", { ...item, text: "Earlier design" }) });
  await opened;
  assert.match(page.get("-child-title").textContent, /GDD 创作 · Earlier design/);
  assert.equal(page.get("-heading").textContent, "项目主对话");
  assert.equal(page.get("-child-timeline").children[0].children[1].textContent, "Earlier design");
  assert.equal(page.get("-timeline").children[1].children[1].textContent, "Main-only conversation");
  page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-children").hidden, true);
});

test("the plus menu accepts and sends TXT attachments, then renders the stored filename", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  const toggle = page.get("-mode-toggle");
  const picker = page.get("-attachment-file");
  let pickerOpened = false;
  picker.click = () => { pickerOpened = true; };
  toggle.trigger("click");
  page.get("-mode-upload").trigger("click");
  assert.equal(pickerOpened, true);
  const fakeFile = (name, contents) => ({ name, size: contents.length,
    arrayBuffer: async () => new TextEncoder().encode(contents).buffer });

  picker.files = [fakeFile("bad.pdf", "wrong")];
  await picker.trigger("change");
  assert.match(page.get("-attachment-note").textContent, /只接受/);
  assert.equal(page.get("-attachment").hidden, true);
  assert.equal(page.calls.length, 0);
  picker.files = [fakeFile("Readme.TXT", "small sample")];
  await picker.trigger("change");
  assert.equal(page.get("-attachment-note").hidden, true);
  assert.equal(page.get("-attachment-name").textContent, "TXT · Readme.TXT");
  assert.equal(page.get("-text").required, false);
  page.get("-attachment-clear").trigger("click");
  assert.equal(page.get("-attachment").hidden, true);
  assert.equal(page.get("-text").required, true);
  picker.files = [fakeFile("Readme.TXT", "small sample")];
  await picker.trigger("change");
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.text, "");
  assert.deepEqual({ ...page.calls[0].body.attachment }, { filename: "Readme.TXT", content_base64: "c21hbGwgc2FtcGxl" });
  const stored = turn("completed", { text: "", attachment: { filename: "Readme.TXT", byte_count: 12 } });
  await page.response({ turn: stored });
  assert.equal(page.get("-attachment").hidden, true);
  await page.poll();
  await page.response({ thread_id: "thread-a", turns: [stored] });
  const row = page.get("-timeline").children[0];
  assert.equal(row.children[1].hidden, true);
  assert.equal(row.children[2].textContent, "TXT · Readme.TXT");
});

test("the main composer can explicitly ask about one child and link the answer back to it", async () => {
  const page = browser();
  page.chat.update();
  const child = turn("completed", { kind: "design", operation_id: "design-child", text: "Harbor design" });
  await page.response({ thread_id: "thread-a", turns: [child] });
  page.get("-children-toggle").trigger("click");
  assert.equal(page.get("-ask-child").hidden, false);
  page.get("-ask-child").trigger("click");
  assert.equal(page.get("-mode-label").hidden, true);
  assert.equal(page.get("-reference").hidden, false);
  assert.match(page.get("-reference-title").textContent, /Harbor design/);
  page.get("-text").value = "Tell me more.";
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.kind, undefined);
  assert.equal(page.calls[0].body.skill_reference, "design-child");
  const reference = { operation_id: "design-child", title: "Harbor design", kind: "design" };
  await page.response({ turn: turn("completed", { sequence: 2, text: "Tell me more.",
    reply: "The saved design.", skill_reference: reference }) });
  assert.equal(page.get("-reference").hidden, true);
  const citation = page.get("-timeline").children[3].children[2];
  assert.match(citation.textContent, /Harbor design/);
  await citation.trigger("click");
  assert.match(page.get("-child-title").textContent, /GDD 创作 · Harbor design/);
});

test("chat guides one next action based on the current scoped draft and explicit research choice", async () => {
  const page = browser();
  page.chat.update();
  await page.response({ research: { choice: "skipped", generation: 1 } });
  assert.equal(page.get("-next-action").textContent, "写下设计想法");
  assert.equal(page.get("-research-skip").hidden, true);
  page.get("-next-action").trigger("click");
  assert.strictEqual(page.focused.at(-1), page.get("-text"));

  await page.poll();
  await page.response({ research: { choice: "enabled", generation: 2 } });
  assert.equal(page.get("-next-action").textContent, "填写公开研究主题");
  page.get("-next-action").trigger("click");
  assert.equal(page.get("-mode-name").textContent, "公开研究");
  assert.strictEqual(page.focused.at(-1), page.get("-text"));

  page.change({ design_inputs: [{ id: "current-draft", revision: 4 }] });
  await page.poll();
  await page.response({ research: { choice: "enabled", generation: 2 } });
  assert.notEqual(page.get("-next-action").textContent, "查看 GDD 核验");
  await page.poll();
  await page.response({ research: { choice: "enabled", generation: 2 },
    guide_inputs:{briefs:[],drafts:[{filename:"A.md",version_id:"vA",source_id:"current-draft",ready:true}]} });
  page.element("rule-checks").selectSource = id => id === "current-draft";
  assert.equal(page.get("-next-action").textContent, "查看 GDD 核验");
  const checks = page.element("rule-checks");
  checks.tagName = "DETAILS";
  page.get("-next-action").trigger("click");
  assert.equal(page.element("project-view").open, true);
  assert.equal(page.get("-action-checks").open, true);
  assert.equal(checks.open, true);
  assert.strictEqual(page.focused.at(-1), checks);
});

test("task deep links reveal the existing chat panel only within the selected project", async () => {
  const page = browser();
  page.chat.update();
  await page.response();
  const exact = "execution-task-" + "a".repeat(32);
  page.hash("#" + exact);
  assert.equal(page.element("project-view").open, true);
  assert.equal(page.get("-action-tasks").open, true);
  assert.strictEqual(page.scrolled.at(-1), page.element(exact));

  page.select("b", "Clock");
  await page.response();
  assert.equal(page.element("project-view").open, false);
  assert.equal(page.get("-action-tasks").open, false);
  page.get("-recovery").trigger("click");
  assert.equal(page.get("-action-tasks").open, true);
});

test("OpenCode retry and native sign-in stay bound to the exact research attempt", async () => {
  const page = browser();
  page.select("a", "Harbor's $Dock");
  const task = { ...turn("unavailable").task, executor: "opencode", session_id: null, task_id: "c".repeat(32),
    operation_id: "research-first", diagnostic: "executor_not_installed", run: { dispatch_state: "not_sent", generation: 0 },
    gds: { workflow_id: "gds-domain-research", checkpoint: { id: "first", step: "scope", choices: [], question: "" } } };
  const initial = turn("unavailable", { kind: "research", activity: task });
  await page.response({ thread_id: "thread-a", turns: [initial] });
  page.get("-children-toggle").trigger("click");
  const card = page.get("-child-timeline").children[1];
  assert.equal(card.children[2].children.length, 1);

  await page.poll();
  const exhausted = { ...task, diagnostic: "gds_research_search_unavailable",
    gds: { ...task.gds, blocker_message: "Only broad market data." } };
  await page.response({ thread_id: "thread-a", turns: [{ ...initial, activity: exhausted }] });
  assert.equal(card.children[2].children.length, 0);
  assert.match(card.children[1].textContent, /本次研究已关闭.*Only broad market data.*原任务不能继续/);
  assert.doesNotMatch(card.children[1].textContent, /原步骤重试/);

  await page.poll();
  const login = { ...task, session_id: "native", status: "retryable", diagnostic: "opencode_research_login_required" };
  await page.response({ thread_id: "thread-a", turns: [{ ...initial, activity: login }] });
  const button = card.children.find(node => node.tagName === "button" && node.textContent === "登录 ChatGPT");
  assert.equal(button.hidden, false);
  const started = button.trigger("click");
  const startedReceipt = await page.response({ status: "login_window_started", task_id: task.task_id,
    operation_id: task.operation_id });
  assert.equal(startedReceipt.route, "/api/projects/execution/opencode-research-login");
  assert.deepEqual({ ...startedReceipt.body }, { name: "Harbor's $Dock", project_id: "a",
    task_id: task.task_id, operation_id: task.operation_id });
  await started;
  assert.equal(card.children[2].children.length, 1);

  await page.poll();
  const scope = { ...login, status: "awaiting_answer", diagnostic: null, gds: { ...login.gds,
    checkpoint: { ...login.gds.checkpoint, topic_proposal: "Tide puzzles", choices: ["C"] } } };
  await page.response({ thread_id: "thread-a", turns: [{ ...initial, activity: scope }] });
  assert.match(card.children[1].textContent, /TinyFish.*确认后/);
  assert.match(card.children[2].children[0].textContent, /待确认的公开检索主题.*Tide puzzles/);
  assert.match(card.children[2].children[1].textContent, /确认并开始搜索/);
  assert.equal(button.hidden, true);

  await page.poll();
  const blocked = { ...login, status: "unavailable", diagnostic: "provider_content_filtered",
    gds: { ...login.gds, stage_review: "Saved synthetic review." } };
  await page.response({ thread_id: "thread-a", turns: [{ ...initial, activity: blocked }] });
  assert.equal(card.children[2].children[0].textContent, "Saved synthetic review.");
  assert.match(card.children[1].textContent, /拦截/);
});

test("only fresh untitled fork receipts use the existing scoped navigation rename", async () => {
  for (const title of [undefined, "分支-Server name"]) {
    const edits = [];
    const row = { navigation: { project_id: "a", threads: [{ thread_id: "thread-a", title: "Parent alias" }] } };
    const page = browser(new Map(), "workspace", () => ({ projects: [row], edit: async (...args) => edits.push(args) }));
    page.chat.update();
    await page.response({ thread_id: "thread-a", turns: [turn("completed", {
      operation_id: "one", text: "Later", reply: "Reply", task: { executor: "opencode", status: "completed" },
    })] });
    page.get("-timeline").children[1].children[2].children[1].trigger("click");
    await page.response({ thread_id: "thread-b", parent_thread_id: "thread-a", operation_id: "stable-operation",
      anchor_operation: "one", title });
    assert.deepEqual(edits, title ? [] : [[row, "thread-b", "rename", "分支-Parent alias"]]);
    assert.equal(page.calls[0].body.thread_id, "thread-b");
  }
});

// AD-3 and AD-4: branch receipts, drafts and child context are bound to one conversation.
test("fork the selected answer, restore a branch and leave the parent draft intact", async () => {
  const page = browser();
  const first = turn("completed", { operation_id: "one", text: "Amber", reply: "Answer A",
    task: { executor: "opencode", status: "completed", session_id: "native-a", updated_utc: "2026-01-02T03:04:05Z" } });
  const parent = { thread_id: "thread-a", turns: [first] };
  const branch = { parent_thread_id: "thread-a", anchor_operation: "one", title: "分支-Amber" };
  const child = { thread_id: "thread-b", main_thread_id: "thread-a", branch,
    threads: [{ thread_id: "thread-a", title: "A" }, { ...branch, thread_id: "thread-b" }],
    turns: [{ ...first, thread_id: "thread-b", inherited: true, task: { status: "completed", executor: "opencode" } }] };
  page.chat.update();
  await page.response(parent);
  page.get("-text").value = "parent draft";
  const buttons = page.get("-timeline").children[1].children[2].children;
  assert.deepEqual(buttons.slice(0, 2).map(node => node["aria-label"]), ["复制", "在新聊天中创建分支"]);
  assert.equal(buttons[0].title, "复制");
  assert.equal(buttons[1].title, "在新聊天中创建分支");
  assert.ok(buttons.slice(0, 2).every(node => node.children[0].tagName === "svg"));
  assert.equal(buttons[2].dateTime, "2026-01-02T03:04:05.000Z");
  buttons[1].trigger("click");
  buttons[1].trigger("click");
  assert.equal(page.calls.length, 1);
  assert.equal(page.calls[0].route, "/api/projects/chat/fork");
  assert.equal(page.calls[0].body.anchor_operation, "one");
  await page.response({ ...branch, thread_id: "thread-b", operation_id: "stable-operation" });
  assert.equal(page.calls[0].body.thread_id, "thread-b");
  await page.response(child);
  assert.equal(page.get("-threads").value, "thread-b");
  assert.equal(page.get("-threads").children[1].text, "└ 分支-Amber");
  assert.equal(page.get("-heading").textContent, "分支-Amber");
  assert.equal(page.get("-branch-parent").hidden, false);
  assert.equal(page.get("-text").value, "");
  page.get("-branch-parent").trigger("click");
  await page.response(parent);
  assert.equal(page.get("-text").value, "parent draft");
  page.get("-threads").value = "thread-b";
  page.get("-threads").trigger("change");
  await page.response(child);
  page.get("-text").value = "new direction";
  page.get("-form").trigger("submit");
  assert.equal(page.calls[0].body.previous_operation, "one");
  assert.equal(page.calls[0].body.main, true);
  assert.equal(page.calls[0].body.thread_id, "thread-b");
});

test("a late fork receipt never changes the next project", async () => {
  const page = browser();
  page.chat.update();
  await page.response({ thread_id: "thread-a", turns: [turn("completed", { reply: "Answer",
    task: { status: "completed", executor: "opencode" } })] });
  page.get("-timeline").children[1].children[2].children[1].trigger("click");
  page.select("b", "Other");
  await page.response({ thread_id: "new", parent_thread_id: "thread-a",
    anchor_operation: "stable-operation", operation_id: "stable-operation" });
  await page.response({ thread_id: "thread-other" });
  assert.equal(page.calls.length, 0);
  assert.equal(page.get("-threads").value, "thread-other");
  assert.equal(page.get("-branch-parent").hidden, true);
});

// ACCESS-04, ADR-0035. A link or download instruction has no separate browser capability.
test("old URL commands in both composers use only the chat endpoint", async () => {
  for (const child of [false, true]) {
    const page = browser();
    page.chat.update();
    await page.response({thread_id:"thread-a",turns:[turn("completed",{kind:"design"})]});
    if (child) page.get("-children-toggle").trigger("click");
    const prefix = child ? "-child" : "";
    const text = child ? "download https://example.org/data.txt" : "阅读 https://example.org/article";
    editDraft(page, text, prefix + "-text");
    page.get(prefix + "-form").trigger("submit");
    if (child) await waitForChildRequest(page);
    assert.equal(page.calls.length, 1);
    assert.equal(page.calls[0].route, "/api/projects/chat/send");
    assert.equal(page.calls[0].body.text, text);
  }
});

test("pointer focus styling ends on blur for both composers without affecting keyboard focus", () => {
  const page = browser();
  for (const suffix of ["-text", "-child-text"]) {
    const field = page.get(suffix);
    assert.equal(field.dataset.pointerFocus, undefined);
    field.trigger("pointerdown");
    assert.equal(field.dataset.pointerFocus, "");
    field.trigger("blur");
    assert.equal(field.dataset.pointerFocus, undefined);
  }
});

function editDraft(page, text, target = "-text") {
  page.get(target).value = text;
  page.get(target).trigger("input");
}

test("drafts survive project changes and reloads in their own workspace and mode", async () => {
  const storage = new Map();
  const page = browser(storage);
  page.chat.update();
  await page.response();
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-design").trigger("click");
  editDraft(page, "Design only");
  page.get("-mode-exit").trigger("click");
  editDraft(page, "  Keep spacing\nand lines  ");
  page.select("b", "Clock");
  await page.response();
  assert.equal(page.get("-text").value, "");
  editDraft(page, "B only");
  page.select("a", "Harbor");
  await page.response();
  assert.equal(page.get("-text").value, "  Keep spacing\nand lines  ");
  page.get("-mode-toggle").trigger("click");
  page.get("-mode-design").trigger("click");
  const reload = browser(storage);
  reload.chat.update();
  await reload.response();
  assert.equal(reload.get("-mode-name").textContent, "开始GDD创作");
  assert.equal(reload.get("-text").value, "Design only");
  assert.equal(reload.calls.length, 0);
  reload.get("-mode-exit").trigger("click");
  assert.equal(reload.get("-text").value, "  Keep spacing\nand lines  ");
  reload.select("b", "Clock");
  await reload.response();
  assert.equal(reload.get("-text").value, "B only");
  const other = browser(storage, "elsewhere");
  other.chat.update();
  await other.response({ workspace_id: "elsewhere" });
  assert.equal(other.get("-text").value, "");
});

test("two child tabs restore their own edits and do not replace the main draft", async () => {
  const storage = new Map();
  const page = browser(storage);
  const history = { thread_id: "thread-a", turns: [
    turn("completed", { kind: "research", operation_id: "research", sequence: 1 }),
    turn("completed", { kind: "design", operation_id: "design", sequence: 2 }),
  ] };
  page.chat.update();
  await page.response(history);
  editDraft(page, "Main");
  page.get("-children-toggle").trigger("click");
  editDraft(page, "Design", "-child-text");
  page.get("-children-list").children[1].children[0].trigger("click");
  editDraft(page, "Research", "-child-text");
  page.select("b", "Clock");
  await page.response();
  assert.equal(page.get("-child-text").value, "");
  const reload = browser(storage);
  reload.chat.update();
  await reload.response(history);
  assert.equal(reload.get("-children").hidden, false);
  assert.equal(reload.get("-child-text").value, "Research");
  reload.get("-children-list").children[0].children[0].trigger("click");
  assert.equal(reload.get("-child-text").value, "Design");
  assert.equal(reload.get("-text").value, "Main");
  assert.equal(reload.calls.length, 0);
});

test("an unsent new conversation survives reload without consuming its parent draft", async () => {
  const storage = new Map();
  const page = browser(storage);
  const history = { thread_id: "thread-a" };
  page.chat.update();
  await page.response(history);
  editDraft(page, "Parent");
  page.get("-new").trigger("click");
  await page.response(history);
  assert.equal(page.get("-text").value, "");
  editDraft(page, "Next");
  const reload = browser(storage);
  reload.chat.update();
  await reload.response(history);
  assert.equal(reload.get("-text").value, "Next");
  reload.get("-form").trigger("submit");
  assert.equal(reload.calls[0].body.thread_id, null);
  await reload.response({ turn: turn("completed", { text: "Next", thread_id: "thread-next" }) });
  assert.equal(reload.get("-text").value, "");
  const back = browser(storage);
  back.chat.update();
  await back.response(history);
  assert.equal(back.get("-text").value, "Parent");
  back.get("-new").trigger("click");
  await back.response(history);
  assert.equal(back.get("-text").value, "");
});

test("damaged citations warn only on their own history entries, including child discussions", async () => {
  const page = browser();
  page.chat.update();
  const valid = turn("completed", {operation_id:"first", text:"Earlier", reply:"Visible"});
  const damaged = turn("completed", {sequence:2, text:"Cited", reply:"Stored", mention_error:"artifact_changed"});
  const child = turn("completed", {sequence:3, operation_id:"design", kind:"design",
    task:{...valid.task, task_id:"c".repeat(32)}, discussion:[{...damaged, kind:"child_chat", operation_id:"aside"}]});
  await page.response({thread_id:"thread-a", turns:[valid, damaged, child]});
  const rows = page.get("-timeline").children;
  assert.equal(rows[0].children.length, 2);
  assert.equal(rows[1].children[1].textContent, "Visible");
  assert.match(rows[2].children[2].textContent, /引用无法核实/);
  assert.equal(rows[3].children[1].textContent, "Stored");
  page.get("-children-toggle").trigger("click");
  const aside = page.get("-child-timeline").children.find(row => row.children[1]?.textContent === "Cited");
  assert.match(aside.children[2].textContent, /引用无法核实/);
  assert.equal(page.calls.length, 0);
});

test("a reload checks an outstanding send once and removes only the acknowledged draft", async () => {
  const storage = new Map();
  const history = { thread_id: "thread-a" };
  const page = browser(storage);
  page.chat.update();
  await page.response(history);
  editDraft(page, "Message");
  page.get("-form").trigger("submit");
  const reload = browser(storage);
  reload.chat.update();
  assert.equal(reload.calls[0].route, "/api/projects/chat/history");
  const sent = turn("completed", { text: "Message" });
  await reload.response({ turn: sent });
  await reload.response({ ...history, turns: [sent] });
  assert.equal(reload.calls.length, 0);
  assert.equal(reload.get("-text").value, "");
  const back = browser(storage);
  back.chat.update();
  await back.response({ ...history, turns: [sent] });
  assert.equal(back.get("-text").value, "");
  editDraft(back, "Delete me");
  editDraft(back, "");
  const cleared = browser(storage);
  cleared.chat.update();
  await cleared.response(history);
  assert.equal(cleared.get("-text").value, "");
});

test("reconciling a child receipt after reload keeps the newer unsent edit", async () => {
  const storage = new Map();
  const page = browser(storage);
  const task = { ...turn("completed").task, task_id: "c".repeat(32) };
  const child = turn("completed", { kind: "design", operation_id: "design", task });
  page.chat.update();
  await page.response({ thread_id: "thread-a", turns: [child] });
  page.get("-children-toggle").trigger("click");
  editDraft(page, "Original", "-child-text");
  page.get("-child-form").trigger("submit");
  assert.equal(page.calls[0].body.child_task_id, task.task_id);
  editDraft(page, "Next question", "-child-text");
  const reload = browser(storage);
  reload.chat.update();
  const item = turn("completed", { kind: "child_chat", thread_id: "child:" + task.task_id, text: "Original" });
  await reload.response({ thread_id: "thread-a", turns: [{ ...child, discussion: [item] }] });
  assert.equal(reload.get("-child-text").value, "Next question");
  assert.equal(reload.get("-child-send").textContent, "发送");
  assert.equal(reload.calls.length, 0);
});

test("a rejected send retains its text and TXT attachment without automatically retrying", async () => {
  const storage = new Map();
  const page = browser(storage);
  page.chat.update();
  await page.response();
  editDraft(page, "Keep this message");
  const file = page.get("-attachment-file");
  file.files = [{ name: "draft.txt", size: 4, arrayBuffer: async () => Buffer.from("tide") }];
  await file.trigger("change");
  page.get("-form").trigger("submit");
  page.calls.shift().reject({ status: 409, code: "conflict", message: "Conflict" });
  await tick();
  const reload = browser(storage);
  reload.chat.update();
  await reload.response();
  assert.equal(reload.get("-attachment-name").textContent, "TXT · draft.txt");
  assert.equal(reload.get("-text").value, "Keep this message");
  assert.equal(reload.calls.length, 0);
});

// AD-8 / ADR-0035. An execution envelope is never a main-chat message.
test("main result rejects other owners and exposes neither task internals nor private discussion",async()=>{
  const page = browser();
  page.chat.update();
  const task = {...turn("completed").task,task_id:"a".repeat(32),operation_id:"final",
    gds:{workflow_id:"gds-domain-research",checkpoint:{id:"last",step:"hidden-tool"}},
    question_preview:"private stream",diagnostic:"private diagnostic"};
  const record = turn("completed",{kind:"research",activity:task});
  await page.response({thread_id:"thread-a",turns:[record]});
  assert.equal(page.get("-children").hidden,true);
  const response = {task_id:task.task_id,status:"completed",history:[{tool:"private call",
    records:[{conclusion:"Verified conclusion",args:"private input"}]}]};
  await page.response({...response,workspace_id:"foreign"});
  const main = page.get("-timeline");
  const body = main.children[2].children[1];
  assert.match(body.textContent,/无法核对/);
  assert.equal(body.children.length,1);
  body.children[0].trigger("click");
  await page.response(response);
  assert.equal(body.children[0].textContent,"Verified conclusion");
  const all = el => [el.textContent,...el.children.map(all)].join(" ");
  assert.doesNotMatch(all(main),/private|hidden-tool|gds-domain|final/);
  assert.equal(page.calls.length,0);
});
