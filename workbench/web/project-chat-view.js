"use strict";
// AD-8. The shared DOM keeps a single set of listeners across conversation changes.
function bindChatView({current, document, api, selectedProject, revision, navigation, onConversationChange, branchKey,
    get, composer, setNote, active, attachments, scope, key, latest, uncertain, canContinue, visibleTask,
    guide, childChat, branches, validate, blockedTask, openChild, refreshSoon, open, submit, focusMode}) {
  const links = bindChildLinks(document, active, openChild, closeChildren);
  const report = (state, task, turn) => mainReport(document, api, state, scope, task, active, turn, branches);
  document.addEventListener?.("local01-artifacts", event => {
    const state = current();
    if(state&&active(state)&&state.loaded){
      if(event?.detail?.thread_id===state.threadId) {
        state.guideInputs={briefs:[],drafts:[]};
        state.guideSource=undefined;
        api.syncGddThread?.();
        render(state);
      }
      refreshSoon(state,0);
    }
    if (!state?.reports?.size) return;
    state.reportEpoch = (state.reportEpoch || 0) + 1;
    state.reports.clear();
    state.display = null;
  });
  const message = (...args) => projectChatMessage(document, ...args);
  const form = get("-form"), timeline = get("-timeline");
  const selector = get("-threads"), input = get("-text");
  const checkpoint = globalThis.bindCheckpointCard?.(document,api,active,childChat,openChild,render,()=>revision(selectedProject()));
  const drawActions = globalThis.bindChatActions?.({
    document, api, current, active, form, input, timeline, focusMode, setNote, render, childChat, refreshSoon,
  });
  const sendButton = get("-send"), newButton = get("-new");
  const drawStop = bindComposerStop(document, api, current, active, sendButton, refreshSoon, setNote);
  const queue = bindComposerQueue({document, api, active, current, input, submitQueued:submitMain, get, setNote, drawStop});
  const more = get("-more"), moreThreads = get("-more-threads");
  const referenceLabel = get("-reference"), referenceTitle = get("-reference-title");
  const checkButton = get("-check"), replaceButton = get("-replace");
  const controlsKey = task => task && JSON.stringify([api.operation?.role, task.workspace_id, task.project_id,
    task.task_id, task.operation_id, task.base_revision, task.role, task.directory, task.session_id, task.executor,
    task.status, task.diagnostic, task.write_review, task.can_repeat_search, task.run]);
  function render(state, { prependHistory = false } = {}) {
    if (!active(state)) return;
    rememberMainSkill(state, api.cacheScope);
    state.refreshDraftStatus = () => render(state);
    const tail = latest(state)?.task;
    state.navigation = navigation(state.project);
    branches.update(state);
    if (state.loaded && state.threadId) {
      const reply = state.turns.findLast(turn => turn.reply && !turn.inherited);
      const signature = JSON.stringify([state.threadId, state.threads[0]?.thread_id, reply?.operation_id]);
      if (signature !== state.navSignature) {
        const info = navigation(state.project);
        const listed = info?.threads.find(item => item.thread_id === state.threadId);
        if (info && ((!listed && !info.hidden.includes(state.threadId)) ||
            (reply && Date.parse(reply.task.updated_utc) > (Date.parse(listed?.last_reply) || 0)) ||
            state.navSignature)) onConversationChange();
        state.navSignature = signature;
      }
    }
    const mounted = state.loaded || state.turns.length > 0;
    get("").dataset.right = mounted && state.rightOpen ? (state.childrenOpen ? "child" : "summary") : "closed";
    const pending = state.request;
    const sourceRows = state.turns.map(turn => [turn.operation_id, turn.created_utc, turn.task?.updated_utc, turn.text, turn.reply, turn.preview,
      controlsKey(turn.task), turn.kind, turn.material,
      controlsKey(turn.activity), turn.activity?.updated_utc, turn.activity?.gds, turn.activity?.main_answers, turn.activity?.question_preview, stageInterview(state, turn), turn.original_task, turn.skill_reference, turn.attachment, turn.mention_error]);
    const recalled = state.recall?.turn?.activity;
    const display = JSON.stringify([state.recall?.phase, controlsKey(recalled), recalled?.gds, state.loaded, state.mode, state.mainTarget, state.threadId, state.grillBusy, state.grillNote?.id, sourceRows, controlsKey(state.nativeTask), state.forking, pending?.operation_id, pending?.text, pending?.attachment?.filename]);
    const top = timeline.scrollTop, height = timeline.scrollHeight;
    const follow = state.scrollToEnd || height - top - timeline.clientHeight < 56;
    if (display !== state.display) {
      links.reset();
      const rows = [], deliveries = [];
      const previousControl = state.liveControl;
      state.liveControl = null;
      for (const turn of state.turns) {
        const creator = message("创作者", turn.text, "creator");
        creator.dataset.operationId = turn.operation_id;
        creator.dataset.sourceId = turn.source_id;
        appendChatAttachment(document, creator, turn.attachment, Boolean(turn.text));
        showMentionIssue(document, creator, turn);
        rows.push(creator);
        if (turn.material) {
          rows.push(mainMaterial(document, turn, state, links.link));
          continue;
        }
        if (turn.kind === "design" || turn.kind === "research") {
          mainSkillInfo(document, state, turn, rows, links.link, childChat, report, {api, active, refreshSoon, deliveries});
          continue;
        }
        if (turn.original_task) {
          const recovery = message("会话恢复", "已关联替代会话，保留原会话记录。", "status");
          recovery.dataset.originalTaskId = turn.original_task.task_id;
          rows.push(recovery);
        }
        const text = turn.reply ?? turn.preview;
        if (text || turn.skill_reference) {
          const row = text ? message("", text, "assistant", turn) : message("", "已读取子会话", "status");
          if (turn.skill_reference) row.append(links.link(state, turn.skill_reference, true));
          if (turn.reply && !turn.mention_error && turn.task.status === "completed") branches.actions(state, turn, row);
          rows.push(row);
        }
        const task = turn.task;
        if (task.status !== "completed") {
          const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
          const status = [projectChatStatuses[task.status] || task.status, diagnostic].filter(Boolean).join(" · ");
          const identity = controlsKey(task);
          const currentTask = () => active(state) && api.operation?.role !== "observer" &&
            controlsKey(state.nativeTask) === identity &&
            matchesExecutionAttempt({ workspaceId: state.workspace, projectId: state.project.id }, state.nativeTask, task);
          if (currentTask() && previousControl?.identity === identity) {
            if (text) previousControl.row.children[0].hidden = true;
            rows.push((state.liveControl = previousControl).row);
            continue;
          }
          const row = markChatWork(message("", status, "status", text ? null : turn), task);
          if (currentTask()) {
            const refresh = () => refreshSoon(state, 0);
            addProjectChatGPTActions(document, api, row, task, scope(state), currentTask, refresh);
            appendChatAttempt(document, api, row, state, task, currentTask, refresh, true);
            state.liveControl = { identity, row };
          }
          rows.push(row);
        }
      }
      mergeChildResults(rows, deliveries, state.turns);
      if (state.branch?.results) insertBranchResults(document, state, rows, branches);
      if (pending && !state.turns.some(turn => turn.operation_id === pending.operation_id)) {
        const creator = message("创作者", pending.text, "creator");
        appendChatAttachment(document, creator, pending.attachment, Boolean(pending.text));
        rows.push(creator);
      }
      appendOrientations(document, state, rows, api.cacheScope);
      showProgressReply(document, rows, state.progressReply);
      if (state.recall) appendResearchRecall(document, state, rows, report, active);
      reconcileProjectChatRows(timeline, rows);
      get("-empty").hidden = rows.length > 0;
      state.scrollToEnd = false;
      state.display = display;
    }
    const threads = JSON.stringify([state.threadId, state.mainThreadId, state.threads, state.navigation]);
    if (threads !== state.threadDisplay) {
      selector.replaceChildren(...chatThreadOptions(state));
      selector.value = state.threadId || (state.isMain ? state.mainThreadId || "main" : "");
      state.threadDisplay = threads;
    }
    const branchName = state.branch && (state.navigation?.threads.find(item => item.thread_id === state.threadId)?.title ||
      state.branch.title);
    get("-heading").textContent = branchName ? branchName.slice(0, 24) : state.isMain ? "项目主对话" : "项目历史对话";
    childChat.render(state);
    links.sync(state);
    const referenced = state.referenceChoice && state.mode !== "research";
    const toggle = get("-ask-child");
    const selected = referenced && state.referenceChoice.operation_id === projectChatSkillTurn(state)?.operation_id;
    toggle.setAttribute("aria-pressed", String(Boolean(selected)));
    toggle.textContent = selected ? "退出主会话讨论" : "在主会话讨论";
    referenceLabel.hidden = !referenced;
    referenceTitle.textContent = referenced
      ? "本次引用 · " + state.referenceChoice.title : "";
    selector.disabled = !state.loaded || Boolean(pending || state.forking);
    newButton.disabled = selector.disabled || !state.threadId;
    more.hidden = !state.before;
    moreThreads.hidden = !state.threadsBefore;
    const blocked = state.mainSending || selector.disabled || Boolean(state.record?.dispatch || state.replacing);
    const modeBlocked = state.mode === "chat" ? blockedTask(state.nativeTask) : tail && !["research","design"].includes(latest(state)?.kind) && blockedTask(tail);
    const choicePending = guide.render(state, blocked || modeBlocked);
    const allowsAttachment = projectChatAllowsAttachment(state);
    const readingAttachment = allowsAttachment && state.attachmentReading;
    input.required = !(allowsAttachment && state.attachment);
    attachments.update(state, allowsAttachment);
    input.readOnly = api.operation?.role === "observer";
    const unavailable = state.mode === "chat" ? state.nativeTask && !canContinue(state.nativeTask)
      : state.mode === "research" && (!state.isMain || !state.research || choicePending);
    state.progressOnly = modeBlocked && !(state.record?.restricted || blocked || unavailable || readingAttachment);
    const localExit = state.mode !== "chat" && /^(?:x|exit|退出|暂停)$/i.test(input.value.trim());
    const taskLocked = modeBlocked && !localExit && !canAskProgress(document, state, input);
    composer.update(state.mode, state.defaultResearch, state.loaded, Boolean(state.record?.restricted || blocked || taskLocked || unavailable || readingAttachment),
      Boolean(allowsAttachment && state.loaded && !pending && !readingAttachment));
    if (pausedResearch(mainSkillTurn(state))) input.placeholder = "当前研究已暂停。直接输入可讨论，输入「新研究 + 主题」另开研究";
    else if (mainPoint(state, mainSkillTurn(state))) input.placeholder = "给主会话发消息，步骤答复请用上方输入框";
    const limit = get("-send-limit");
    const waiting = pending || state.mainSending || !state.loaded && mounted ||
      ["queued","starting","session_ready","running","stopping"].includes(state.nativeTask?.status);
    limit.textContent = !sendButton.disabled || waiting ? "" : !state.loaded ? "正在恢复会话，仍可编辑。" :
      readingAttachment ? "正在读取附件。" : modeBlocked ? "请等待原任务完成或核对回执，仍可编辑。" :
      unavailable ? "当前会话暂不可发送，请核对原会话状态。" : "请先核对当前操作，仍可编辑。";
    limit.hidden = !limit.textContent;
    checkButton.hidden = !state.check;
    get("-recovery").hidden = !uncertain(state.nativeTask) || canRetryChatGPTMessage(state.nativeTask);
    replaceButton.hidden = !verifiedGap(tail);
    replaceButton.disabled = Boolean(state.replacing);
    queue.draw(state, sendButton.disabled);
    drawActions?.(state); checkpoint?.(state);
    // ADR-0041. Only older pages add height above the reader. Wait for both controls to resize.
    if (prependHistory) timeline.scrollTop = top + timeline.scrollHeight - height;
    else if (follow) timeline.scrollTop = timeline.scrollHeight;
    else if (timeline.scrollTop !== top) timeline.scrollTop = top;
  }
  function applyHistory(state, result, older = false) {
    if (older) {
      const turns = new Map(result.turns.map(turn => [turn.sequence, turn]));
      for (const turn of state.turns) turns.set(turn.sequence, turn);
      state.turns = [...turns.values()].sort((left, right) => left.sequence - right.sequence);
      state.before = result.before;
      return;
    }
    state.guideInputs = state.threadId===null ? {briefs:[],drafts:[]} : result.guide_inputs;
    state.mainThreadId = result.main_thread_id;
    state.branch = state.threadId ? result.branch : null;
    if (state.branch) sessionStorage.setItem(branchKey(state), state.threadId);
    else sessionStorage.removeItem(branchKey(state));
    state.suggested = Boolean(result.research_suggested);
    if (result.research && result.research.generation >= (state.research?.generation ?? 0)) state.research = result.research;
    if (state.threadId !== null && result.thread_id) {
      const previous = new Map(state.turns.map(turn => [turn.operation_id, turn]));
      if (state.detachedTurn && !previous.has(state.detachedTurn.operation_id))
        previous.set(state.detachedTurn.operation_id, state.detachedTurn);
      result.turns = result.turns.map(turn => mergeChatTurn(state, previous.get(turn.operation_id), turn));
      const next = result.native_task || result.turns.findLast(turn => !turn.inherited && (turn.kind || "chat") === "chat")?.task;
      if (!keepChatReceipt(state, state.nativeTask, next)) state.nativeTask = next;
      const first = result.turns[0]?.sequence ?? 0;
      const olderTurns = state.turns.filter(turn => turn.sequence < first);
      state.turns = [...olderTurns, ...result.turns];
      if (!olderTurns.length) state.before = result.before;
    }
    if (state.threadId !== null && result.skills) {
      mergeChatSkills(state, result.skills);
      if (!state.skillsPaged) state.skillsBefore = result.skills_before;
    }
    const threads = new Map(result.threads.map(thread => [thread.thread_id, thread]));
    for (const thread of state.threads) if (!threads.has(thread.thread_id)) threads.set(thread.thread_id, thread);
    state.threads = [...threads.values()].sort((left, right) => right.sequence - left.sequence);
    if (!state.threadsPaged) state.threadsBefore = result.threads_before;
  }
  form.addEventListener("submit", event => {
    event.preventDefault();
    submitMain();
  });
  function submitMain(queued) {
    const state = current();
    if (!state || !active(state) || queue.intercept(state) || sendButton.disabled) return;
    const intent = queued ? {kind:"chat",prompt:queued.text} : mainComposerIntent(state, input, {document, active, render, focusMode, setNote, guide, childChat, visibleTask});
    if (!intent?.kind) return;
    const {kind, prompt, attachment} = intent;
    const tail = latest(state);
    if (attachment && !prompt.trim()) input.value = "";
    state.recall = null;
    state.request = {
      _model: queued?.model || api.modelChoice?.(state.project.id),
      thread_id: state.threadId || null, previous_operation: !tail || tail.inherited ? state.branch?.anchor_operation ?? tail?.operation_id : tail.operation_id,
      base_revision: revision(selectedProject()), operation_id: crypto.randomUUID(), text: queued?.text ?? input.value,
      ...(state.isMain && { main: true }), ...(kind !== "chat" && { kind }),
      ...(kind !== state.mode && { discussionSlot: state.mode }),
      ...(kind === "design" && (state.useOriginal || state.designSelection) && {design_selection:state.useOriginal || state.designSelection}),
      ...(attachment && { attachment }),
      ...(kind === "research" && { research_choice: state.research }),
      ...((kind === "chat" || kind === "design") && state.referenceChoice &&
        { skill_reference: state.referenceChoice.operation_id }),
    };
    try {
      if (!api.operation) sessionStorage.setItem(key(state), JSON.stringify(state.request));
    } catch {
      state.request = null;
      setNote("暂时无法保存待发送的消息。请释放浏览器会话存储空间后重试。");
      return;
    }
    state.attachmentNote = "";
    state.scrollToEnd = true;
    state.freshRequest = state.request;
    state.queuedRequest = queued ? state.request : null;
    const child = kind === "chat" && globalThis.bindCheckpointCard && mainSkillTurn(state);
    state.lastMainQuestion = child && stageQuestion(state,child) ?
      {operation:state.request.operation_id,point:mainPoint(state,child)} : null;
    submit(state);
  }
  checkButton.addEventListener("click", () => { if (current()?.check && current().request) submit(current()); });
  replaceButton.addEventListener("click", async () => {
    const state = current();
    const task = state && latest(state)?.task;
    if (!state || !active(state) || state.replacing || !verifiedGap(task)) return;
    state.replacing = true;
    render(state);
    try {
      await replaceProjectChatHistory(api, scope(state), state.workspace, task);
      if (active(state)) setNote("正在接续原发送…");
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.replacing = false;
      if (active(state)) {
        render(state);
        refreshSoon(state, 350);
      }
    }
  });
  selector.addEventListener("change", () => {
    if (!current() || !active(current()) || current().request || current().forking) return;
    const id = selector.value;
    open(current().project, id === "main" ? current().mainThreadId : id || null);
  });
  newButton.addEventListener("click", () => {
    if (!current() || !active(current()) || current().request) return;
    open(current().project, null);
    input.focus();
  });
  more.addEventListener("click", async () => {
    const state = current();
    if (!state?.before || !active(state) || state.busy) return;
    state.busy = true;
    try {
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), thread_id: state.threadId, before: state.before,
      }));
      if (!active(state) || result.thread_id !== state.threadId) return;
      applyHistory(state, result, true);
      render(state, { prependHistory: true });
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.busy = false;
      if (active(state)) refreshSoon(state, 650);
    }
  });
  moreThreads.addEventListener("click", async () => {
    const state = current();
    if (!state?.threadsBefore || !active(state) || state.busy) return;
    state.busy = true;
    try {
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), threads_before: state.threadsBefore,
      }));
      if (!active(state)) return;
      state.threadsPaged = true;
      state.threadsBefore = result.threads_before;
      state.threads.push(...result.threads);
      render(state);
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.busy = false;
      if (active(state)) refreshSoon(state, 650);
    }
  });
  get("-ask-child").addEventListener("click", () => {
    if (!current() || !active(current()) || !current().isMain) return;
    const skill = projectChatSkillTurn(current());
    if (!skill?.operation_id) return;
    if (current().referenceChoice?.operation_id === skill.operation_id) return clearReference();
    current().referenceChoice = { operation_id: skill.operation_id, title: (skill.text || skill.attachment?.filename || "").trim().replace(/\s+/g, " ").slice(0, 96) };
    if (globalThis.innerWidth < 850) globalThis.studioNavigation?.().setRight(false);
    focusMode(current().mode === "design" ? "design" : "chat");
  });
  get("-reference-clear").addEventListener("click", clearReference);
  function clearReference() {
    if (!current() || !active(current())) return;
    current().referenceChoice = null;
    render(current());
    input.focus();
  }
  function closeChildren(state, trigger) {
    if (!state.childrenOpen || !state.rightOpen) return;
    // AD-8: reopening an unfinished discussion must not adopt it as a workflow answer.
    const turn = projectChatSkillTurn(state), entry = state.childReplies.get(projectChildId(turn));
    if (turn?.activity?.status === "running" && entry && boundDraftPoint(entry) === null &&
        (entry.text || entry.versions?.length || entry.attachment)) state.discussion = true;
    state.childSelection++;
    state.rightOpen = !trigger;
    state.childrenOpen = false;
    render(state);
    (trigger || document.getElementById("studio-children-toggle") || get("-children-toggle")).focus({preventScroll:true});
  }
  get("-children-close").addEventListener("click", () => {
    if (current() && active(current())) closeChildren(current());
  });
  get("-children-toggle").addEventListener("click", () => {
    const state = current();
    if (!state || !active(state)) return;
    if (state.childrenOpen && state.rightOpen) return closeChildren(state);
    const turn = projectChatSkillTurn(state);
    const first = projectChildEntries(state).find(item =>
      !state.hiddenChildren.has(item.operation_id || item.external?.task_id));
    if (state.mechanismTab?.selected || turn && !state.hiddenChildren.has(projectChildId(turn))) {
      state.rightOpen = true;
      state.childrenOpen = true;
      render(state);
    } else if (first) openChild(state, first);
    else {
      closeChildren(state);
      setNote("子会话标签已隐藏，可从摘要或原消息重新打开。");
    }
  });
  get("-more-children").addEventListener("click", async () => {
    const state = current();
    if (!state?.skillsBefore || !state.threadId || !active(state) || state.childrenLoading) return;
    state.childrenLoading = true;
    try {
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), thread_id: state.threadId, skills_before: state.skillsBefore,
      }));
      if (!active(state) || result.thread_id !== state.threadId) return;
      state.skillsPaged = true;
      state.skillsBefore = result.skills_before;
      mergeChatSkills(state, result.skills);
      childChat.render(state);
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.childrenLoading = false;
    }
  });
  return {render, applyHistory, updateButton:queue.updateButton};
}
