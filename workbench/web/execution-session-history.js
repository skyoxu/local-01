"use strict";

function makeExecutionSessionHistory(document, api, request, isCurrent) {
  const panel = document.createElement("div");
  const state = document.createElement("p");
  const origin = document.createElement("p");
  const checkpoint = document.createElement("p");
  const replace = document.createElement("button");
  replace.type = "button";
  replace.className = "quiet";
  replace.textContent = "用本项目记忆继续";
  replace.hidden = true;
  const feedback = document.createElement("p");
  feedback.setAttribute("role", "status");
  panel.hidden = true;
  panel.append(state, origin, checkpoint, replace, feedback);
  let latest;
  let pending = false;
  let acknowledged;
  let retry;

  function replacementInput(task) {
    if (!request || !task || task.project_id !== request.projectId || task.workspace_id !== request.workspaceId) return;
    const gap = task.history_gap;
    const proof = gap || task.replacement;
    const reasons = { codex: "codex_history_missing", opencode: "opencode_history_missing" };
    if (!proof?.original_task_id || !proof.operation_id || !proof.original_session_id ||
        proof.reason !== reasons[task.executor]) return;
    const original = { task_id: proof.original_task_id, operation_id: proof.operation_id,
      session_id: proof.original_session_id };
    if (gap && !gap.replacement_task_id && task.status === "missing_session" &&
        task.task_id === original.task_id && task.operation_id === original.operation_id &&
        task.session_id === original.session_id) return original;
    if (!gap && proof.reopenable === true && task.operation_id && task.run?.dispatch_state === "not_sent" &&
        Number.isSafeInteger(task.run.generation) && task.run.generation >= 0) {
      return { ...original, previous_replacement_id: task.operation_id, generation: task.run.generation };
    }
  }

  function retryKey(input) {
    const exact = [request.workspaceId, request.projectId, input.task_id, input.operation_id];
    if (input.previous_replacement_id) exact.push(input.previous_replacement_id, input.generation);
    return "local01.replaceSession." + JSON.stringify(exact) + (api.cacheScope || "");
  }

  function clearRetry(key) {
    if (retry?.key === key) retry = undefined;
    try { sessionStorage.removeItem(key); } catch {}
  }

  function sameSelection(key) {
    const input = replacementInput(latest);
    return input && retryKey(input) === key;
  }

  replace.addEventListener("click", async () => {
    const input = replacementInput(latest);
    if (pending || acknowledged || !input || !isCurrent(request)) return;
    const key = retryKey(input);
    const selectedTaskId = latest.task_id;
    pending = true;
    replace.disabled = true;
    feedback.textContent = "";
    try {
      let replacement_id = retry?.key === key ? retry.id : undefined;
      try {
        replacement_id ||= sessionStorage.getItem(key);
      } catch {
        // The service still enforces one replacement for each observed attempt.
      }
      replacement_id ||= crypto.randomUUID();
      retry = { key, id: replacement_id };
      try { sessionStorage.setItem(key, replacement_id); } catch {}
      const receipt = await api("/api/projects/execution/replace-session", {
        ...executionScope(request), ...input, replacement_id,
      });
      checkedExecutionScope(request, receipt);
      const origin = receipt.replacement;
      if (receipt.operation_id !== replacement_id || !receipt.task_id || typeof receipt.task_id !== "string" ||
          receipt.task_id === input.task_id || receipt.task_id === selectedTaskId ||
          origin?.original_task_id !== input.task_id || origin.original_session_id !== input.session_id ||
          origin.operation_id !== input.operation_id) throw new Error("替代任务回执与原任务不匹配。");
      clearRetry(key);
      if (sameSelection(key)) {
        acknowledged = receipt.task_id;
        if (isCurrent(request)) feedback.textContent = "替代任务已登记：" + acknowledged;
      }
    } catch (error) {
      if (isCurrent(request) && sameSelection(key)) {
        feedback.textContent = error.status >= 400 && error.status < 500
          ? error.message : "替代回执待核对。可用同一请求再次核对。";
      }
    } finally {
      pending = false;
      if (isCurrent(request)) update(latest);
    }
  });

  function update(task) {
    latest = task;
    const gap = task.history_gap;
    const input = replacementInput(task);
    if (retry && (!input || retry.key !== retryKey(input))) {
      clearRetry(retry.key);
      feedback.textContent = "";
    }
    replace.hidden = !input || Boolean(acknowledged);
    replace.textContent = input?.previous_replacement_id ? "已确认未派工，重新打开替代任务" : "用本项目记忆继续";
    replace.disabled = pending;
    const previous = task.replacement;
    const proof = gap || previous;
    panel.hidden = !proof;
    const executor = {
      codex_history_missing: "Codex",
      opencode_history_missing: "OpenCode",
    }[proof?.reason];
    const saved = proof?.last_checkpoint;
    const label = proof && (gap ? executor + " 已确认原生历史不可读。" : "继续使用本项目记忆 v" + previous.memory_revision + "。");
    state.textContent = [label, gap?.replacement_task_id && "替代任务 " + gap.replacement_task_id].filter(Boolean).join(" ");
    origin.textContent = proof ? ["原任务 " + proof.original_task_id, "原操作 " + proof.original_operation_id,
      "原会话 " + proof.original_session_id, "基础修订 v" + proof.base_revision].join(" · ") : "";
    checkpoint.textContent = saved ? ["保存的检查点", "游标 " + saved.cursor,
      saved.gds && "步骤 " + saved.gds.step, saved.result_id && "原结果 " + saved.result_id].filter(Boolean).join(" · ") : "";
  }

  return { panel, update };
}

function verifiedGap(task) {
  return task?.status === "missing_session" && Boolean(task.history_gap) && !task.history_gap.replacement_task_id;
}

async function replaceProjectChatHistory(api, scope, workspaceId, task) {
  const { task_id, operation_id, session_id } = task;
  const key = ["local01.chat.replace", workspaceId, scope.project_id, task_id, operation_id].join(".") + (api.cacheScope || "");
  const replacement_id = sessionStorage.getItem(key) || crypto.randomUUID();
  sessionStorage.setItem(key, replacement_id);
  const receipt = await api("/api/projects/execution/replace-session", {
    ...scope, task_id, operation_id, session_id, replacement_id,
  });
  if (receipt.workspace_id !== workspaceId || receipt.project_id !== scope.project_id ||
      receipt.operation_id !== replacement_id || receipt.replacement?.original_task_id !== task_id ||
      receipt.replacement?.operation_id !== operation_id ||
      receipt.replacement?.original_session_id !== session_id) {
    throw new Error("替代会话收据与原任务不匹配。");
  }
  sessionStorage.removeItem(key);
}

// ADR-0031 / ADR-0035. Only the active tab may advance a queue it explicitly started.
// A restored queue contains text, never an executable request or a saved credential.
function bindComposerQueue({document, api, active, current, input, form, get, setNote, drawStop}) {
  const panel = get("-queue"), list = get("-queue-list"), status = get("-queue-status");
  const toggle = get("-queue-pause"), send = get("-send");
  let owner, last, disabled;
  const live = state => active(state) && api.operation?.role !== "observer" && !state.record?.halted;
  const waiting = state => Boolean(composerAttempt(state) || state.request || state.inFlight || state.mainSending || state.record?.dispatch);
  const extra = state => state.attachment || state.attachmentReading || state.referenceChoice || state.pins.get(state.mode)?.length;
  const key = state => "local01.queue." + JSON.stringify([api.cacheScope,state.workspace,state.project.id,
    state.threadId === undefined ? "" : state.threadId]);
  const remember = (state, items) => {
    const q = state.outbox;
    try {
      if (items.length) sessionStorage.setItem(q.key, JSON.stringify(items));
      else sessionStorage.removeItem(q.key);
      q.items = items;
      return true;
    } catch {
      q.paused = true;
      setNote("暂时无法保存队列，已暂停。请保留原文后检查浏览器存储空间。");
      return false;
    }
  };
  function attach(state) {
    const address = key(state);
    if (!state.outbox) {
      let rows;
      try { rows = JSON.parse(sessionStorage.getItem(address)); } catch { /* Ignore invalid local text. */ }
      const items = Array.isArray(rows) && rows.every(row => typeof row?.text === "string" &&
        ["chat","design","research"].includes(row.mode)) ? rows : [];
      state.outbox = {key:address,items,paused:items.length>0};
      state.pauseQueue = rejected => {
        const q = state.outbox;
        if (rejected && rejected === state.clearedRequest && (state.mode !== "chat" || input.value)) {
          remember(state,[{mode:"chat",text:rejected.text,model:rejected._model},...q.items]);
        }
        if (q.items.length) { q.paused = true; draw(state); }
      };
    }
    const q = state.outbox;
    if (q.key !== address) {
      const old = q.key;
      q.key = address;
      if (q.items.length && remember(state,q.items)) sessionStorage.removeItem(old);
    }
    return q;
  }
  function change(state, item, action) {
    if (!live(state)) return;
    const q = state.outbox, rows = q.items.filter(entry=>entry!==item);
    if (rows.length === q.items.length) return;
    if (action === "first") rows.unshift(item);
    if (action === "edit" && (input.value || extra(state) || (item.slot || item.mode) !== state.mode)) {
      return setNote("请先保留当前草稿，并切回这条消息的模式。");
    }
    if (!remember(state,rows)) return;
    if (action === "edit") {
      q.paused = true;
      input.value = item.text;
      input.dispatchEvent(new Event("input",{bubbles:true}));
      input.focus();
    }
    draw(state);
  }
  function enqueue(state) {
    if (!live(state) || !input.value.trim()) return;
    if (extra(state)) return setNote("队列只收文字。附件和引用已保留，请等当前回复结束后单独发送。");
    if (new TextEncoder().encode(input.value).length > 8192) return setNote("消息不能超过 8 KiB。");
    const q = attach(state);
    const item = {text:input.value, mode:"chat", slot:state.mode, model:api.modelChoice?.(state.project.id)};
    if (!q.items.length) {
      const task = composerAttempt(state);
      q.attempt = state.request ? null : task;
      q.after = state.request?.operation_id || task?.operation_id;
      q.paused = task?.status === "stopping" || state.check || !q.after && !state.mainSending && !state.record?.dispatch;
    }
    if (!remember(state,[...q.items,item])) return;
    input.value = "";
    state.drafts.delete(state.mode);
    state.earlyInput?.delete(state.mode);
    state.mainEdit = null;
    state.saveDraft(state);
    input.focus({preventScroll:true});
    draw(state);
  }
  const shouldQueue = state => waiting(state) && !canAskProgress(document,state,input) &&
    (state.mode === "chat" || !/^(?:x|exit|退出|暂停)$/i.test(input.value.trim()));
  function updateButton(state) {
    const draft = Boolean(input.value.trim());
    drawStop(state, draft, draft && live(state) && shouldQueue(state), disabled);
  }
  function intercept(state) {
    if (state.outbox?.sending || !shouldQueue(state)) return false;
    enqueue(state);
    return true;
  }
  input.addEventListener("keydown", event => {
    const state = current();
    if (event.key !== "Enter" || event.defaultPrevented || event.isComposing || event.repeat ||
        event.keyCode === 229 || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey ||
        !state || !shouldQueue(state)) return;
    event.preventDefault();
    enqueue(state);
  });
  toggle.addEventListener("click", () => {
    const state = current(), q = state?.outbox;
    if (!q?.items.length || !live(state)) return;
    q.paused = !q.paused;
    if (!q.paused) {
      q.attempt = state.request ? null : composerAttempt(state);
      q.after = state.request?.operation_id || q.attempt?.operation_id;
    }
    draw(state);
  });
  function advance(state) {
    const q = state.outbox;
    if (!live(state) || !state.loaded || q.paused || q.sending || !q.items.length || waiting(state) ||
        state.record?.dispatch || state.record?.restricted || state.forking || state.replacing ||
        state.busy && !state.busy.background || send.disabled || state.mode !== (q.items[0].slot || "chat") ||
        q.items[0].mode !== "chat" || extra(state)) return;
    if (q.after && (state.nativeTask?.operation_id !== q.after || state.nativeTask.status !== "completed" ||
        q.attempt && (q.attempt.task_id !== state.nativeTask.task_id ||
          q.attempt.run?.generation !== state.nativeTask.run?.generation))) {
      state.pauseQueue();
      return;
    }
    const item = q.items[0], draft = input.value;
    if (!remember(state,q.items.slice(1))) return;
    q.sending = true;
    try {
      input.value = item.text;
      state.saveDraft(state);
      state.queuedModel = item.model;
      try { form.requestSubmit(); } finally { delete state.queuedModel; }
      const request = state.request;
      if (request) {
        q.after = request.operation_id;
        q.attempt = null;
      } else {
        q.paused = true;
        if (input.value === item.text && draft) {
          remember(state,[item,...q.items]);
          input.value = "";
        }
      }
      if (draft && !input.value) {
        input.value = draft;
        state.saveDraft(state);
      }
    } finally {
      q.sending = false;
      draw(state);
    }
  }
  function draw(state, blocked = disabled) {
    if (!active(state)) return;
    disabled = blocked;
    updateButton(state);
    const busy = waiting(state);
    if (!state.loaded && !state.outbox && !state.request) { panel.hidden = true; return; }
    const q = attach(state);
    const first = q.items[0];
    if (first && state.record?.dispatch && live(state)) void releaseChildForChat(state,api,active,draw);
    if (first && q.after && !q.attempt && state.nativeTask?.operation_id === q.after) q.attempt = state.nativeTask;
    if (first && (state.check || state.record?.halted || state.record?.restricted ||
        ["paused","unavailable","cancelled","missing_session","retryable","invalid_result"].includes(state.nativeTask?.status))) q.paused = true;
    const manual = first && first.mode !== "chat";
    panel.hidden = !first || api.operation?.role === "observer";
    if (panel.hidden) { owner = null; if (list.children.length) list.replaceChildren(); return; }
    const hint = manual ? "请取回并核对当前步骤" : state.mode !== (first.slot || "chat") ? "返回原输入框后继续" :
      q.paused ? "已暂停" : extra(state) ? "等待处理附件或引用" : "依次发送";
    const signature = JSON.stringify([q.items,q.paused,hint]);
    if (owner !== state || last !== signature) {
      owner = state;
      last = signature;
      status.textContent = "待发送 " + q.items.length + " · " + hint;
      toggle.textContent = q.paused ? "继续队列" : "暂停队列";
      toggle.hidden = manual;
      list.replaceChildren(...q.items.map((item,i)=>{
        const row = document.createElement("li"), text = document.createElement("span");
        const mode = {chat:"",design:"GDD · ",research:"公开研究 · "}[item.mode];
        text.textContent = (i+1) + ". " + mode + item.text;
        text.title = item.text;
        row.append(text);
        for (const [action,label] of [["first","插队"],["edit","取回"],["remove","移除"]]) {
          if (!i && action === "first") continue;
          const button = document.createElement("button");
          button.type = "button";
          button.textContent = label;
          button.title = action === "first" ? "移到队首，当前回复完成后优先发送" : label;
          button.addEventListener("click",()=>change(state,item,action));
          row.append(button);
        }
        return row;
      }));
    }
    if (!q.paused && !busy && !manual && !q.sending) Promise.resolve().then(()=>advance(state));
  }
  return {draw,intercept,updateButton};
}

// ADR-0041. A lost child response cannot hold the main outbox forever. Fence only
// an unregistered attempt against its exact saved view. Never resend the child.
async function releaseChildForChat(state, api, active, draw) {
  const record = state.record, entry = record?.dispatch;
  const operation = entry?.pending || entry?.request;
  const guard = operation?.view_guard;
  if (!guard || entry.inFlight || entry.interviewEntry || entry.checking || record.halted ||
      record.revision !== guard.revision || record.saving || !state.outbox?.items.length || state.outbox.paused) return;
  entry.checking = true;
  try {
    const address = record.address;
    const settle_child = operation.operationId || operation.operation_id;
    const reply = await api("/api/projects/chat/view", {...address,revision:guard.revision,
      view:JSON.parse(record.last),settle_child});
    if (!active(state) || state.record !== record || record.dispatch !== entry || entry.inFlight ||
        (entry.pending || entry.request) !== operation || reply.settled !== settle_child ||
        reply.workspace_id !== state.workspace || reply.revision !== guard.revision+1 ||
        Object.keys(address).some(k=>reply[k]!==address[k])) return;
    record.revision = reply.revision;
    delete record.dispatch;
    if (entry.pending) sessionStorage.removeItem(entry.pending.storageKey);
    entry.pending = entry.request = null;
    entry.note = "原操作未登记，子会话草稿已保留。";
    state.saveDraft(state);
    draw(state);
  } catch { /* A registered operation is reconciled only by normal history. */ }
  finally { delete entry.checking; }
}

// AD-3 / AD-8. A result fork owns a frozen report, never the source child or its controls.
function insertBranchResults(document, state, rows, branches) {
  const owner = {workspace_id:state.workspace, project_id:state.project.id};
  for (const item of state.branch.results) {
    const next = state.turns.find(turn => turn.sequence > item.after_sequence);
    if (state.before && next === state.turns[0]) continue;
    const index = next ? rows.findIndex(row => row.dataset.operationId === next.operation_id) : -1;
    const row = projectChatMessage(document, "分支起点 · 结果快照", "", "assistant");
    row.dataset.branchResult = item.result_id;
    const parts = executionResultRows(document, item, {...owner, task_id:item.task_id}, true);
    row.children[1].replaceChildren(...parts);
    branches.actions(state, {task:{}, reply:parts.map(part => part.textContent).join("\n\n")}, row);
    rows.splice(index < 0 ? rows.length : index, 0, row);
  }
}
