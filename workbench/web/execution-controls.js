"use strict";

function matchesExecutionAttempt(request, left, right) {
  return left && right && left.workspace_id === request.workspaceId &&
    left.project_id === request.projectId && left.task_id === right.task_id &&
    left.operation_id === right.operation_id && left.run?.generation === right.run?.generation;
}

function formatExecutionStopCheckpoint(task, statuses) {
  const saved = task.run?.stop_checkpoint;
  if (!saved) return "";
  return ["最后检查点", "事件 " + saved.cursor, statuses[saved.status] || saved.status,
    saved.gds && gdsCheckpointLabel(saved.gds)].filter(Boolean).join(" · ");
}

function bindExecutionStop(document, api, request, isCurrent, statuses, redraw) {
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
  const canStop = target => Boolean(request.workspaceId && target?.workspace_id === request.workspaceId &&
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
  confirm.addEventListener("click", async () => {
    const target = selected;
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
      if (sameAttempt(latest, target) && result.updated_utc >= latest.updated_utc) {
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
      if (isCurrent(request)) update(task);
    }
  });
  return { panel, update, engaged: () => pending || Boolean(selected) };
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
  return task?.executor === "opencode" && task.status === "paused" && task.run?.dispatch_state === "not_sent" &&
    ["opencode_chat_login_required", "opencode_chat_model_unavailable"].includes(task.diagnostic);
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
  panel.append(check, note, difference);

  let task;
  let pending = false;
  let rejected;
  const sameAttempt = (left, right) => matchesExecutionAttempt(request, left, right) &&
    left.base_revision === right.base_revision && left.executor === right.executor &&
    left.session_id === right.session_id;
  const canReview = target => request.workspaceId && target?.workspace_id === request.workspaceId &&
    target.project_id === request.projectId && target.status === "paused" &&
    Number.isSafeInteger(target.run?.generation) && target.run.generation >= 0 && !sameAttempt(target, rejected) &&
    (canRetryOpenCodeAuth(target) || (target.run.dispatch_state === "uncertain" &&
      ["outcome_unknown", "stopped_outcome_unknown", "write_outcome_review"].includes(target.diagnostic)));

  function message(text = "") {
    note.textContent = text;
    note.hidden = !text;
  }

  function update(next) {
    if (task && !sameAttempt(next, task)) message();
    task = next;
    check.hidden = !canReview(task);
    check.textContent = canRetryOpenCodeAuth(task)
      ? (task.diagnostic === "opencode_chat_login_required" ? "登录后重试原任务" : "重试原任务") : "核对原结果";
    check.disabled = pending;
    difference.hidden = !task.write_review;
    difference.replaceChildren(...(task.write_review ? resultReviewDetails(document, task.write_review) : []));
  }

  check.addEventListener("click", async () => {
    if (!isCurrent(request) || pending || !canReview(task)) return;
    const target = task;
    const authRetry = canRetryOpenCodeAuth(target);
    pending = true;
    check.disabled = true;
    message(authRetry ? "正在重试原任务…" : "正在核对原结果…");
    try {
      const result = await api("/api/projects/execution/control", {
        ...executionScope(request), task_id: target.task_id, operation_id: target.operation_id,
        generation: target.run.generation, action: "recover",
      });
      if (!isCurrent(request)) return;
      const latest = request.tasks.get(target.task_id);
      if (!sameAttempt(latest, target)) return;
      const next = authRetry && { ...target, run: { ...target.run, generation: target.run.generation + 1 } };
      if ((!sameAttempt(result, target) && !sameAttempt(result, next)) || typeof result.updated_utc !== "string") {
        return message("核对回执与所选执行不匹配。");
      }
      const receipt = result.updated_utc >= latest.updated_utc ? result : latest;
      if (receipt !== latest) {
        request.tasks.set(target.task_id, receipt);
        redraw();
      }
      if (receipt.status === "completed") {
        message("原任务回执已恢复。");
      } else if (authRetry && ["queued", "starting", "session_ready", "running"].includes(receipt.status)) {
        message("原任务已重新排队。");
      } else if (receipt.write_review) {
        message();
      } else if (["active", "unknown"].includes(receipt.run.process_state)) {
        message("原执行仍在运行或无法核对，暂未恢复回执。");
      } else {
        message("原结果仍待核对。");
      }
    } catch (error) {
      if (!isCurrent(request) || !sameAttempt(task, target)) return;
      if (error.code === "operation_conflict") {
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
  });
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
