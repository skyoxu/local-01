"use strict";

const executionEventsRoute = "/api/projects/execution/events";

function executionScope(request) {
  return { name: request.name, project_id: request.projectId };
}

function checkedExecutionScope(request, data) {
  if (data.project_id !== request.projectId || typeof data.workspace_id !== "string" ||
      (request.workspaceId && data.workspace_id !== request.workspaceId)) {
    throw new Error("任务历史与当前工作区或项目不匹配。");
  }
}

function checkedExecutionEntries(request, data, entries, after = null) {
  checkedExecutionScope(request, data);
  if (!Number.isSafeInteger(data.cursor) || data.cursor < (after ?? 0) || !Array.isArray(entries)) {
    throw new Error("无法核对任务事件游标。");
  }
  const seen = new Set();
  let prior = after;
  for (const { cursor, task } of entries) {
    if (!Number.isSafeInteger(cursor) || cursor <= 0 || cursor > data.cursor ||
        seen.has(cursor) || (prior !== null && cursor <= prior) ||
        task?.project_id !== data.project_id || task.workspace_id !== data.workspace_id) {
      throw new Error("无法核对任务历史记录。");
    }
    seen.add(cursor);
    if (after !== null) prior = cursor;
  }
  if (after !== null && prior !== data.cursor) throw new Error("任务历史页的末尾游标不匹配。");
}

function verifyDelegatedTask(request, result, workspaceId, taskId, workflowId) {
  checkedExecutionScope(request, result);
  const task = result.task;
  if (result.workspace_id !== workspaceId || task?.workspace_id !== workspaceId ||
      task.project_id !== request.projectId || task.task_id !== taskId ||
      task.role !== "design-child" || task.gds?.workflow_id !== workflowId) {
    throw new Error("设计子任务与当前对话的委派收据不匹配。");
  }
  return task;
}

function rememberExecutionCursor(request, firstCursor = null) {
  const key = "local01.executionCursor." + request.workspaceId + "." + request.projectId + (request.cacheScope || "");
  try {
    if (firstCursor !== null) {
      const raw = localStorage.getItem(key);
      const saved = Number(raw);
      if (raw !== null && Number.isSafeInteger(saved) && saved >= 0 && saved <= firstCursor) {
        return saved;
      }
      request.cursor = firstCursor;
    }
    localStorage.setItem(key, String(request.cursor));
  } catch {
    // The verified service snapshot is enough when browser storage is disabled.
  }
  return firstCursor;
}

function mergeExecutionTasks(request, entries) {
  for (const { cursor, task } of entries) {
    const previous = request.tasks.get(task.task_id);
    if ((request.taskCursors.get(task.task_id) ?? 0) >= cursor || previous?.updated_utc > task.updated_utc ||
        (previous?.mechanics?.disposition_count ?? 0) > (task.mechanics?.disposition_count ?? 0) ||
        (previous?.pillars?.disposition_count ?? 0) > (task.pillars?.disposition_count ?? 0)) continue;
    request.taskCursors.set(task.task_id, cursor);
    request.tasks.set(task.task_id, task);
  }
}

async function loadExecutionSnapshot(api, request, isCurrent, older = false) {
  const path = older ? { before: request.before } : {};
  const data = await api(executionEventsRoute, { ...executionScope(request), ...path });
  if (!isCurrent(request)) return null;
  checkedExecutionEntries(request, data, data.tasks);
  if (data.before !== null && (!Number.isSafeInteger(data.before) || data.before <= 0 ||
      data.before > data.cursor || older && data.before >= path.before)) {
    throw new Error("无法核对较早任务的游标。");
  }
  request.before = data.before;
  mergeExecutionTasks(request, data.tasks);
  if (!older) {
    request.workspaceId = data.workspace_id;
    request.cacheScope = api.cacheScope;
    const prior = api.recovery?.get(request.projectId)?.cursor;
    if (Number.isSafeInteger(prior) && prior >= 0 && prior <= data.cursor) {
      request.cursor = prior;
      rememberExecutionCursor(request);
    } else {
      request.cursor = rememberExecutionCursor(request, data.cursor);
      // AD-8. Preserve the verified snapshot. Even an empty event poll retries the saved cursor.
      try { await api.recovery?.advance(request); }
      catch { /* Leave the persisted cursor untouched until replay succeeds. */ }
    }
  }
  return data;
}

async function replayExecutionEvents(api, request, isCurrent) {
  const data = await api(executionEventsRoute, { ...executionScope(request), cursor: request.cursor });
  if (!isCurrent(request)) return null;
  checkedExecutionEntries(request, data, data.events, request.cursor);
  mergeExecutionTasks(request, data.events);
  request.cursor = data.cursor;
  rememberExecutionCursor(request);
  await api.recovery?.advance(request);
  return data;
}

function delegatedTaskLink(document, delegation, openTask) {
  const { child_task_id: child, workflow_id: workflow } = delegation;
  if (!/^[a-f0-9]{32}$/.test(child)) return null;
  const link = document.createElement("a");
  link.href = "#execution-task-" + child;
  link.textContent = "查看任务";
  link.addEventListener("click", event => {
    event.preventDefault();
    return openTask(child, workflow);
  });
  return link;
}

// AD-8. Generations are comparable within one operation, never across a checkpoint resume.
function keepChatReceipt(state, previous, next) {
  if (!previous || !next || !previous.task_id || previous.task_id !== next.task_id ||
      previous.workspace_id !== next.workspace_id || previous.project_id !== next.project_id ||
      previous.role !== next.role || previous.executor !== next.executor ||
      previous.directory !== next.directory || previous.base_revision !== next.base_revision) return false;
  if (previous.operation_id !== next.operation_id) {
    const retired = state.retiredOperations ??= new Set();
    const key = op => JSON.stringify([state.threadId, next.task_id, op]);
    if (retired.has(key(next.operation_id)) || previous.updated_utc > next.updated_utc ||
        previous.replies?.some(item => item.operation_id === next.operation_id)) return true;
    if (previous.operation_id) retired.add(key(previous.operation_id));
    return false;
  }
  const generation = previous.run?.generation ?? -1;
  const incoming = next.run?.generation ?? -1;
  if (generation !== incoming) return generation > incoming;
  if (previous.status === "stopping" && ["queued","starting","session_ready","running"].includes(next.status)) return true;
  if (["completed", "cancelled"].includes(previous.status) && previous.status !== next.status) return true;
  if (["awaiting_answer", "retryable", "unavailable", "invalid_result", "paused"].includes(previous.status) &&
      ["queued", "starting", "session_ready", "running", "stopping"].includes(next.status)) return true;
  if (["completed", "cancelled"].includes(next.status)) return false;
  return previous.updated_utc > next.updated_utc;
}

function mergeDiscussions(state, old, incoming) {
  if (!old?.length || !incoming) return incoming;
  const rows = new Map(old.map(item => [item.operation_id, item]));
  for (const item of incoming) {
    const previous = rows.get(item.operation_id);
    if (!previous || !keepChatReceipt(state, previous.task, item.task)) rows.set(item.operation_id, item);
  }
  return [...rows.values()].sort((a,b) => a.sequence - b.sequence).slice(-Math.max(old.length, incoming.length));
}

function mergeChatTurn(state, old, next) {
  if (!old || old.operation_id !== next.operation_id || old.kind !== next.kind ||
      old.thread_id !== next.thread_id || old.task?.task_id !== next.task?.task_id) return next;
  if (next.discussion) next = {...next, discussion:mergeDiscussions(state, old.discussion, next.discussion)};
  const retain = keepChatReceipt(state, old.task, next.task);
  const turn = retain ? {...next, task:old.task, reply:old.reply, preview:old.preview} : next;
  if (old.activity && (!next.activity && (!next.delegation || next.delegation.child_task_id === old.activity.task_id)
      || keepChatReceipt(state, old.activity, next.activity))) {
    return {...turn, activity:old.activity, delegation:old.delegation};
  }
  return turn;
}

function mergeChatSkills(state, incoming) {
  const previous = new Map(state.skills.map(skill => [skill.operation_id, skill]));
  const visible = new Map(state.turns.map(turn => [turn.operation_id, turn]));
  for (const skill of incoming) {
    const key = skill.operation_id;
    const merged = mergeChatTurn(state, previous.get(key), skill);
    const activity = visible.get(key)?.activity;
    previous.set(key, merged.activity && activity?.task_id === merged.activity.task_id
      ? {...merged, activity} : merged);
  }
  state.skills = [...previous.values()].sort((a, b) => b.sequence - a.sequence);
}
