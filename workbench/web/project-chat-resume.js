"use strict";

// AD-8, ADR-0035. Keep an answer anchored to its checkpoint even during a discussion.
function stageInterview(state, turn) {
  const task = turn?.activity;
  if (task?.status === "completed") return state.guideInputs?.interviews?.[task.task_id];
}
function stageQuestion(state, turn) {
  const session = stageInterview(state, turn);
  return session?.status === "active" && !session.stale_reason && session.asked.find(q => q.status === "awaiting_answer");
}
function draftPoint(state, turn) {
  const question = stageQuestion(state, turn);
  if (!state.discussion && question) return question.id;
  const task = turn?.activity;
  return !state.discussion && canAnswerGDSCheckpoint(task) && task.gds.pending_reply === undefined
    ? task.gds.checkpoint.id : null;
}
function boundDraftPoint(entry) {
  if (entry.checkpoint !== undefined) return entry.checkpoint;
  return entry.key?.split(".")[1] || entry.pending?.key?.split(".")[1] || null;
}
function resumeDraft(state, turn, entry) {
  if (!entry || entry.pending || entry.request || entry.inFlight) return entry;
  const id = projectChildId(turn);
  const point = draftPoint(state, turn);
  const bound = boundDraftPoint(entry);
  if (bound === point) return entry;
  if (entry.text || entry.versions?.length) {
    state.earlierDrafts.push({slot:"child", child:id, checkpoint:bound, text:entry.text, versions:entry.versions || []});
  }
  const at = state.earlierDrafts.findIndex(d => d.child === id && d.checkpoint === point);
  const draft = at < 0 ? null : state.earlierDrafts.splice(at, 1)[0];
  // Keep the actual file reader target alive while the answer composer is visible.
  const file = bound === null ? entry : entry.discussionFile;
  const next = Object.assign(point === null && file ? file : {}, {
    text:draft?.text || "", versions:draft?.versions || [], checkpoint:point, edit:entry.edit + 1,
    submitted:entry.submitted, key:undefined, note:entry.note === childSendChanged ? entry.note : undefined,
  });
  if (point && (file?.attachment || file?.attachmentReading || file?.attachmentNote)) next.discussionFile = file;
  state.childReplies.set(id, next);
  return next;
}
function bindChildFiles(document, shown, active, render) {
  function current() {
    const {state, entry} = shown() || {};
    if (!entry || !active(state) || entry.inFlight || entry.pending || entry.request) return;
    if (boundDraftPoint(entry)) {
      state.discussion = true;
      render(state);
    }
    return shown().entry;
  }
  return bindProjectChatAttachment(document, current, entry => {
    const state = shown()?.state;
    return state && active(state) && [...state.childReplies.values()].some(
      row => row === entry || row.discussionFile === entry);
  }, () => render(shown().state), "project-chat-child");
}
function bindConversationPanels(get, current, active, render) {
  const update = (change, focus) => {
    const state = current();
    if (!state?.loaded || !active(state)) return;
    state.childSelection++;
    change(state);
    render(state);
    if (focus) get(focus).focus();
  };
  function right(show) {
    update(state => {
      state.rightOpen = show;
      if (show) state.childrenOpen = false;
    });
  }
  get("-right-close").addEventListener("click", () => {
    right(false);
    globalThis.document?.getElementById("studio-children-toggle")?.focus();
  });
  get("-discussion").addEventListener("click", () => update(state => {
    state.discussion = !state.discussion;
  }, "-child-text"));
  get("-discard-local").addEventListener("click", () => {
    const state = current();
    if (!active(state) || !state.record?.halted ||
        !globalThis.confirm("已复制本页未发输入？将丢弃本页冲突副本，重新加载已保存的内容。")) return;
    sessionStorage.removeItem(state.record.key);
    globalThis.location.reload();
  });
  return right;
}

async function closeChildTab(state, entries, index, open, redraw, active) {
  const id = item => item.operation_id || item.external.task_id;
  const closing = id(entries[index]);
  if (!active(state) || !state.loaded || state.hiddenChildren.has(closing)) return;
  state.hiddenChildren.add(closing);
  if (state.mechanismTab?.selected || closing !== projectChildId(projectChatSkillTurn(state))) return redraw(state);
  state.childSelection++;
  state.childrenOpen = false;
  const available = item => !state.hiddenChildren.has(id(item));
  const next = entries.slice(index+1).find(available) || entries.slice(0,index).findLast(available);
  if (next) await open(state, next);
  if (active(state) && !state.childrenOpen) redraw(state);
}
function displayResume(document, state, render, turn, entry) {
  const get = suffix => document.getElementById("project-chat-" + suffix);
  const id = projectChildId(turn);
  const task = turn?.activity;
  const discussion = get("discussion");
  discussion.hidden = !task || !projectChildCheckpoint(turn) && !stageQuestion(state, turn) && !state.discussion;
  discussion.disabled = Boolean(entry?.pending || entry?.request || entry?.inFlight);
  discussion.textContent = state.discussion ? "返回原问题" : "暂时讨论";
  discussion.setAttribute("aria-pressed", String(Boolean(state.discussion)));
  get("discard-local").hidden = !state.record?.halted;
  const warnings = {
    artifact_unavailable:"引用版本已失效，已保留草稿和版本号。",
    missing_child:"原子会话已失效，未自动替换。",
    missing_session:"原生会话已失效，请核对后自行决定是否另开会话。",
    step_changed:"原步骤已变化，已保留之前的草稿，请核对后再继续。",
  };
  const issues = new Set(state.viewIssues || []);
  if (task?.status === "missing_session" || state.nativeTask?.status === "missing_session") issues.add("missing_session");
  const warning = get("resume-warning");
  const missing = state.earlierDrafts.filter(d => state.instances && !state.instances.has(d.child));
  const preserved = missing.map(d => ["已保留的子会话草稿", d.child, d.checkpoint, d.text,
    ...d.versions].filter(Boolean).join(" · "));
  for (const d of state.retained || []) {
    preserved.push(["建会话前的草稿（可复制）", d.slot, d.child, d.checkpoint, d.text, ...d.versions].filter(Boolean).join(" · "));
  }
  warning.textContent = [...[...issues].map(key => warnings[key]).filter(Boolean), ...preserved].join("\n");
  warning.hidden = !warning.textContent;
  const source = get("fixed-input");
  const base = Number.isInteger(task?.base_revision) ? "项目修订 " + task.base_revision : "";
  source.textContent = task?.gds ? [publicDesignLabel(task.gds.workflow_id), base, task.gds.source_id,
    task.gds.checkpoint?.step, "任务 " + task.task_id.slice(0, 8)].filter(Boolean).join(" · ") : "";
  source.hidden = !source.textContent;
  const earlier = get("previous-draft");
  const other = state.earlierDrafts.filter(d => d.child === id && d.checkpoint &&
    (task?.status === "completed" || d.checkpoint !== task?.gds?.checkpoint?.id));
  earlier.textContent = other.map(d => (d.checkpoint.startsWith("interview-edit:")
    ? "访谈回答后保留的草稿（可复制）" : "原步骤 " + d.checkpoint.slice(0, 8)) + " · " + d.text +
    (d.versions.length ? " · " + d.versions.join("、") : "")).join("\n");
  earlier.hidden = !other.length;

  function pins(node, list, remove) {
    node.hidden = !list.length;
    const buttons = list.map(version => {
      const button = document.createElement("button");
      const label = mentionLabel(state.versions?.get(version),version);
      button.type = "button";
      button.className = "quiet";
      button.textContent = label + " ×";
      button.title = "移除草稿引用 " + version;
      button.addEventListener("click", () => {
        remove(version);
        render(state);
      });
      return button;
    });

    node.replaceChildren(...buttons);
  }
  const mode = state.mode;
  const main = state.pins.get(mode) || [];
  pins(get("pins"), main, version => state.pins.set(mode, main.filter(v => v !== version)));
  pins(get("child-pins"), entry?.versions || [], version => {
    entry.versions = entry.versions.filter(v => v !== version); entry.edit++;
  });
}

const childSendChanged = "未发送。会话、步骤或输入已变化，请核对后再发送。";

// History polling replaces turn objects. Only the selected destination and edited
// payload matter for dispatch, including changes while hashing an answer.
function watchChildDraft(state, entry, active, direct) {
  const record = state.record;
  const file = entry.attachment;
  function identity() {
    const turn = (direct ? mainSkillTurn(state) : projectChatSkillTurn(state));
    const task = turn?.activity || turn?.task;
    const last = turn?.discussion?.at(-1);
    return JSON.stringify([state.workspace, state.project.id, state.threadId, state.childSelection,
      state.rightOpen, state.childrenOpen, state.discussion, projectChildId(turn), turn?.thread_id, turn?.kind,
      turn?.task?.task_id, task?.workspace_id, task?.project_id, task?.task_id, task?.operation_id, task?.status,
      task?.role, task?.executor, task?.directory, task?.session_id, task?.run?.generation,
      stageInterview(state, turn)?.version, task?.gds?.workflow_id, task?.gds?.checkpoint?.id, task?.gds?.checkpoint?.step, task?.gds?.pending_reply,
      last?.operation_id, last?.task?.status, entry.edit, boundDraftPoint(entry), entry.text, entry.versions]);
  }
  const expected = identity();
  return () => {
    if (!active(state)) return false;
    const id = projectChildId((direct ? mainSkillTurn(state) : projectChatSkillTurn(state)));
    if (record === state.record && state.childReplies.get(id) === entry && file === entry.attachment &&
        expected === identity()) return true;
    entry.note = childSendChanged;
    return false;
  };
}

async function childDraftReady(state, entry, active, render, unchanged) {
  if (entry.inFlight) return false;
  const record = state.record;
  entry.inFlight = true;
  try {
    state.saveDraft(state);
    while (record.saving) await record.saving;
    if (!unchanged()) return false;
    if (record.halted || record.restricted || state.request || !state.loaded || record.dispatch && record.dispatch !== entry) {
      entry.note = state.viewError || "请先核对待确认操作，再发送本次回复。";
      return false;
    }
    return true;
  } finally {
    entry.inFlight = false;
    if (active(state)) render(state);
  }
}

async function locateConversationTask(state, task, api, active, readChild, choose, note) {
  const selection = ++state.childSelection;
  const valid = () => active(state) && selection === state.childSelection;
  try {
    const address = state.record.address;
    const data = await api("/api/projects/chat/view", {...address, locate_task:task.task_id});
    if (!valid()) return;
    const owner = data.owner;
    if (data.workspace_id !== state.workspace || Object.keys(address).some(k => data[k] !== address[k]) ||
        owner?.task_id !== task.task_id) throw new Error();
    let turn;
    if (owner.external && owner.id === task.task_id && state.isMain && !state.branch) {
      const kind = task.gds.workflow_id === "gds-domain-research" ? "research" : "design";
      turn = state.externalActivity = {kind, activity:task};
    } else {
      turn = await readChild(state, owner.operation_id, owner.kind);
      if (!valid() || turn.activity?.task_id !== task.task_id) throw new Error();
      if (!state.skills.some(item => item.operation_id === owner.operation_id)) state.skills.push(owner);
    }
    choose(turn);
  } catch {
    if (valid()) note("无法在此会话核对任务归属。请从原会话打开。");
  }
}

// A tab can leave before even the history response arrives. Keep only edits to this composer.
function restoreLoadingInput(state, cacheScope) {
  if (!cacheScope) return;
  const thread = state.threadId === undefined ? state.navigation?.main_thread_id || "" : state.threadId;
  const key = "local01.loading." + JSON.stringify([state.workspace, state.project.id, thread]) + cacheScope;
  if (state.loadingKey === key) return;
  if (state.loadingKey && state.earlyInput) {
    // A late receipt can arrive while the operator is typing into a re-opened page.
    const previous = state.loadingKey;
    state.loadingKey = key;
    try {
      sessionStorage.setItem(key, JSON.stringify({mode:state.mode, edits:[...state.earlyInput]}));
      sessionStorage.removeItem(previous);
    } catch { state.viewError = "浏览器无法暂存，请在切换前复制输入内容。"; }
    return;
  }
  state.loadingKey = key;
  try {
    const saved = JSON.parse(sessionStorage.getItem(state.loadingKey));
    if (!saved) return;
    const known = mode => ["chat","design","research"].includes(mode);
    const edits = new Map(saved.edits);
    if (!known(saved.mode) || [...edits].some(([slot,text]) => !known(slot) || typeof text !== "string")) return;
    state.earlyInput = edits;
    state.earlyMode = true;
    state.mode = saved.mode;
    for (const [slot,text] of edits) state.drafts.set(slot,text);
  } catch { /* A damaged tab copy must not block reading the conversation. */ }
}

function rememberLoadingInput(state, note) {
  if (!state?.loadingKey) return;
  try {
    if (state.loaded) sessionStorage.removeItem(state.loadingKey);
    else if (state.earlyInput?.size) sessionStorage.setItem(state.loadingKey,
      JSON.stringify({mode:state.mode, edits:[...state.earlyInput]}));
  } catch { note("浏览器无法暂存，请在切换前复制输入内容。"); }
}

function childDraftEntry(state, turn) {
  const id = projectChildId(turn);
  if (!state.childReplies.has(id)) state.childReplies.set(id, {text:"",edit:0});
  return resumeDraft(state,turn,state.childReplies.get(id));
}

// Keep attachments and uncertain operations in this tab only. Receipt reconciliation stays in the chat controller.
function projectChatDrafts(input, setNote, views) {
  const base = state => "local01.chat.draft." + JSON.stringify([state.workspace, state.project.id]) + views.cacheScope;
  const slot = id => id === undefined ? "main" : id === null ? "new" : "thread." + id;
  const modes = ["chat", "design", "research"];

  function legacySelection(state, fallback) {
    try {
      const id = JSON.parse(sessionStorage.getItem(base(state)) || "false");
      if (id === null || typeof id === "string") return id;
    } catch { /* Ignore a damaged selection. */ }
    return fallback;
  }

  function restore(state, id) {
    state.draftKey = base(state) + "." + slot(id);
    try {
      const legacy = base(state) + ".main";
      if (id && id === state.navigation?.main_thread_id && !state.navigation.hidden.length &&
          !sessionStorage.getItem(state.draftKey) && sessionStorage.getItem(legacy)) state.draftKey = legacy;
      const data = JSON.parse(sessionStorage.getItem(state.draftKey));
      if (!data || !modes.includes(data.mode)) return;
      const drafts = new Map(data.drafts);
      const childReplies = new Map(data.children);
      for (const [mode, text] of drafts) {
        if (!modes.includes(mode) || typeof text !== "string") return;
      }
      for (const [child, entry] of childReplies) {
        if (!child || typeof entry.text !== "string" || !Number.isInteger(entry.edit)) return;
        if (entry.request && entry.request.project_id !== state.project.id) return;
        if (entry.pending && (!entry.pending.storageKey.startsWith("local01.gdsResume.") || !entry.pending.storageKey.endsWith(views.cacheScope))) return;
        if (entry.request?.attachment) entry.attachment = entry.request.attachment;
      }
      Object.assign(state, { mode: data.mode, drafts, childReplies, earlierDrafts:data.earlierDrafts || [], referenceChoice: data.referenceChoice,
        attachment: state.request?.attachment || data.attachment, restoreChild: data.child });
    } catch { /* A broken draft must not prevent loading history. */ }
  }

  function save(state) {
    if (!state?.loaded) return rememberLoadingInput(state, setNote);
    views.save(state);
    rememberLoadingInput(state, setNote);
    const prefix = base(state);
    const id = !state.record && !state.navigation && state.isMain && !state.branch &&
      (!state.mainThreadId || state.threadId === state.mainThreadId) ? undefined : state.threadId;
    const key = prefix + "." + slot(id);
    const drafts = new Map(state.drafts).set(state.mode, input.value);
    const children = [];
    for (const [child, entry] of state.childReplies) {
      const { text, edit, key, attachment, pending, request, requestEdit, versions, checkpoint } = entry;
      const discussionFile = entry.discussionFile?.attachment && {attachment:entry.discussionFile.attachment};
      if (text || versions?.length || attachment || discussionFile || pending || request) {
        children.push([child, { text, edit, key, attachment, discussionFile, pending, request, requestEdit, versions, checkpoint }]);
      }
    }
    const hasDraft = children.length || state.earlierDrafts.length || state.attachment || state.referenceChoice || [...drafts.values()].some(Boolean);
    const child = state.childrenOpen && state.skillOperation;
    const raw = hasDraft ? JSON.stringify({ mode: state.mode, drafts: [...drafts], children, child, earlierDrafts:state.earlierDrafts,
      attachment: state.attachment, referenceChoice: state.referenceChoice }) : null;
    if (state.draftKey === key && raw === state.savedDraft) return;
    try {
      if (raw) sessionStorage.setItem(key, raw);
      else sessionStorage.removeItem(key);
      if (hasDraft && id !== undefined) sessionStorage.setItem(prefix, JSON.stringify(id));
      else sessionStorage.removeItem(prefix);
      if (state.draftKey !== key) sessionStorage.removeItem(state.draftKey);
      state.draftKey = key;
      state.savedDraft = raw;
    } catch {
      setNote("浏览器未能保存最新草稿，请在切换或刷新前复制输入内容。");
    }
  }
  return { save, restore, bind:views.bind, hold:views.hold, release:views.release, load:views.load, selected:(state, fallback) =>
    views.selected(state, legacySelection(state, fallback)) };
}

// AD-8. Never upgrade an older unbound operation with a newly observed revision.
function retireUnboundRequest(state, key, input) {
  const request = state.request;
  if (!state.record || !request || request.view_guard || !state.check) return;
  const slot = request.discussionSlot || request.kind || "chat";
  const saved = state.drafts.get(slot);
  if (saved && saved !== request.text) {
    state.record.halted = true;
    state.viewError = "已保存的输入不同。请先复制本页原消息，再刷新核对。";
  }
  state.mode = slot;
  state.drafts.set(slot, request.text);
  input.value = request.text;
  state.check = false;
  state.request = null;
  state.nameError = "未找到原发送收据。已保留文字，请核对后再决定是否发送。";
  sessionStorage.removeItem(key(state));
}
function bindSavedRequest(state, request, key, transitKey) {
  const record = state.record;
  if (record?.restricted)
    throw Object.assign(new Error(state.viewError), {status:400, code:"restricted_request"});
  if (!record || record.halted || !request.view_guard && state.freshRequest !== request)
    throw Object.assign(new Error(state.viewError), {status:409, code:"operation_conflict"});
  if (request.view_guard) return;
  const slot = request.discussionSlot || request.kind || "chat";
  request.view_guard = {thread_id:record.address.thread_id, revision:record.revision, ...mentionFields(state,state.pins.get(slot))};
  if (request.discussionSlot) Object.assign(request.view_guard,{discussion_slot:slot,discussion_child:mainSkillTurn(state,slot)?.operation_id});
  try {
    // Publish a retryable operation only after its actual view save has succeeded.
    sessionStorage.setItem(transitKey(state, request), JSON.stringify(state.transit));
    sessionStorage.setItem(key(state), JSON.stringify(request));
    sessionStorage.removeItem(record.key + ".preparing");
  } catch {
    throw Object.assign(new Error("无法暂存待核对的消息，请保留输入。"), {status:409,code:"storage_unavailable"});
  }
}
