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
