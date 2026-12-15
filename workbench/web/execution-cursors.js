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

// AD-8 / ADR-0035. Inspect the saved receipt in the conversation, never as a synthetic chat turn.
function bindResearchRecall({api, active, scope, render, focusMode, readChild, selectedProject}) {
  return async function recall(state, saved) {
    if (["loading","checking"].includes(state.recall?.phase) || !saved?.current || !/^[a-f0-9]{32}$/.test(saved.task_id) || !active(state)) return;
    const id = saved.task_id, thread = state.threadId;
    const item = {id, topic:saved.topic, phase:"loading"};
    const valid = () => active(state) && state.recall === item && state.threadId === thread &&
      state.isMain && !state.branch;
    const current = () => {
      const value = selectedProject()?.option_state?.research_task;
      return value?.current && value.task_id === id;
    };
    const show = phase => {
      item.phase = phase;
      state.display = null;
      state.scrollToEnd = true;
      render(state);
    };
    const changed = "无法核对这份公开研究，项目的研究记录已变化。请刷新项目后查看最新记录。";
    const failed = (message = changed) => {
      if (!valid()) return;
      item.error = message;
      item.task = item.turn = null;
      show("error");
    };
    state.recall = item;
    show("loading");
    // Only this read-only snapshot can be repeated. Never replay activation or a reply.
    const query = {...scope(state), task_id:id, cursor:0};
    let result;
    for (let attempt = 0; attempt < 2; attempt++) {
      if (!valid() || !current()) return failed();
      try {
        result = await api(executionEventsRoute, query);
        break;
      } catch (error) {
        if (!valid() || !current()) return failed();
        if (["connection_interrupted","gateway_unavailable"].includes(error?.code) &&
            ![401,403].includes(error.status)) {
          if (!attempt) continue;
          item.retry = () => {
            if (!valid() || item.phase !== "error") return;
            if (current()) return recall(state, saved);
            item.retry = null;
            failed();
          };
          return failed("读取公开研究时连接中断。可以重新读取已有记录，不会重新发起研究。");
        }
        if (error?.code === "unknown_task") return failed("未找到已保存的公开研究。请刷新项目后查看最新记录。");
        return failed("暂时无法读取公开研究。请刷新工作台后重试。");
      }
    }
    if (!valid()) return;
    let task;
    try {
      task = verifyDelegatedTask({projectId:state.project.id}, result, state.workspace, id, "gds-domain-research");
    } catch {
      return failed("无法核对这份公开研究的项目或任务归属。请刷新项目后重新查看。");
    }
    try {
      const observed = result.option_state?.research_task;
      if (!current() || task.option_current === false || result.option_state &&
          (!observed?.current || observed.task_id !== id)) return failed();
      item.topic = observed?.topic || item.topic;
      item.task = task;
      item.choose = async mode => {
        if (!valid() || item.phase !== "choose" || state.request || state.mainSending || state.record?.dispatch) return;
        const finish = turn => {
          if (!valid() || mode !== "chat" && !current() || turn && (turn.kind !== "research" ||
              turn.activity?.task_id !== id || turn.activity.option_current === false)) return failed();
          item.turn = turn;
          item.phase = turn ? "active" : "read";
          state.display = state.stageScreen = null;
          if (turn) (state.mainTarget ??= {}).research = projectChildId(turn);
          focusMode(mode);
        };
        if (mode === "chat" || task.status === "completed" || closedResearchReason(task)) return finish();
        if (!current()) return failed();
        const known = state.turns.find(t => t.activity?.task_id === id);
        if (known) return finish(known);
        if (!state.record) {
          if (api.operation) return failed("当前会话尚未就绪，请待会话加载后重新查看。");
          return finish(state.externalActivity = {kind:"research",activity:task});
        }
        show("checking");
        await locateConversationTask(state, task, api, valid, readChild, finish, message => {
          if (!valid()) return;
          item.notice = message;
          show("choose");
        });
        if (valid() && item.phase === "checking") failed();
      };
      show("choose");
    } catch { failed("已读取公开研究，暂时无法显示内容。请刷新工作台后重新查看。"); }
  };
}

function recalledResearchTurn(state) {
  const item = state.recall;
  if (item?.phase !== "active" || !item.turn) return;
  return state.turns.find(t => t.activity?.task_id === item.id) || item.turn;
}

function appendResearchRecall(document, state, rows, report, active) {
  const item = state.recall;
  if (!item) return;
  const live = recalledResearchTurn(state);
  if (live && state.turns.includes(live)) return;
  const task = live?.activity || item.task;
  const gds = task?.gds, point = gds?.checkpoint;
  const topic = point?.confirmed_topic || point?.topic_proposal || item.topic;
  const closed = closedResearchReason(task);
  const reason = closed ? (gds.blocker_message || "原研究未取得足够的可引用证据，已关闭。") :
    projectChatDiagnostics[task?.diagnostic] || gds?.blocker_message;
  const status = projectChatStatuses[task?.status] || "已保存";
  const text = item.phase === "error" ? item.error :
    !task ? "正在读取已保存的公开研究…" :
    [topic ? "上次的公开研究是「" + topic + "」。" : "这是上次保存的公开研究。", "当前进度 · " + status,
      reason, gds.stage_review || gds.stage_draft, task.question_preview,
      canAnswerGDSCheckpoint(task) && point.question,
      point?.topic_proposal && canAnswerGDSCheckpoint(task) && "确认主题后才会开始搜索。",
      item.phase === "checking" && "正在核对原研究步骤…",
      item.phase === "choose" && (item.notice || (closed || task.status === "completed"
        ? "可以激活公开研究，开始新主题，也可以继续聊天。"
        : canAnswerGDSCheckpoint(task) && "激活公开研究后，可以在这里回答上面的问题。"))].filter(Boolean).join("\n\n");
  const row = projectChatMessage(document, "", text, "assistant");
  row.dataset.savedResearch = item.id;
  row.setAttribute("aria-live","polite");
  rows.push(row);
  if (item.phase !== "error" && task?.status === "completed" &&
      !state.turns.some(t => t.activity?.task_id === item.id && t.activity.status === "completed")) rows.push(report(state,task));
  if (item.phase === "error" && item.retry) {
    const retry = document.createElement("button");
    retry.type = "button";
    retry.className = "action-other";
    retry.textContent = "重新读取";
    retry.addEventListener("click", item.retry);
    row.append(retry);
  }
  if (item.phase !== "choose") return;
  const actions = document.createElement("div");
  actions.className = "chat-actions recall-choices";
  for (const [mode, label] of [["research","激活公开研究"],["chat","继续聊天"]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = mode === "research" ? "action-go" : "action-other";
    button.textContent = label;
    button.addEventListener("click", () => active(state) && item.choose(mode));
    actions.append(button);
  }
  if (task.status === "completed") rows.push(actions);
  else row.append(actions);
}

async function refreshRecalledResearch(state, active, readChild) {
  const item = state.recall, turn = recalledResearchTurn(state);
  if (!turn?.operation_id || state.turns.includes(turn)) return;
  const latest = await readChild(state, turn.operation_id, "research");
  if (active(state) && state.recall === item && latest.activity?.task_id === item.id) item.turn = latest;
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

// AD-8 / ADR-0035. Selecting a paused task does not make its checkpoint answerable.
function revealPausedResearch(timeline, id) {
  Array.from(timeline.children).find(row => row.dataset.researchTask === id)?.scrollIntoView({block:"nearest"});
}

function pausedResearch(turn) {
  return turn?.kind === "research" && !turn.inherited && turn.activity?.option_current !== false &&
    turn.activity?.gds?.workflow_id === "gds-domain-research" && turn.activity.status === "paused";
}

// ADR-0035. Scope a missing reply to one attempt, independently of the approved sections.
function missingResearchReply(task) {
  const checkpoint = task.gds?.checkpoint;
  const section = checkpoint?.step === "domain-steps/step-06-research-synthesis.md" ? "第 6 步（研究汇总）" : "当前步骤";
  const completed = checkpoint?.completed_steps;
  const kept = Array.isArray(completed) && completed.length ? "已保存的 " + completed.length + " 个步骤仍在。" : "";
  return section + "上次请求的答复未能找回。" + kept + "本次只核对记录，没有重新搜索或调用模型。";
}

// AD-8 / ADR-0035. Reconciliation never repeats a search. A new attempt needs separate consent.
function researchReceiptRow(document, row, state, turn, {api, active, refreshSoon}) {
  const task = turn.activity || turn.task;
  if (task?.status !== "paused" || task.gds?.workflow_id !== "gds-domain-research") return row;
  row.dataset.researchTask = task.task_id;
  const diagnostic = projectChatDiagnostics[task.diagnostic];
  const label = row.children[1];
  if (task.diagnostic !== "outcome_unknown" || task.run?.dispatch_state !== "uncertain") {
    if (diagnostic) label.textContent += " · " + diagnostic;
    return row;
  }
  const checkpoint = task.gds.checkpoint;
  const steps = checkpoint?.completed_steps;
  const progress = Array.isArray(steps) && steps.length ? "已保留 " + steps.length + " 个已完成步骤。" : "";
  const stage = checkpoint?.step === "domain-steps/step-06-research-synthesis.md" ? "第 6 步 · 研究汇总" : "公开研究";
  label.textContent = stage + "已暂停。上次请求可能已发送，尚未收到可核对的结果。" + progress +
    "「核对原结果」会尝试找回上次的答复，不会重新发送请求。";
  if (!turn.activity || turn.inherited || task.option_current === false || api.operation?.role === "observer") return row;
  const request = {workspaceId:state.workspace, projectId:state.project.id, name:state.project.name,
    tasks:new Map([[task.task_id,task]])};
  const current = () => {
    if (!active(state) || api.operation?.role === "observer") return false;
    const latest = state.turns.find(item => item.operation_id === turn.operation_id)?.activity;
    return matchesExecutionAttempt(request, latest, task) && latest.status === "paused" &&
      latest.diagnostic === task.diagnostic && latest.run?.dispatch_state === "uncertain" && latest.option_current !== false;
  };
  if (!current()) return row;
  const recovery = bindExecutionResultRecovery(document, api, request, current, () => refreshSoon(state, 0));
  recovery.update(task);
  row.append(recovery.panel);
  if (task.can_repeat_search) appendResearchRepeat(document,row,state,turn,request,current,api,refreshSoon);
  return row;
}
