"use strict";

function bindProjectChatActivities(document, api, active, getScope, refresh) {
  let catalogVersion = 0;
  document.addEventListener?.("local01-artifacts", () => { catalogVersion++; });
  function card(state, kind, task) {
    const label = kind === "research" ? "公开领域研究" : "设计流程";
    const row = projectChatMessage(document, label, "", "status");
    row.className += " project-chat-activity";
    row.dataset.taskId = task.task_id;
    row.id = "project-chat-activity-" + task.task_id;
    row.tabIndex = -1;
    const status = row.children[1];
    const step = document.createElement("div");
    const stream = document.createElement("p");
    stream.className = "project-chat-content";
    const resultPanel = document.createElement("details");
    const resultLabel = document.createElement("summary");
    resultLabel.textContent = kind === "research" ? "查看研究报告与来源" : "查看设计结果";
    const result = document.createElement("div");
    resultPanel.append(resultLabel, result);
    const feedback = document.createElement("p");
    feedback.setAttribute("role", "status");
    const request = { workspaceId: state.workspace, projectId: state.project.id, name: state.project.name,
      tasks: new Map() };
    const current = () => active(state) && state.rightOpen && state.childrenOpen &&
      projectChatSkillTurn(state)?.activity?.task_id === task.task_id;
    const redraw = () => refresh(state);
    const stop = bindExecutionStop(document, api, request, current, projectChatStatuses, redraw);
    const recovery = bindExecutionResultRecovery(document, api, request, current, redraw);
    const login = bindOpenCodeResearchLogin(document, api, current, () => getScope(state),
      message => { feedback.textContent = message; });
    row.append(step, resultPanel, stop.panel, recovery.panel, feedback, login.button, stream);

    let shown, checkpointKey, renderedReport, reading = false;
    function refreshCard(next, autoReveal) {
      if (autoReveal && next.status === "completed" && shown?.status !== "completed") resultPanel.open = true;
      shown = next;
      request.tasks.set(next.task_id, next);
      row.dataset.status = next.status;
      const diagnostic = projectChatDiagnostics[next.diagnostic] || next.diagnostic;
      const searchScope = kind === "research" && next.executor === "opencode" && next.status === "awaiting_answer" ?
        "TinyFish 搜索只使用公开主题和步骤关键词，项目文件与对话历史不会发给搜索服务。" : "";
      status.textContent = [projectChatStatuses[next.status] || next.status, next.gds.workflow_id, diagnostic, searchScope,
        next.option_current === false ? "这项结果属于较早的项目决定或修订。" : ""].filter(Boolean).join(" · ");
      login.update(next);
      stream.textContent = next.status === "running" ? next.question_preview || "" : "";
      stream.hidden = !stream.textContent;
      const checkpoint = next.gds.checkpoint;
      const same = JSON.stringify([next.operation_id, next.run?.generation, checkpoint, next.status, next.gds.stage_draft,
        next.gds.stage_review, next.gds.pending_reply, next.gds.blocker_message, next.option_current, next.diagnostic]);
      if (same !== checkpointKey) {
        checkpointKey = same;
        step.replaceChildren(...gdsCheckpointInfo(document, next));
        feedback.textContent = "";
      }
      resultPanel.hidden = next.status !== "completed";
      if (resultPanel.open) readResult();
      stop.update(next);
      recovery.update(next);
    }

    async function readResult() {
      const target = shown;
      const key = target.operation_id + "/" + catalogVersion;
      if (!current() || target.status !== "completed" || reading || renderedReport === key) return;
      result.replaceChildren();
      reading = true;
      try {
        const response = await api("/api/projects/execution/parent-result", { ...getScope(state), task_id: target.task_id });
        if (!current() || shown.operation_id + "/" + catalogVersion !== key) return;
        if (response.project_id !== request.projectId || response.task_id !== target.task_id || response.status !== "completed") {
          throw new Error("结果与对话任务不匹配。");
        }
        const owner = { workspace_id: request.workspaceId, project_id: request.projectId, task_id: target.task_id };
        result.replaceChildren(...executionResultRows(document, response, owner, true));
        renderedReport = key;
      } catch (error) {
        if (current()) feedback.textContent = error.message;
      } finally {
        reading = false;
      }
    }
    resultPanel.addEventListener("toggle", () => {
      if (resultPanel.open) readResult(); else renderedReport = undefined;
    });
    return { row, update: refreshCard };
  }

  return (state, kind, task, autoReveal) => {
    if (task.workspace_id !== state.workspace || task.project_id !== state.project.id ||
        !task.gds || !task.task_id) return null;
    let activity = state.activities.get(task.task_id);
    if (!activity) {
      activity = card(state, kind, task);
      state.activities.set(task.task_id, activity);
    }
    activity.update(task, autoReveal);
    return activity.row;
  };
}

function projectChildEntries(state) {
  const entries = state.turns.filter(turn => turn.kind === "design" || turn.kind === "research").map(turn => ({
    operation_id: turn.operation_id, kind: turn.kind, sequence: turn.sequence,
    title: turn.text || turn.attachment?.filename || "",
  }));
  const ordered = [...new Map([...entries, ...state.skills].map(skill => [skill.operation_id, skill])).values()]
    .sort((left, right) => right.sequence - left.sequence);
  if (state.externalActivity) {
    const task = state.externalActivity.activity;
    ordered.push({ external: task, kind: state.externalActivity.kind, title: "已保存的任务" });
  }
  return ordered;
}

// AD-8, ADR-0035. Keep the confirmation node alive through preview changes. Never reuse it for another attempt.
function childAttemptRow(document, api, state, turn, task, label, active, scope, refresh, discussion) {
  const slot = discussion ? "discussionControl" : "routingControl";
  const owner = projectChildId(turn);
  const request = {workspaceId:state.workspace, projectId:state.project.id};
  const key = JSON.stringify([owner, state.childSelection, task.base_revision, task.role, task.directory,
    task.executor, task.task_id, task.operation_id, task.run?.generation,
    task.status, task.diagnostic, task.run?.dispatch_state, task.run?.stop_checkpoint, task.write_review, task.session_id]);
  const current = () => {
    const chosen = projectChatSkillTurn(state);
    const item = discussion ? chosen?.discussion?.at(-1) : chosen;
    return active(state) && state.childrenOpen && state.rightOpen && projectChildId(chosen) === owner &&
      state[slot]?.key === key && task.status === item?.task?.status &&
      matchesExecutionAttempt(request, item.task, task);
  };
  if (state[slot]?.key === key && current()) return state[slot].row;
  const status = projectChatStatuses[task.status] || task.status;
  const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
  const next = canRetryStoppedTask(task) ? "可重试原任务或取消未发消息。" :
    task.status === "paused" ? "请先核对原回执，再继续。" :
    task.status === "cancelled" ? "可在原会话继续。" : "";
  const row = projectChatMessage(document, label, [status, diagnostic, next].filter(Boolean).join(" · "), "status");
  state[slot] = state.childrenOpen && state.rightOpen ? {key, row} : undefined;
  if (current()) {
    const redraw = () => { if (active(state)) refresh(state); };
    addProjectChatGPTActions(document, api, row, task, scope(state), current, redraw);
    appendChatAttempt(document, api, row, state, task, current, redraw);
  }
  return row;
}

function projectChildLabel(kind) {
  return kind === "research" ? "公开研究" : "设计流程";
}

function projectChildCheckpoint(turn) {
  const task = turn?.activity;
  if (!canAnswerGDSCheckpoint(task)) return null;
  const id = task.gds.checkpoint.id;
  return { task, id, key: [task.task_id, id, task.operation_id, task.run?.generation].join(".") };
}
