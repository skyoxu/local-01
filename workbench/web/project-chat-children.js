"use strict";

function projectChatSkillTurn(state) {
  if (state.skillOperation) {
    return state.turns.find(turn => turn.operation_id === state.skillOperation) || state.detachedTurn;
  }
  return state.replyTaskId && state.externalActivity?.activity.task_id === state.replyTaskId ? state.externalActivity : null;
}

function projectChildId(turn) {
  return turn?.operation_id || turn?.activity?.task_id;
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

function bindProjectChildChat(document, api, current, active, scope, activity, refresh, redraw, open, openTask, revision, materials) {
  const get = id => document.getElementById("project-chat-" + id);
  const panel = get("children");
  const tabs = get("children-list");
  const title = get("child-title");
  const timeline = get("child-timeline");
  const input = get("child-text");
  const send = get("child-send");
  const retry = get("child-retry");
  const note = get("child-note");
  let shown;
  let tabsDisplay;
  let timelineDisplay;
  const upload = get("child-upload");
  const attachments = bindProjectChatAttachment(document, () => shown?.entry,
    entry => active(shown.state) && shown.entry === entry, () => render(shown.state), "project-chat-child");
  upload.addEventListener("click", () => attachments.pick());

  function thread(state, turn) {
    const id = projectChildId(turn);
    if (!state.childReplies.has(id)) state.childReplies.set(id, { text: "", edit: 0 });
    return state.childReplies.get(id);
  }

  function blocked(entry, target) {
    return !target || entry.inFlight || entry.submitted === target.key ||
      Boolean(entry.pending && entry.pending.key !== target.key);
  }

  function savedReply(entry, target) {
    return entry?.pending?.prompt ?? target?.task.gds.pending_reply;
  }

  function message(label, text, role) {
    return projectChatMessage(document, label, text, role);
  }

  function renderTabs(state, entries, selected) {
    const display = JSON.stringify([entries.map(({ external, ...item }) => [external?.task_id, item]), selected]);
    if (display === tabsDisplay && shown?.state === state) return;
    const items = entries.map(item => {
      const id = item.operation_id || item.external.task_id;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet";
      const label = projectChildLabel(item.kind);
      const subject = item.title.trim().replace(/\s+/g, " ").slice(0, 96);
      button.textContent = subject ? label + " · " + subject : label;
      button.title = button.textContent;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(id === selected));
      button.setAttribute("aria-controls", "project-chat-child-conversation");
      button.addEventListener("click", () => open(state, item));
      return button;
    });
    tabs.replaceChildren(...items);
    tabsDisplay = display;
  }

  function render(state) {
    const turn = projectChatSkillTurn(state);
    const selected = projectChildId(turn);
    const entries = projectChildEntries(state);
    const toggle = get("children-toggle");
    toggle.hidden = !entries.length;
    panel.hidden = !state.childrenOpen || !entries.length;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    get("more-children").hidden = !state.skillsBefore;
    get("ask-child").hidden = !state.isMain || !turn?.operation_id;
    renderTabs(state, entries, selected);
    const entry = turn && thread(state, turn);
    if (shown?.entry !== entry || shown?.state !== state) input.value = entry?.text || "";
    shown = { state, entry };

    const task = turn?.activity || turn?.task;
    title.textContent = turn ? projectChildLabel(turn.kind) : "选择一个子会话";
    const subject = turn?.text?.trim() || turn?.attachment?.filename;
    if (subject) title.textContent += " · " + subject.replace(/\s+/g, " ").slice(0, 96);

    const discussion = turn?.discussion || [];
    const last = discussion.at(-1);
    const display = JSON.stringify([state.project.id, state.threadId, turn, entry?.pending?.operationId,
      entry?.request?.operation_id, panel.hidden]);
    if (display !== timelineDisplay) {
      const rows = [];
      if (turn?.operation_id) {
        const creator = message("创作者", turn.text, "creator");
        appendChatAttachment(document, creator, turn.attachment, Boolean(turn.text));
        rows.push(creator);
      }
      if (turn?.activity && !panel.hidden) {
        const card = activity(state, turn.kind, task, true);
        if (card) appendProjectCheckpointRows(document, rows, card, task);
      } else if (turn?.delegation) {
        const receipt = message("设计流程", "已委派 " + turn.delegation.workflow_id, "status");
        const link = delegatedTaskLink(document, turn.delegation, async (child, workflow) => {
          if (!active(state) || projectChatSkillTurn(state) !== turn) return;
          try { await openTask(state.workspace, child, workflow); }
          catch (error) {
            if (!active(state)) return;
            entry.note = error.message;
            redraw(state);
          }
        });
        if (link) receipt.append(link);
        rows.push(receipt);
      } else if (task && !turn?.activity) {
        const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
        const feedback = message(projectChildLabel(turn.kind),
          [projectChatStatuses[task.status] || task.status, diagnostic].filter(Boolean).join(" · "), "status");
        const authorized = () => active(state) && projectChatSkillTurn(state)?.task?.operation_id === task.operation_id;
        addProjectChatGPTActions(document, api, feedback, task, scope(state), authorized, () => refresh(state));
        rows.push(feedback);
      }
      if (entry?.pending && !task?.replies?.some(reply => reply.operation_id === entry.pending.operationId)) {
        rows.push(message("创作者", entry.pending.prompt, "creator"));
      }
      for (const item of discussion) {
        const creator = message("创作者", item.text, "creator");
        appendChatAttachment(document, creator, item.attachment, Boolean(item.text));
        rows.push(creator);
        const status = projectChatStatuses[item.task.status] || item.task.status;
        const diagnostic = projectChatDiagnostics[item.task.diagnostic] || item.task.diagnostic;
        const body = item.reply || item.preview;
        const row = message("助手", body || [status, diagnostic].filter(Boolean).join(" · "), body ? "assistant" : "status");
        if (item.reply && item.task.status === "completed") appendReplyTime(document, row, item);
        if (item === last && !item.reply) {
          addProjectChatGPTActions(document, api, row, item.task, scope(state), () =>
            active(state) && projectChatSkillTurn(state)?.discussion?.at(-1)?.operation_id === item.operation_id,
          () => refresh(state));
        }
        rows.push(row);
      }
      const distance = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight;
      reconcileProjectChatRows(timeline, rows);
      if (distance < 56 || state.scrolledChild !== selected || entry?.scroll) timeline.scrollTop = timeline.scrollHeight;
      state.scrolledChild = selected;
      if (entry) entry.scroll = false;
      timelineDisplay = display;
    }

    const target = projectChildCheckpoint(turn);
    const saved = savedReply(entry, target);
    const locked = !entry || blocked(entry, target);
    input.disabled = panel.hidden || !entry;
    attachments.update(entry || {}, Boolean(entry));
    input.required = !entry?.attachment && !entry?.request;
    upload.disabled = input.disabled || Boolean(entry?.attachmentReading || entry?.request);
    const discussing = !target || saved !== undefined || entry?.attachment || entry?.request || locked;
    const busy = ["queued", "starting", "session_ready", "running", "stopping"].includes(last?.task.status);
    send.disabled = input.disabled || Boolean(entry?.inFlight || entry?.attachmentReading || (discussing && busy));
    send.textContent = entry?.request && !entry.inFlight ? "重试原消息" : "发送";
    retry.hidden = saved === undefined || Boolean(entry?.inFlight);
    retry.disabled = panel.hidden || locked;
    input.placeholder = discussing ? "在此子会话中提问" : "回复当前步骤";
    const guidance = entry?.attachment ? "TXT 仅用于本次子会话讨论，不推进流程。" :
      saved !== undefined ? "新消息用于讨论，重试会发送原回复。" : "";
    note.textContent = entry?.note || guidance || "";
    note.hidden = !note.textContent;
    state.saveDraft(state);
  }

  function accepted(state, entry) {
    const pending = entry.pending;
    sessionStorage.removeItem(pending.storageKey);
    if (pending.draftEdit === entry.edit) {
      entry.text = "";
      if (shown?.state === state && shown.entry === entry) input.value = "";
    }
    entry.pending = null;
    entry.submitted = pending.key;
    entry.note = "回复已发送，正在处理这一步。";
    entry.scroll = true;
  }

  function confirm(state) {
    const children = [...state.turns, state.detachedTurn, state.externalActivity];
    for (const [id, entry] of state.childReplies) {
      const turn = children.find(item => projectChildId(item) === id);
      if (entry.request && turn?.discussion?.some(item => item.operation_id === entry.request.operation_id)) {
        received(entry);
      }
      const task = turn?.activity;
      if (!task) continue;
      if (entry.pending && (task.operation_id === entry.pending.operationId ||
          task.replies?.some(reply => reply.operation_id === entry.pending.operationId))) accepted(state, entry);
      if (entry.submitted && projectChildCheckpoint(turn)?.key !== entry.submitted) {
        entry.submitted = null;
        entry.note = "";
      }
    }
  }

  input.addEventListener("input", () => {
    const state = current();
    const turn = state && projectChatSkillTurn(state);
    if (!turn || panel.hidden) return;
    const entry = thread(state, turn);
    entry.text = input.value;
    entry.edit++;
    const target = projectChildCheckpoint(turn);
    if (!blocked(entry, target) && savedReply(entry, target) === undefined) {
      entry.key = target.key;
      entry.note = "";
    } else {
      entry.key = undefined;
    }
    render(state);
  });

  function received(entry) {
    if (entry.requestEdit === entry.edit) {
      entry.text = "";
      if (shown?.entry === entry) input.value = "";
    }
    if (entry.attachment === entry.request.attachment) entry.attachment = null;
    entry.request = null;
    entry.scroll = true;
    entry.note = "";
  }

  async function discuss(state, turn, entry) {
    const parent = turn.task?.task_id || turn.activity?.task_id;
    if (!entry.request) {
      if (!input.value.trim() && !entry.attachment) return;
      entry.requestEdit = entry.edit;
      entry.request = {
        ...scope(state), thread_id: turn.operation_id ? state.threadId : null, child_task_id: parent,
        operation_id: crypto.randomUUID(), base_revision: revision(),
        previous_operation: turn.discussion?.at(-1)?.operation_id ?? null,
        text: input.value.trim() ? input.value : "", ...(entry.attachment && { attachment: entry.attachment }),
      };
    }
    const request = entry.request;
    entry.inFlight = true;
    entry.note = "正在发送子会话消息…";
    render(state);
    try {
      const result = await api("/api/projects/chat/send", request);
      const item = result.turn;
      if (result.workspace_id !== state.workspace || result.project_id !== state.project.id ||
          item?.thread_id !== "child:" + parent || item.kind !== "child_chat" ||
          item.operation_id !== request.operation_id || item.text !== request.text ||
          item.attachment?.filename !== request.attachment?.filename) throw new Error("子会话回执不匹配。");
      if (entry.request === request) received(entry);
      const selected = projectChatSkillTurn(state);
      const owner = projectChildId(selected) === projectChildId(turn) ? selected : turn;
      if (!owner.discussion?.some(row => row.operation_id === item.operation_id)) {
        owner.discussion = [...(owner.discussion || []), item];
      }
    } catch (error) {
      if (entry.request !== request) return;
      if (error.status >= 400 && error.status < 500) {
        entry.request = null;
        entry.note = projectChatAttachmentErrors[error.code] || error.message;
      } else {
        entry.note = "子会话回执待核对。可重试原消息。";
      }
    } finally {
      entry.inFlight = false;
      if (active(state)) {
        redraw(state);
        refresh(state);
      }
    }
  }

  async function sendReply(isRetry) {
    const state = current();
    const turn = state && projectChatSkillTurn(state);
    if (!turn || !active(state) || (isRetry ? retry.disabled : send.disabled)) return;
    const entry = thread(state, turn);
    if (!isRetry && !entry.attachment && materials.command(input.value)) return;
    const target = projectChildCheckpoint(turn);
    const saved = savedReply(entry, target);
    if (!isRetry && (entry.attachment || entry.request || blocked(entry, target) || saved !== undefined)) {
      return discuss(state, turn, entry);
    }
    if (blocked(entry, target)) return;
    if (isRetry !== (saved !== undefined)) return;
    const prompt = isRetry ? saved : input.value;
    if (!isRetry && entry.key && entry.key !== target.key) {
      entry.note = "步骤已更新，请核对问题并编辑草稿后再发送。";
      render(state);
      return;
    }
    const bytes = new TextEncoder().encode(prompt);
    if (!prompt.trim() || bytes.byteLength > 8192) {
      entry.note = prompt.trim() ? "回复不能超过 8 KiB。" : "请输入对这一步的回复。";
      render(state);
      return;
    }
    const draftEdit = isRetry ? entry.pending?.draftEdit : entry.edit;
    entry.inFlight = true;
    entry.note = "正在发送步骤回复…";
    render(state);
    let storageKey;
    try {
      const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
      if (!active(state)) return;
      storageKey = "local01.gdsResume." + target.id + "." + Array.from(hash).join(".");
      const operationId = sessionStorage.getItem(storageKey) || crypto.randomUUID();
      sessionStorage.setItem(storageKey, operationId);
      entry.pending = { storageKey, operationId, key: target.key, prompt, draftEdit };
      state.saveDraft(state);
      const task = target.task;
      const fields = ["workspace_id", "task_id", "role", "executor", "directory", "session_id"];
      const receipt = await api("/api/projects/execution/resume", {
        ...scope(state), operation_id: operationId, checkpoint_id: target.id, prompt,
        ...Object.fromEntries(fields.map(field => [field, task[field]])),
      });
      if (receipt.workspace_id !== state.workspace || receipt.project_id !== state.project.id ||
          receipt.task_id !== task.task_id || receipt.operation_id !== operationId) {
        throw new Error("步骤收据与子会话不匹配。");
      }
      if (state.externalActivity === turn) {
        turn.activity = { ...receipt, replies: [...(task.replies || []), { operation_id: operationId, text: prompt }] };
      }
      if (entry.pending) accepted(state, entry);
    } catch (error) {
      const rejected = error.status >= 400 && error.status < 500;
      if (storageKey && rejected) {
        sessionStorage.removeItem(storageKey);
        entry.pending = null;
      }
      entry.note = rejected ? error.message : "步骤回执待核对。可重试原回复。";
    } finally {
      entry.inFlight = false;
      if (active(state)) {
        redraw(state);
        refresh(state);
      }
    }
  }

  get("child-form").addEventListener("submit", event => {
    event.preventDefault();
    return sendReply(false);
  });
  retry.addEventListener("click", () => sendReply(true));

  return { render, confirm, focus() {
    if (input.disabled) title.focus();
    else input.focus();
  } };
}
