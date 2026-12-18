"use strict";

// AD-8. The task ledger and chat share recovery reasons and controls.
const executionRecoveryDiagnostics = {
  write_outcome_review: "原结果需要核对，请查看差异。",
  stop_requested: "已登记停止请求，正在等待执行器停止。",
  stopped_outcome_unknown: "原请求可能已发送，结果待核对。",
  chat_context_changed: "原消息的引用或上下文已变化，未发送。请重新核对材料。",
  dispatch_not_sent: "已确认原请求未发送。",
  unsent_cancelled: "已取消未发送的消息。",
  native_cancelled: "原生会话已确认取消。",
  opencode_config_invalid: "未发送。请在主机检查 openai.local.json 的模式和模型配置。",
  opencode_api_invalid: "未发送。请检查本机 API 地址和密钥，未调用订阅。",
  opencode_selection_changed: "模型列表或连接配置已改变。请刷新页面，核对所选模型后重试。",
  opencode_configured_model_unavailable: "所选 API 模型或思考深度不可用。请核对配置后重试。",
  opencode_model_mismatch: "原生会话使用的模型与原任务不一致，已拒绝续接。",
  session_mismatch: "原生会话或目录不属于此任务。",
};

function matchesExecutionAttempt(request, left, right) {
  return left && right && left.workspace_id === request.workspaceId &&
    left.project_id === request.projectId && left.task_id === right.task_id &&
    left.operation_id === right.operation_id && left.run?.generation === right.run?.generation &&
    ["workspace_id", "project_id", "base_revision", "role", "directory", "executor", "session_id"]
      .every(field => left[field] === right[field]);
}

function formatExecutionStopCheckpoint(task, statuses) {
  const saved = task.run?.stop_checkpoint;
  if (!saved) return "";
  return ["最后检查点", "事件 " + saved.cursor, statuses[saved.status] || saved.status,
    saved.gds && gdsCheckpointLabel(saved.gds)].filter(Boolean).join(" · ");
}

function bindExecutionStop(document, api, request, isCurrent, statuses, redraw, notify) {
  const panel = document.createElement("div");
  const confirmation = document.createElement("div");
  const [prompt, checkpoint, feedback] = Array.from({ length: 3 }, () => document.createElement("p"));
  feedback.setAttribute("role", "status");
  feedback.hidden = true;
  const button = textContent => Object.assign(document.createElement("button"),
    { type: "button", className: "quiet", textContent });
  const open = button("停止任务");
  const confirm = button("确认停止");
  const cancel = button("取消");
  confirmation.append(prompt, confirm, cancel);
  panel.append(open, confirmation, checkpoint, feedback);

  let task;
  let selected;
  let rejected;
  let pending = false;
  const sameAttempt = (left, right) => matchesExecutionAttempt(request, left, right);
  const canStop = target => Boolean(api.operation?.role !== "observer" && request.workspaceId && target?.workspace_id === request.workspaceId &&
    target.project_id === request.projectId && typeof target.task_id === "string" &&
    typeof target.operation_id === "string" && Number.isSafeInteger(target.run?.generation) &&
    target.run.generation >= 0 && !target.run.stop_checkpoint && !sameAttempt(target, rejected) &&
    ["queued", "starting", "session_ready", "running"].includes(target.status));

  function message(text = "") {
    feedback.textContent = text;
    feedback.hidden = !text;
  }

  function update(next) {
    if (task && !sameAttempt(next, task)) message();
    task = next;
    const available = canStop(task);
    if (selected && (!available || !sameAttempt(task, selected))) selected = null;
    open.hidden = !available || Boolean(selected);
    confirmation.hidden = !selected;
    open.disabled = confirm.disabled = cancel.disabled = pending;
    checkpoint.textContent = formatExecutionStopCheckpoint(task, statuses);
    checkpoint.hidden = !checkpoint.textContent;
  }

  open.addEventListener("click", () => {
    if (!isCurrent(request) || !canStop(task) || pending) return;
    selected = task;
    prompt.textContent = "停止 " + request.name + " 中此任务的执行代次 " + task.run.generation + "？";
    message();
    update(task);
    confirm.focus();
  });
  cancel.addEventListener("click", () => {
    selected = null;
    update(task);
    open.focus();
  });
  confirm.addEventListener("click", () => stopAttempt(selected));
  async function stopAttempt(target) {
    if (!target || !canStop(task) || !sameAttempt(task, target) || !isCurrent(request) || pending) return;
    pending = true;
    message("正在提交停止请求。");
    update(task);
    try {
      const result = await api("/api/projects/execution/control", {
        ...executionScope(request), task_id: target.task_id, operation_id: target.operation_id,
        generation: target.run.generation, action: "stop",
      });
      if (!isCurrent(request) || !sameAttempt(task, target)) return;
      if (!sameAttempt(result, target) || typeof result.updated_utc !== "string") {
        return message("停止回执与所选执行代次不匹配，请核对此任务的状态。");
      }
      const latest = request.tasks.get(target.task_id);
      if (sameAttempt(latest, target) && latest.status !== "completed" && result.updated_utc >= latest.updated_utc) {
        request.tasks.set(target.task_id, result);
        redraw();
      }
      message(result.run.stop_checkpoint || task.run.stop_checkpoint ? "" : "该任务已不在可停止状态。");
    } catch (error) {
      if (!isCurrent(request) || !sameAttempt(task, target)) return;
      if (error.code === "operation_conflict") {
        rejected = target;
        message("所选执行代次已变化。请重新核对此任务的状态。");
      } else if (error.code === "task_pending") {
        message("原执行仍在运行或无法核对，停止未确认。");
      } else {
        message(error.status ? error.message : "停止回执待核对。请查看此任务的最新状态。");
      }
    } finally {
      pending = false;
      selected = null;
      if (isCurrent(request)) {
        update(task);
        if (notify && feedback.textContent) notify(feedback.textContent);
      }
    }
  }
  return {panel, update, engaged: () => pending || Boolean(selected), available: () => canStop(task),
    stopped: () => Boolean(request.tasks.get(task.task_id)?.run?.stop_checkpoint), stopNow: () => stopAttempt(task)};
}

function resultReviewSummary(summary) {
  if (typeof summary === "string") return summary;
  const parts = [];
  if (Number.isSafeInteger(summary?.bytes)) parts.push(summary.bytes + " 字节");
  if (Number.isSafeInteger(summary?.minimum_bytes)) parts.push("至少 " + summary.minimum_bytes + " 字节");
  if (/^[a-f0-9]{64}$/.test(summary?.sha256)) parts.push("SHA-256 " + summary.sha256);
  return parts.join(" · ") || "未记录";
}

function resultReviewDetails(document, review) {
  const reasons = {
    unverified_directory: "无法核对原任务目录",
    owner_mismatch: "目标与原任务的归属记录不一致",
    target_missing: "缺少已登记的目标",
    unregistered_target: "目标存在但没有原任务登记",
    target_too_large: "目标超过核对大小上限",
    target_changed: "目标内容与登记时不一致",
    session_mismatch: "原会话或工作目录与任务记录不一致",
    opencode_model_mismatch: "原生会话的模型与原任务不一致",
    executor_connection_failed: "暂时无法读取原生会话",
    input_mismatch: "原输入与登记时不一致",
    unsafe_or_unreadable_target: "无法安全读取目标",
    invalid_result: "目标格式无法核对",
    result_validation_failed: "目标无法通过原结果校验",
  };
  const labels = [
    ["核对目标", review.target],
    ["原因", reasons[review.reason] ? reasons[review.reason] + "（" + review.reason + "）" : review.reason],
    ["期望摘要", resultReviewSummary(review.expected)],
    ["观察摘要", resultReviewSummary(review.observed)],
  ];
  return labels.flatMap(([label, detail]) => {
    const term = document.createElement("dt");
    const value = document.createElement("dd");
    term.textContent = label;
    value.className = "source-text";
    value.textContent = detail;
    return [term, value];
  });
}

function canRetryOpenCodeAuth(task) {
  if (task?.executor !== "opencode" || task.run?.dispatch_state !== "not_sent" || task.option_current === false) return false;
  if (task.status === "retryable" && task.gds?.workflow_id === "gds-domain-research")
    return ["opencode_research_login_required", "opencode_research_model_unavailable"].includes(task.diagnostic);
  return task.status === "paused" && ["opencode_chat_login_required", "opencode_chat_model_unavailable"].includes(task.diagnostic);
}

function cancelledUnsentChat(task) {
  return task?.status === "cancelled" && task.diagnostic === "unsent_cancelled" && task.run?.dispatch_state === "not_sent";
}

function canRetryStoppedTask(task) {
  if (task?.replacement?.initial_retry === false) return false;
  return task?.status === "paused" && task.role !== "local01-grill" &&
    task.run?.dispatch_state === "not_sent" && (["dispatch_not_sent", "chat_context_changed", "opencode_api_invalid", "opencode_config_invalid", "opencode_selection_changed", "opencode_configured_model_unavailable"].includes(task.diagnostic) ||
      (task.executor === "opencode" && !!task.session_id && task.diagnostic === "outcome_unknown"));
}

// AD-8: use the same attempt controls in the Studio conversation and in the event ledger.
function appendChatAttempt(document, api, row, state, task, current, redraw, main = false) {
  if (api.operation?.role === "observer" || !Number.isSafeInteger(task.run?.generation) ||
      !["queued", "starting", "session_ready", "running", "stopping", "paused"].includes(task.status) ||
      canRetryOpenCodeAuth(task)) return;
  const request = { workspaceId: state.workspace, projectId: state.project.id, name: state.project.name,
    tasks: new Map([[task.task_id, task]]) };
  row.dataset.taskId = task.task_id;
  if (main && task.status !== "paused") return;
  const stop = bindExecutionStop(document, api, request, current, projectChatStatuses, redraw);
  const recovery = bindExecutionResultRecovery(document, api, request, current, redraw);
  stop.update(task);
  recovery.update(task);
  row.append(stop.panel, recovery.panel);
}

function bindExecutionResultRecovery(document, api, request, isCurrent, redraw) {
  const panel = document.createElement("div");
  const check = document.createElement("button");
  check.type = "button";
  check.className = "quiet";
  check.textContent = "核对原结果";
  const note = document.createElement("p");
  note.setAttribute("role", "status");
  note.hidden = true;
  const difference = document.createElement("dl");
  difference.setAttribute("aria-label", "结果待核对的差异");
  const cancel = Object.assign(document.createElement("button"), {
    type: "button", className: "quiet", textContent: "取消未发送的消息",
  });
  const repeat = Object.assign(document.createElement("button"), {
    type: "button", className: "quiet", textContent: "重新提取机制", hidden: true,
  });
  panel.append(check, note, difference, cancel, repeat);
  let offer;

  let task;
  let pending = false;
  let rejected;
  const sameAttempt = (left, right) => matchesExecutionAttempt(request, left, right) &&
    left.base_revision === right.base_revision && left.executor === right.executor &&
    left.session_id === right.session_id;
  const canReview = target => api.operation?.role !== "observer" && request.workspaceId && target?.workspace_id === request.workspaceId &&
    target.project_id === request.projectId && (target.status === "paused" || canRetryOpenCodeAuth(target)) &&
    Number.isSafeInteger(target.run?.generation) && target.run.generation >= 0 && !sameAttempt(target, rejected) &&
    (canRetryStoppedTask(target) || canRetryOpenCodeAuth(target) ||
      (target.run.dispatch_state === "not_sent" && target.diagnostic === "write_outcome_review" &&
       target.role !== "local01-grill") || (target.run.dispatch_state === "uncertain" &&
      (["outcome_unknown", "stopped_outcome_unknown", "write_outcome_review"].includes(target.diagnostic) ||
       (target.executor === "opencode" &&
        ["executor_contract_unverified", "opencode_native_skill_unverified"].includes(target.diagnostic)))));

  function message(text = "") {
    note.textContent = text;
    note.hidden = !text;
  }

  const canCancel = target => canReview(target) && canRetryStoppedTask(target) &&
    target.role === "project-chat" && target.replacement?.initial_retry === undefined &&
    target.diagnostic !== "outcome_unknown";
  function update(next) {
    if (task && !sameAttempt(next, task)) message();
    task = next;
    if (offer && (!sameAttempt(offer, task) || !canReview(task) || task.diagnostic !== "outcome_unknown")) offer = null;
    repeat.hidden = !offer;
    const retryingMechanics = task.mechanics && (canRetryStoppedTask(task) || canRetryOpenCodeAuth(task));
    const locked = !!((offer || retryingMechanics) && document.getElementById("rule-checks")?.assessmentBusy?.());
    repeat.setAttribute("data-mechanics-submit", offer && !pending ? "true" : "false");
    check.setAttribute("data-mechanics-submit", retryingMechanics && !pending ? "true" : "false");
    repeat.disabled = pending || locked;
    cancel.hidden = !canCancel(task);
    cancel.disabled = pending;
    check.hidden = !canReview(task);
    check.textContent = canRetryStoppedTask(task) || canRetryOpenCodeAuth(task)
      ? (task.diagnostic?.endsWith("_login_required") ? "登录后重试原任务" : "重试原任务") : "核对原结果";
    if (task.diagnostic === "chat_context_changed") check.textContent = "核对并重试原消息";
    check.disabled = pending || (Boolean(retryingMechanics) && locked);
    difference.hidden = !task.write_review;
    difference.replaceChildren(...(task.write_review ? resultReviewDetails(document, task.write_review) : []));
  }

  check.addEventListener("click", () => control(false));
  cancel.addEventListener("click", () => control(true));
  repeat.addEventListener("click", async () => {
    if (!offer || pending || !isCurrent(request) || !canReview(task) || !sameAttempt(offer, task)) return;
    const target = offer;
    const assessment = document.getElementById("rule-checks");
    if (!await assessment.confirmMechanics("重新提取机制",
        "保留原任务，先核对原回执。仍未完成时才使用模型额度重新提取，最多自动修正 5 次，成功后评审设计支柱。",
        "确认提取")) return;
    if (offer!==target || pending || !isCurrent(request) || !canReview(task) || !sameAttempt(target,task)) return;
    offer = null;
    pending = true;
    update(task);
    message("正在核对原回执，若仍未完成将新建提取任务…");
    try {
      const recovered = await document.getElementById("rule-checks").repeatMechanics(target);
      if (isCurrent(request) && sameAttempt(task, target)) {
        rejected = target;
        message(recovered ? "原结果已恢复，没有重新提取。" : "已保留原任务，请查看新的机制提取进度。");
      }
    } catch {
      if (isCurrent(request) && sameAttempt(task, target)) message("未确认新任务，请先刷新并核对当前版本的提取进度。");
    } finally {
      pending = false;
      if (isCurrent(request)) update(task);
    }
  });
  async function control(cancelling) {
    if (!isCurrent(request) || pending || !(cancelling ? canCancel(task) : canReview(task))) return;
    const target = task;
    const retry = !cancelling && (canRetryStoppedTask(target) || canRetryOpenCodeAuth(target));
    const assessment = retry && target.mechanics && document.getElementById("rule-checks");
    if (assessment) {
      if (!await assessment.confirmMechanics("重试机制提取",
          "按原任务重新提取本版机制。提取、自动修正和支柱评审会使用模型额度，原稿不变。","确认提取")) return;
      if (!isCurrent(request) || pending || !sameAttempt(task,target) || !canReview(task)) return;
    }
    pending = true;
    offer = null;
    repeat.hidden = true;
    cancel.disabled = check.disabled = true;
    check.setAttribute("data-mechanics-submit","false");
    message(cancelling ? "正在取消未发送的消息…" : retry ? "正在重试原任务…" : "正在核对原结果…");
    try {
      const send = () => api("/api/projects/execution/control", {
        ...executionScope(request), task_id: target.task_id, operation_id: target.operation_id,
        generation: target.run.generation, action: cancelling ? "cancel_unsent" : retry ? "retry_unsent" : "reconcile",
      });
      const result = await (assessment ? assessment.runMechanics(request,target.mechanics.source_id,send) : send());
      if (!isCurrent(request)) return;
      const latest = request.tasks.get(target.task_id);
      if (!sameAttempt(latest, target)) return;
      const next = retry && { ...target, run: { ...target.run, generation: target.run.generation + 1 } };
      if ((!sameAttempt(result, target) && !sameAttempt(result, next)) || typeof result.updated_utc !== "string") {
        return message("核对回执与所选执行不匹配。");
      }
      if (cancelling && !cancelledUnsentChat(result)) return message("未能确认取消，请核对原消息。");
      const receipt = !["completed", "cancelled"].includes(latest.status) && result.updated_utc >= latest.updated_utc ? result : latest;
      if (receipt !== latest) {
        request.tasks.set(target.task_id, receipt);
        redraw();
      }
      if (receipt === result && result.new_extraction && receipt.status === "paused" &&
          receipt.diagnostic === "outcome_unknown" && receipt.mechanics?.source_id === result.new_extraction.source_id) {
        offer = receipt;
        message("原任务未返回完整结果。可以保留原任务，重新提取一次。");
      } else if (receipt.status === "completed") {
        message("原任务回执已恢复。");
      } else if (retry && ["queued", "starting", "session_ready", "running"].includes(receipt.status)) {
        message("原任务已重新排队。");
      } else if (receipt.status === "cancelled") {
        message("原任务已确认取消。");
      } else if (receipt.status === "unavailable") {
        message("原任务未完成，请查看执行器反馈。");
      } else if (receipt.status === "awaiting_answer") {
        message("已恢复原任务，请继续回答原问题。");
      } else if (canRetryStoppedTask(receipt)) {
        message("已确认原任务未发送，可重试原任务。");
      } else if (receipt.write_review) {
        message();
      } else if (["active", "unknown"].includes(receipt.run.process_state)) {
        message("原执行仍在运行或无法核对，暂未恢复回执。");
      } else {
        message(!retry && !cancelling && receipt.gds?.workflow_id === "gds-domain-research" ?
          missingResearchReply(receipt) : "原结果仍待核对。");
      }
    } catch (error) {
      if (!isCurrent(request) || !sameAttempt(task, target)) return;
      if (error.code === "chat_context_changed") {
        message("原引用或上下文已变化。恢复原件后重试，或取消未发消息后重新选择。");
      } else if (error.code === "operation_conflict") {
        rejected = target;
        message("所选执行已变化。请重新核对任务状态。");
      } else if (error.code === "task_pending") {
        message("原执行仍在运行或无法核对，暂未恢复回执。");
      } else {
        message(error.status ? error.message : "未收到核对回执。请查看此任务的最新状态。");
      }
    } finally {
      pending = false;
      if (isCurrent(request)) update(task);
    }
  }
  return { panel, update, engaged: () => pending };
}

function executionAnswerKey(taskId, operationId, generation) {
  return JSON.stringify([taskId, operationId, generation]);
}

function makeExecutionAnswer(document) {
  const details = document.createElement("details");
  const heading = document.createElement("summary");
  heading.textContent = "执行器原始答复";
  const body = document.createElement("pre");
  body.className = "source-text";
  details.append(heading, body);
  details.hidden = true;

  function update(answer) {
    const text = answer?.text || "";
    if (text && details.hidden && body.textContent === "") details.open = true;
    if (body.textContent !== text) body.textContent = text;
    details.hidden = !text;
  }

  return { details, update, engaged: () => details.open && !details.hidden };
}

// AD-8 / ADR-0035. The main composer never follows the selection in the child inspector.
function composerAttempt(state) {
  const live = task => ["queued","starting","session_ready","running","stopping"].includes(task?.status);
  if (live(state.nativeTask)) return state.nativeTask;
  // Child work has independent controls and never owns the main queue.
  return undefined;
}

function bindComposerStop(document, api, current, active, button, refreshSoon, note) {
  let owner, target, stop, pressed, locked;
  const same = (state, task) => state === owner && matchesExecutionAttempt(
    {workspaceId:state.workspace,projectId:state.project.id}, task, target);
  const remember = () => { pressed = {owner,target,action:button.dataset.action}; };
  button.addEventListener("pointerdown", remember);
  button.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") remember(); });
  button.addEventListener("click", async event => {
    const prior = pressed;
    pressed = null;
    if (prior && (prior.owner !== owner || prior.target !== target || prior.action !== button.dataset.action)) return event.preventDefault();
    if (!target || button.dataset.action !== "stop") return;
    event.preventDefault();
    const state = current(), control = stop;
    if (!state || !active(state) || !same(state,composerAttempt(state)) || locked || button.disabled) return;
    locked = button.disabled = true;
    state.pauseQueue?.();
    await control.stopNow();
    if (control !== stop || !active(state)) return;
    locked = control.stopped();
    if (button.dataset.action === "stop") button.disabled = locked || !control.available();
    refreshSoon(state,0);
  });
  return (state, draft, queued, disabled) => {
    let task = composerAttempt(state);
    if (!Number.isSafeInteger(task?.run?.generation) || api.operation?.role === "observer") task = null;
    if (!task || !same(state,task)) {
      owner = state; target = task; stop = null; locked = false;
      if (task) {
        const request = {workspaceId:state.workspace,projectId:state.project.id,name:state.project.name,
          tasks:new Map([[task.task_id,task]])};
        const valid = () => active(state) && target === task && same(state,composerAttempt(state));
        stop = bindExecutionStop(document,api,request,valid,projectChatStatuses,()=>refreshSoon(state,0),note);
      }
    }
    stop?.update(task);
    const stopping = stop && !draft, label = stopping ? "停止生成" : "发送";
    button.disabled = stopping ? locked || !stop.available() : !queued && disabled;
    button.dataset.action = stopping ? "stop" : "send";
    button.setAttribute("aria-label",label);
    button.title = queued ? "发送（加入队列）" : label;
    if (button.textContent !== label) button.textContent = label;
  };
}
