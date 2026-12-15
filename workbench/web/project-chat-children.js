"use strict";

function bindProjectChildChat(document, api, current, active, scope, activity, refresh, redraw, open, openTask, revision) {
  const get = id => document.getElementById("project-chat-" + id);
  const panel = get("children");
  const tabs = get("children-list");
  const title = get("child-title");
  const timeline = get("child-timeline");
  const input = get("child-text");
  const send = get("child-send");
  const retry = get("child-retry");
  const note = get("child-note");
  const thread = childDraftEntry;
  const grill = bindStageInterview(document, api, active, scope, render, refresh, redraw);
  const mainGrill = bindStageInterview(document, api, active, scope, redraw, refresh, redraw, true);
  let shown;
  let tabsDisplay;
  let timelineDisplay;
  const upload = get("child-upload");
  const attachments = bindChildFiles(document, () => shown, active, render);
  upload.addEventListener("click", () => attachments.pick());
  function blocked(entry, target) {
    return !target || entry.inFlight || entry.submitted === target.key ||
      Boolean(entry.pending && entry.pending.key !== target.key);
  }
  function savedReply(entry, target) {
    return entry?.pending?.prompt ?? target?.task.gds.pending_reply;
  }
  const message = (...args) => projectChatMessage(document, ...args);
  function renderTabs(state, entries, selected) {
    const display = JSON.stringify([entries.map(({ external, ...item }) => [external?.task_id, item]), selected, [...state.hiddenChildren]]);
    if (display === tabsDisplay && shown?.state === state) return;
    const items = entries.map((item,index) => {
      const id = item.operation_id || item.external.task_id;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet";
      const label = projectChildLabel(item.kind);
      const subject = item.title.trim().replace(/\s+/g, " ").slice(0, 96);
      button.textContent = subject ? label + " · " + subject : label;
      if (entries.filter(other => other.kind === item.kind && other.title === item.title).length > 1)
        button.textContent += " · " + (item.sequence || id.slice(0, 8));
      button.hidden = state.hiddenChildren.has(id);
      button.title = button.textContent;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(id === selected));
      button.setAttribute("aria-controls", "project-chat-child-conversation");
      button.addEventListener("click", () => open(state, item));
      const group = document.createElement("span"), close = document.createElement("button");
      group.hidden = button.hidden;
      group.setAttribute("role","presentation");
      Object.assign(close,{type:"button",className:"quiet child-tab-close",title:"关闭标签",textContent:"×"});
      close.setAttribute("aria-label","关闭标签 · "+button.title);
      close.addEventListener("click", () => tabsDisplay === display && closeChildTab(state,entries,index,open,redraw,active));
      group.append(button,close);
      return group;
    });
    tabs.replaceChildren(...items);
    tabsDisplay = display;
    if (selected && state.childrenOpen) globalThis.requestAnimationFrame?.(() => {
      if (tabsDisplay === display && !panel.hidden) tabs.querySelector('[aria-selected="true"]')?.parentElement
        ?.scrollIntoView({block:"nearest",inline:"nearest"});
    });
  }
  function render(state) {
    const turn = projectChatSkillTurn(state);
    const selected = projectChildId(turn);
    const entries = projectChildEntries(state);
    const toggle = get("children-toggle");
    toggle.hidden = !entries.length;
    panel.hidden = !state.rightOpen || !state.childrenOpen || !entries.length;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    get("more-children").hidden = !state.skillsBefore;
    get("ask-child").hidden = !state.isMain || !turn?.operation_id;
    renderTabs(state, entries, selected);
    const entry = turn && thread(state, turn);
    displayResume(document, state, redraw, turn, entry);
    if (input.value !== (entry?.text || ""))
      input.value = entry?.text || "";
    shown = { state, entry };
    const task = turn?.activity || turn?.task;
    title.textContent = turn ? projectChildLabel(turn.kind) : "选择一个子会话";
    const subject = turn?.text?.trim() || turn?.attachment?.filename;
    if (subject) title.textContent += " · " + subject.replace(/\s+/g, " ").slice(0, 96);
    const discussion = turn?.discussion || [];
    const last = discussion.at(-1);
    const session = stageInterview(state, turn);
    const display = JSON.stringify([state.project.id, state.threadId, turn, session, state.grillNote, state.grillBusy, entry?.pending?.operationId,
      entry?.request?.operation_id, panel.hidden, state.answerPage, entry?.progressReply]);
    if (display !== timelineDisplay) {
      const rows = [];
      if (turn?.operation_id) {
        const creator = message("创作者", turn.text, "creator");
        appendChatAttachment(document, creator, turn.attachment, Boolean(turn.text));
        showMentionIssue(document, creator, turn);
        rows.push(creator);
      }
      if (turn?.material) {
        rows.push(projectMaterialReceipt(document, turn));
      } else if (turn?.activity && !panel.hidden) {
        const card = activity(state, turn.kind, task, true);
        if (card) appendProjectCheckpointRows(document, rows, card, task, state, api, active, scope, render);
      } else if (turn?.delegation) {
        const receipt = message("GDD 创作", "已委派 · " + publicDesignLabel(turn.delegation.workflow_id), "status");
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
        rows.push(childAttemptRow(document, api, state, turn, task, projectChildLabel(turn.kind),
          active, scope, refresh, false));
      }
      if (entry?.pending && !task?.replies?.some(reply => reply.operation_id === entry.pending.operationId)) {
        rows.push(message("创作者", entry.pending.prompt, "creator"));
      }
      for (const item of discussion) {
        const creator = message("创作者", item.text, "creator");
        appendChatAttachment(document, creator, item.attachment, Boolean(item.text));
        showMentionIssue(document, creator, item);
        rows.push(creator);
        const body = item.reply || item.preview;
        if (body) {
          const row = message("", body, "assistant", item);
          if (item.reply && item.task.status === "completed") appendReplyTime(document, row, item);
          rows.push(row);
        }
        if (item === last && !item.reply) {
          rows.push(childAttemptRow(document, api, state, turn, item.task, "讨论", active, scope, refresh, true));
        } else if (!body) {
          rows.push(message("讨论", projectChatStatuses[item.task.status] || item.task.status, "status"));
        }
      }
      if (session && !panel.hidden) grill.append(state, session, rows);
      showProgressReply(document, rows, entry?.progressReply);
      const distance = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight;
      reconcileProjectChatRows(timeline, rows);
      if (distance < 56 || state.scrolledChild !== selected || entry?.scroll) timeline.scrollTop = timeline.scrollHeight;
      state.scrolledChild = selected;
      if (entry) entry.scroll = false;
      timelineDisplay = display;
    }
    const target = state.discussion ? null : projectChildCheckpoint(turn);
    const saved = savedReply(entry, target);
    const locked = !entry || blocked(entry, target);
    input.disabled = panel.hidden || !entry;
    attachments.update(entry || {}, Boolean(entry));
    input.required = !entry?.attachment && !entry?.request;
    upload.disabled = input.disabled || Boolean(entry?.attachmentReading || entry?.request || entry?.pending || entry?.inFlight);
    const asking = !state.discussion && stageQuestion(state, turn);
    const discussing = !asking && (!target || saved !== undefined || entry?.attachment || entry?.request || locked);
    const busy = ["queued", "starting", "session_ready", "running", "stopping", "paused"].includes(last?.task.status);
    const unavailable = last?.task && !busy && !cancelledUnsentChat(last.task) &&
      (last.task.status === "missing_session" || !last.task.session_id);
    send.disabled = input.disabled || Boolean(state.record?.restricted || entry?.inFlight || entry?.attachmentReading || (discussing && (busy || unavailable) && !canAskProgress(document, state, input, entry)));
    send.textContent = entry?.request && !entry.inFlight ? "重试原消息" : "发送";
    retry.hidden = saved === undefined || Boolean(entry?.inFlight);
    retry.disabled = panel.hidden || locked || Boolean(state.record?.restricted);
    input.placeholder = discussing ? "在此子会话中提问" : "回复当前步骤";
    // AD-6. A bound checkpoint takes feedback on its own work in progress.
    const workflow = target?.task.gds;
    input.dataset.checkpointReply = String(!discussing && Boolean(workflow &&
      (!workflow.checkpoint.choices?.length || workflow.stage_draft || workflow.stage_review)));
    const guidance = entry?.attachment ? "TXT 仅用于本次子会话讨论，不推进流程。" :
      saved !== undefined ? "新消息用于讨论，重试会发送原回复。" : "";
    if (asking) {
      input.placeholder = "回答当前访谈问题，采纳后才会修订";
      upload.disabled = true;
      send.disabled ||= Boolean(state.grillBusy || entry.checkpoint !== asking.id || entry.pending || entry.request ||
        entry.attachment || api.operation?.role === "observer");
    }
    input.readOnly = api.operation?.role === "observer";
    const limit = state.record?.restricted ? "草稿含受限内容，修改后再发送。" :
      entry?.inFlight ? "请等待原消息回执，可继续编辑。" : unavailable ? "原讨论会话不可用。请核对原任务，草稿已保留。" :
      busy && last.task.status === "paused" ? "请先核对原讨论任务，可继续编辑草稿。" :
      busy ? "讨论正在处理，可继续编辑下一条。" : "";
    note.textContent = entry?.note || ((discussing || entry?.inFlight || state.record?.restricted) && limit) || guidance || "";
    note.hidden = !note.textContent;
    state.saveDraft(state);
  }
  function accepted(state, entry, revision) {
    finishChildDispatch(state, entry, revision);
    const pending = entry.pending;
    sessionStorage.removeItem(pending.storageKey);
    if (pending.draftEdit === entry.edit) {
      entry.versions = [];
      entry.text = "";
      if (shown?.state === state && shown.entry === entry) input.value = "";
    }
    entry.pending = null;
    entry.submitted = pending.key;
    entry.note = "回复已发送，正在处理这一步。";
    entry.scroll = true;
  }

  function confirm(state) {
    state.record?.dispatch?.confirmInterview?.();
    const children = [...state.turns, state.detachedTurn, state.externalActivity, state.recall?.turn];
    for (const [id, entry] of state.childReplies) {
      const turn = children.find(item => projectChildId(item) === id);
      if (entry.request && turn?.discussion?.some(item => item.operation_id === entry.request.operation_id && sameMentions(entry.request.view_guard,item))) {
        received(state, entry);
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
    if (!entry.inFlight && !entry.request && !entry.pending) entry.checkpoint = draftPoint(state, turn);
    entry.edit++;
    const target = state.discussion ? null : projectChildCheckpoint(turn);
    if (!blocked(entry, target) && savedReply(entry, target) === undefined) {
      entry.key = target.key;
      entry.note = "";
    } else {
      entry.key = undefined;
    }
    render(state);
  });

  function received(state, entry, revision) {
    finishChildDispatch(state, entry, revision);
    if (entry.requestEdit === entry.edit) {
      entry.versions = [];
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
        operation_id: crypto.randomUUID(), base_revision: revision(), view_guard:childGuard(state, turn, entry),
        previous_operation: turn.discussion?.at(-1)?.operation_id ?? null,
        text: input.value.trim() ? input.value : "", ...(entry.attachment && { attachment: entry.attachment }),
      };
    }
    const request = entry.request;
    if (state.record) state.record.dispatch = entry;
    entry.inFlight = true;
    entry.note = "正在发送子会话消息…";
    render(state);
    try {
      const result = await api("/api/projects/chat/send", request);
      const item = result.turn;
      if (result.workspace_id !== state.workspace || result.project_id !== state.project.id ||
          item?.thread_id !== "child:" + parent || item.kind !== "child_chat" ||
          item.operation_id !== request.operation_id || item.text !== request.text || !sameMentions(request.view_guard,item) ||
          item.attachment?.filename !== request.attachment?.filename) throw new Error("子会话回执不匹配。");
      if (entry.request === request) received(state, entry, result.view_revision);
      const selected = projectChatSkillTurn(state);
      const owner = projectChildId(selected) === projectChildId(turn) ? selected : turn;
      if (!owner.discussion?.some(row => row.operation_id === item.operation_id)) {
        owner.discussion = [...(owner.discussion || []), item];
      }
    } catch (error) {
      if (entry.request !== request) return;
      if (error.status >= 400 && error.status < 500) {
        if (state.record) delete state.record.dispatch;
        if (error.code === "operation_conflict") childConflict(state);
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

  async function sendReply(isRetry, direct) {
    const state = current();
    const turn = direct || state && projectChatSkillTurn(state);
    if (!turn || !active(state) || !direct && (isRetry ? retry.disabled : send.disabled)) return;
    const entry = direct ? state.childReplies.get(projectChildId(turn)) : thread(state, turn);
    if (!direct && !isRetry && answerProgress(document, state, input, active, render, entry, turn)) return;
    delete entry.progressReply;
    const unchanged = watchChildDraft(state, entry, active, direct);
    if (state.record && !await childDraftReady(state, entry, active, direct ? () => {} : render, unchanged)) return;
    if (!isRetry && (direct || !state.discussion) && stageQuestion(state, turn)) {
      return (direct ? mainGrill : grill).answer(state, turn, entry, direct ? {value:entry.text} : input);
    }
    const target = !direct && state.discussion ? null : projectChildCheckpoint(turn);
    const saved = savedReply(entry, target);
    if (!isRetry && (entry.attachment || entry.request || blocked(entry, target) || saved !== undefined)) {
      if (!direct) return discuss(state, turn, entry);
      return;
    }
    if (blocked(entry, target)) return;
    if (isRetry !== (saved !== undefined)) return;
    const prompt = isRetry ? saved : direct ? entry.text : input.value;
    if (!isRetry && (entry.key && entry.key !== target.key || entry.checkpoint && entry.checkpoint !== target.id)) {
      entry.note = "步骤已更新，请核对问题并编辑草稿后再发送。";
      render(state);
      return;
    }
    if (!isRetry && target.task.gds.mode === "guided" && target.task.gds.stage_review && /^(c|continue|继续)$/i.test(prompt.trim())) {
      entry.note = "请明确输入「采纳简报」或修改意见。";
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
    const view_guard = entry.pending?.view_guard || childGuard(state, turn, entry, target.id);
    if (direct && view_guard && Array.isArray(target.task.main_answers)) view_guard.main_reply = true;
    if (direct && state.previousEdit) {
      if (!view_guard?.main_reply || target.task.previous_question?.id !== state.previousEdit) return;
      view_guard.previous_question = state.previousEdit;
    }
    if (isRetry && !entry.pending && view_guard) delete view_guard.mentions;
    entry.inFlight = true;
    entry.note = "正在发送步骤回复…";
    render(state);
    let storageKey;
    try {
      const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
      if (!unchanged()) return;
      storageKey = "local01.gdsResume." + target.id + "." + (view_guard?.previous_question ? view_guard.previous_question + "." : "") + Array.from(hash).join(".") + (api.cacheScope || "");
      const operationId = sessionStorage.getItem(storageKey) || crypto.randomUUID();
      sessionStorage.setItem(storageKey, operationId);
      entry.pending = { storageKey, operationId, key: target.key, prompt, draftEdit, view_guard };
      if (state.record) state.record.dispatch = entry;
      state.saveDraft(state);
      const task = target.task;
      const fields = ["workspace_id", "task_id", "role", "executor", "directory", "session_id"];
      const receipt = await api("/api/projects/execution/resume", {
        ...scope(state), operation_id: operationId, checkpoint_id: target.id, prompt, view_guard,
        ...Object.fromEntries(fields.map(field => [field, task[field]])),
      });
      if (receipt.workspace_id !== state.workspace || receipt.project_id !== state.project.id ||
          receipt.task_id !== task.task_id || receipt.operation_id !== operationId) {
        throw new Error("步骤收据与子会话不匹配。");
      }
      if (entry.pending) applyChildReceipt(state, turn, task, receipt, prompt);
      if (entry.pending) accepted(state, entry, receipt.view_revision);
    } catch (error) {
      const rejected = error.status >= 400 && error.status < 500;
      if (storageKey && rejected) {
        if (state.record) delete state.record.dispatch;
        if (error.code === "operation_conflict") childConflict(state);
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

  return { render, confirm, mainGrill, sendMain:(state, turn, field, note, choice) =>
    sendMainPoint(state, turn, field, sendReply, active, redraw, note, choice), focus() {
    if (input.disabled) title.focus();
    else input.focus();
  } };
}
