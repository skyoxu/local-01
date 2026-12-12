"use strict";

function bindInterviewRecovery(document, change, snapshot) {
  const el = id => document.getElementById(id);
  const panel = el("interview-recovery");
  const original = el("interview-original-attempt");
  const reason = el("interview-attempt-reason");
  const retry = el("interview-retry-dispatch");
  const close = el("interview-close-attempt");
  const diagnostics = {
    interview_not_dispatched: "已核对，尚未派工",
    outcome_unknown: "原尝试结果未知，等你核对",
    interview_superseded: "原问题证据已变化，尚未派工",
    interview_evidence_failed: "原问题证据无法核对",
    executor_contract_unverified: "执行结果未通过质证",
    codex_scope_unverified: "Codex 执行范围未经验证",
    session_mismatch: "原生会话与原任务不符",
    codex_native_skill_unverified: "Codex 技能未通过验证",
    opencode_native_skill_unverified: "OpenCode 技能未通过验证",
  };
  let shownTask = "";
  let shownGeneration;

  function canRetry(task) {
    return task?.retry_allowed === true && Number.isSafeInteger(task.generation);
  }

  function draw(session, pending, currentSource) {
    const task = session?.in_flight;
    const taskId = task?.task_id || "";
    if (taskId !== shownTask) reason.value = "";
    shownTask = taskId;
    shownGeneration = task?.generation;
    panel.hidden = !taskId;
    if (!taskId) return;
    const paused = task.status === "paused";
    const detail = Object.hasOwn(diagnostics, task.diagnostic) ? diagnostics[task.diagnostic] : task.diagnostic;
    const state = paused ? ["已暂停", detail].filter(Boolean).join(" · ") : task.status;
    original.textContent = "原派工 " + taskId + " · " + state;
    retry.hidden = !canRetry(task);
    retry.disabled = pending || !currentSource || session.status !== "active";
    close.hidden = !paused;
    reason.disabled = pending;
    el("interview-close-attempt-button").disabled = pending;
  }

  retry.addEventListener("click", () => {
    const state = snapshot();
    const session = state?.interview;
    const task = session?.in_flight;
    if (retry.disabled || !state?.current_source || session?.status !== "active" ||
        task?.task_id !== shownTask || task.generation !== shownGeneration || !canRetry(task)) return;
    return change("retry_dispatch", { interview_id: session.id, task_id: task.task_id, generation: task.generation });
  });
  close.addEventListener("submit", event => {
    event.preventDefault();
    const session = snapshot()?.interview;
    if (session?.in_flight && reason.value.trim()) void change("close_attempt", {
      interview_id: session.id, task_id: session.in_flight.task_id, reason: reason.value,
    });
  });
  return { draw };
}
