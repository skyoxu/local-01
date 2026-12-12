"use strict";

// Project timeline and composer follow the OpenBot message conventions. See OPENBOT.md.
function bindProjectChat(document, api, selectedProject, revision, workspaceIdentity, openTask,
    navigation = () => null, onConversationChange = () => {}) {
  const get = id => document.getElementById("project-chat" + id);
  const panel = get("");
  const form = get("-form");
  const timeline = get("-timeline");
  const selector = get("-threads");
  const input = get("-text");
  const sendButton = get("-send");
  const newButton = get("-new");
  const more = get("-more");
  const moreThreads = get("-more-threads");
  const referenceLabel = get("-reference");
  const referenceTitle = get("-reference-title");
  const checkButton = get("-check");
  const replaceButton = get("-replace");
  const composer = bindProjectChatComposer(document, focusMode, () => attachments.pick());
  const setNote = composer.setNote;
  let view;
  let timer;
  const active = state => view === state && selectedProject()?.id === state.project.id;
  const attachments = bindProjectChatAttachment(document, () => view, active, render);
  const scope = state => ({ name: state.project.name, project_id: state.project.id });
  const materials = bindMaterials(document, api, () => view, active, scope, composer);
  const key = state => "local01.chat.pending." + state.workspace + "." + state.project.id;
  const latest = state => state.turns.at(-1);
  const running = task => ["queued", "starting", "session_ready", "running", "stopping"].includes(task?.status);
  const uncertain = task => task?.status === "paused";
  const canContinue = task => task?.session_id && task.status !== "missing_session";
  const visibleTask = turn => turn?.activity || turn?.task;
  const guide = bindProjectChatGuide(document, api, active, scope, state => refreshSoon(state, 0),
    openTask, focusMode, focusActivity);
  const activity = bindProjectChatActivities(document, api, active, scope, state => refreshSoon(state, 0));
  const message = (label, text, role) => projectChatMessage(document, label, text, role);
  const childChat = bindProjectChildChat(document, api, () => view, active, scope,
    activity, state => refreshSoon(state, 0), render, openChild, openTask, () => revision(selectedProject()), materials);

  const branches = bindChatBranches(document, api, active, scope, validate, open, render, refreshSoon);
  const drafts = projectChatDrafts(input, setNote);
  input.addEventListener("input", () => drafts.save(view));
  const branchKey = state => "local01.chat.branch." + state.workspace + "." + state.project.id;

  function validate(state, result) {
    if (!result || result.workspace_id !== state.workspace || result.project_id !== state.project.id) {
      throw new Error("对话收据与当前项目不匹配。");
    }
    return result;
  }
  function blockedTask(task) {
    return running(task) || uncertain(task) || verifiedGap(task);
  }

  function clearDraft(state, mode, prompt) {
    const current = mode === state.mode;
    if ((current ? input.value : state.drafts.get(mode)) !== prompt) return;
    state.drafts.delete(mode);
    if (current) input.value = "";
  }

  function render(state, { keepPosition = false } = {}) {
    if (!active(state)) return;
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
    const pending = state.request;
    const sourceRows = state.turns.map(turn => [turn.operation_id, turn.text, turn.reply, turn.preview,
      turn.task.status, turn.task.diagnostic, turn.task.executor, turn.task.run?.generation, turn.kind,
      turn.activity?.status, turn.activity?.diagnostic, turn.original_task, turn.skill_reference, turn.attachment]);
    const display = JSON.stringify([sourceRows, state.forking, pending?.operation_id, pending?.text, pending?.attachment?.filename]);
    if (display !== state.display) {
      const previousTop = timeline.scrollTop;
      const previousHeight = timeline.scrollHeight;
      const atEnd = previousHeight - previousTop - timeline.clientHeight < 56;
      const rows = [];
      for (const turn of state.turns) {
        const creator = message("创作者", turn.text, "creator");
        creator.dataset.operationId = turn.operation_id;
        creator.dataset.sourceId = turn.source_id;
        appendChatAttachment(document, creator, turn.attachment, Boolean(turn.text));
        rows.push(creator);
        if (turn.kind === "design" || turn.kind === "research") {
          const task = visibleTask(turn);
          const status = projectChatStatuses[task.status] || task.status;
          const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
          const handoff = message(projectChildLabel(turn.kind),
            ["已交给右侧子会话", status, diagnostic].filter(Boolean).join(" · "), "status");
          const link = document.createElement("button");
          link.type = "button";
          link.className = "quiet project-chat-reference-link";
          link.textContent = "打开子会话";
          link.addEventListener("click", () => openChild(state, turn));
          handoff.append(link);
          rows.push(handoff);
          continue;
        }
        if (turn.original_task) {
          const recovery = message("会话恢复", "已关联替代会话，保留原会话记录。", "status");
          recovery.dataset.originalTaskId = turn.original_task.task_id;
          rows.push(recovery);
        }
        const text = turn.reply ?? turn.preview;
        if (text || turn.skill_reference) {
          const row = text ? message("助手", text, "assistant") : message("助手", "已读取子会话", "status");
          if (turn.skill_reference) {
            const link = document.createElement("button");
            link.type = "button";
            link.className = "quiet project-chat-reference-link";
            link.textContent = "来源 · " + turn.skill_reference.title;
            link.addEventListener("click", () => openChild(state, turn.skill_reference));
            row.append(link);
          }
          if (turn.reply && turn.task.status === "completed") branches.actions(state, turn, row);
          rows.push(row);
        }
        const task = turn.task;
        if (task.status !== "completed") {
          const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
          const status = [projectChatStatuses[task.status] || task.status, diagnostic].filter(Boolean).join(" · ");
          const row = message("助手", status, "status");
          const currentTask = () => active(state) && state.nativeTask?.operation_id === task.operation_id;
          if (currentTask()) addProjectChatGPTActions(document, api, row, task, scope(state),
            currentTask, () => refreshSoon(state, 0));
          rows.push(row);
        }
      }
      if (pending && !state.turns.some(turn => turn.operation_id === pending.operation_id)) {
        const creator = message("创作者", pending.text, "creator");
        appendChatAttachment(document, creator, pending.attachment, Boolean(pending.text));
        rows.push(creator);
      }
      reconcileProjectChatRows(timeline, rows);
      get("-empty").hidden = rows.length > 0;
      if (keepPosition) timeline.scrollTop = previousTop + timeline.scrollHeight - previousHeight;
      else if (atEnd || state.scrollToEnd) timeline.scrollTop = timeline.scrollHeight;
      state.scrollToEnd = false;
      state.display = display;
    }
    const threads = JSON.stringify([state.threadId, state.mainThreadId, state.threads, state.navigation]);
    if (threads !== state.threadDisplay) {
      selector.replaceChildren(...chatThreadOptions(state));
      selector.value = state.branch ? state.threadId : state.isMain ? state.mainThreadId || "main" : state.threadId || "";
      state.threadDisplay = threads;
    }
    get("-heading").textContent = state.branch ? "分支 · " + state.branch.title.slice(0, 24) : state.isMain ? "项目主对话" : "项目历史对话";
    childChat.render(state);
    const referenced = state.referenceChoice && state.mode !== "research";
    referenceLabel.hidden = !referenced;
    referenceTitle.textContent = referenced
      ? (state.mode === "design" ? "设计参考 · " : "引用 · ") + state.referenceChoice.title : "";
    selector.disabled = !state.loaded || Boolean(pending || state.forking);
    newButton.disabled = selector.disabled || !state.threadId;
    more.hidden = !state.before;
    moreThreads.hidden = !state.threadsBefore;
    const blocked = selector.disabled || Boolean(state.replacing);
    const modeBlocked = blockedTask(state.mode === "chat" ? state.nativeTask : tail);
    const choicePending = guide.render(state, blocked || modeBlocked);
    const allowsAttachment = projectChatAllowsAttachment(state);
    const readingAttachment = allowsAttachment && state.attachmentReading;
    input.required = !(allowsAttachment && state.attachment);
    attachments.update(state, allowsAttachment);
    input.readOnly = !state.loaded || Boolean(pending && (pending.kind || "chat") === state.mode) || modeBlocked;
    const unavailable = state.mode === "chat" ? state.nativeTask && !canContinue(state.nativeTask)
      : state.mode === "research" && (!state.isMain || !state.research || choicePending);
    composer.update(state.mode, state.isMain, state.loaded, Boolean(blocked || modeBlocked || unavailable || readingAttachment),
      Boolean(allowsAttachment && state.loaded && !pending && !readingAttachment));
    checkButton.hidden = !state.check;
    get("-recovery").hidden = !uncertain(state.nativeTask) || canRetryChatGPTMessage(state.nativeTask);
    replaceButton.hidden = !verifiedGap(tail);
    replaceButton.disabled = Boolean(state.replacing);
  }

  async function readChild(state, operation, kind) {
    const { turn } = validate(state, await api("/api/projects/chat/history", { ...scope(state), operation_id: operation }));
    if (!turn || turn.thread_id !== state.threadId || turn.operation_id !== operation || turn.kind !== kind) {
      throw new Error("子会话不属于当前对话。");
    }
    return turn;
  }

  function selectChild(state, turn) {
    state.childrenOpen = true;
    state.skillOperation = turn.operation_id;
    state.childKind = turn.kind;
    state.replyTaskId = turn.operation_id ? undefined : turn.activity?.task_id;
    state.detachedTurn = turn.operation_id && !state.turns.includes(turn) ? turn : null;
  }

  async function openChild(state, skill) {
    if (!active(state)) return;
    const selection = ++state.childSelection;
    try {
      const turn = skill.external ? state.externalActivity : state.turns.find(item => item.operation_id === skill.operation_id) ||
        await readChild(state, skill.operation_id, skill.kind);
      if (!active(state) || state.childSelection !== selection) return;
      selectChild(state, turn);
      render(state);
      childChat.focus();
    } catch (error) {
      if (active(state) && selection === state.childSelection) setNote(error.message);
    }
  }

  function accept(state, turn) {
    const request = state.request;
    if (!turn || turn.operation_id !== request.operation_id || turn.text !== request.text
        || (turn.kind || "chat") !== (request.kind || "chat")
        || request.attachment?.filename !== turn.attachment?.filename
        || (request.thread_id && turn.thread_id !== request.thread_id)
        || turn.task.project_id !== state.project.id || turn.task.workspace_id !== state.workspace) {
      throw new Error("发送收据与原消息不匹配。");
    }
    state.threadId = turn.thread_id;
    if (state.isMain && !state.branch) state.mainThreadId = turn.thread_id;
    if (!state.turns.some(item => item.operation_id === turn.operation_id)) state.turns.push(turn);
    if ((turn.kind || "chat") === "chat") state.nativeTask = turn.task;
    state.request = null;
    state.check = false;
    state.scrollToEnd = true;
    sessionStorage.removeItem(key(state));
    clearDraft(state, request.kind || "chat", request.text);
    if (request.attachment && state.attachment === request.attachment) state.attachment = null;
    if (request.skill_reference && state.referenceChoice?.operation_id === request.skill_reference) state.referenceChoice = null;
    if (turn.kind === "research" || turn.kind === "design") {
      state.childSelection++;
      selectChild(state, turn);
      if (state.mode === turn.kind) switchMode(state, "chat");
    }
    setNote();
  }
  function refreshSoon(state, delay) {
    clearTimeout(timer);
    timer = setTimeout(() => refresh(state), delay);
  }

  function applyHistory(state, result, older = false) {
    if (older) {
      const turns = new Map(result.turns.map(turn => [turn.sequence, turn]));
      for (const turn of state.turns) turns.set(turn.sequence, turn);
      state.turns = [...turns.values()].sort((left, right) => left.sequence - right.sequence);
      state.before = result.before;
      return;
    }
    state.mainThreadId = result.main_thread_id;
    state.branch = state.threadId ? result.branch : null;
    if (state.branch) sessionStorage.setItem(branchKey(state), state.threadId);
    else sessionStorage.removeItem(branchKey(state));
    if (result.research && result.research.generation >= (state.research?.generation ?? 0)) state.research = result.research;
    if (state.threadId !== null && result.thread_id) {
      state.nativeTask = result.native_task || result.turns.findLast(turn => !turn.inherited && (turn.kind || "chat") === "chat")?.task;
      const first = result.turns[0]?.sequence ?? 0;
      const olderTurns = state.turns.filter(turn => turn.sequence < first);
      state.turns = [...olderTurns, ...result.turns];
      if (!olderTurns.length) state.before = result.before;
    }
    if (result.skills) {
      const skills = new Map(result.skills.map(skill => [skill.operation_id, skill]));
      for (const skill of state.skills) if (!skills.has(skill.operation_id)) skills.set(skill.operation_id, skill);
      state.skills = [...skills.values()];
      if (!state.skillsPaged) state.skillsBefore = result.skills_before;
    }
    const threads = new Map(result.threads.map(thread => [thread.thread_id, thread]));
    for (const thread of state.threads) if (!threads.has(thread.thread_id)) threads.set(thread.thread_id, thread);
    state.threads = [...threads.values()].sort((left, right) => right.sequence - left.sequence);
    if (!state.threadsPaged) state.threadsBefore = result.threads_before;
  }

  async function refresh(state) {
    if (!active(state) || state.busy || state.inFlight || state.forking) return;
    state.busy = true;
    try {
      if (state.request) {
        const { turn } = validate(state, await api("/api/projects/chat/history", {
          ...scope(state), operation_id: state.request.operation_id,
        }));
        if (!active(state)) return;
        if (turn) accept(state, turn);
        else if (!state.inFlight) {
          state.check = true;
          setNote("尚未找到原发送收据。可用原操作核对并重试。");
        }
      }
      const explicitNew = state.threadId === null;
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), ...(state.threadId && { thread_id: state.threadId }),
      }));
      if (!active(state)) return;
      if (!explicitNew) {
        if ((state.threadId && state.threadId !== result.thread_id) ||
            (state.isMain && !result.branch && result.thread_id !== result.main_thread_id)) throw new Error("对话与所选会话不匹配。");
        if (result.thread_id) state.threadId = result.thread_id;
        state.isMain = Boolean(result.branch) || (result.main_thread_id === state.threadId) || state.isMain;
      }
      applyHistory(state, result);
      if (state.restoreChild) {
        const child = projectChildEntries(state).find(item => item.operation_id === state.restoreChild);
        if (child && !state.skillOperation) {
          state.childrenOpen = true;
          state.skillOperation = child.operation_id;
          state.childKind = child.kind;
        }
        state.restoreChild = null;
      }
      const { skillOperation, childKind } = state;
      if (state.childrenOpen && skillOperation && !result.turns.some(turn => turn.operation_id === skillOperation)) {
        const detail = await readChild(state, skillOperation, childKind);
        if (active(state) && state.skillOperation === skillOperation) {
          const index = state.turns.findIndex(turn => turn.operation_id === skillOperation);
          if (index < 0) state.detachedTurn = detail;
          else state.turns[index] = detail;
        }
      }
      if (state.externalActivity) await refreshProjectExternalCheckpoint(api, state, active, scope, validate);
      if (!active(state)) return;
      childChat.confirm(state);
      const tail = state.nativeTask;
      if (!state.request) {
        if (uncertain(tail) && !canRetryChatGPTMessage(tail)) setNote("请在任务区核对原发送后再继续。");
        else if (verifiedGap(tail)) setNote("原生会话历史不可读。可确认在此对话中恢复尚未发出的原消息。");
        else if (tail && !canContinue(tail) && !running(tail)) {
          setNote("原生会话不可用。可检查执行器状态后新建对话。");
        }
        else setNote();
      }
      state.loaded = true;
      render(state);
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.busy = false;
      if (active(state)) {
        const pending = state.request || running(visibleTask(projectChatSkillTurn(state))) || running(state.nativeTask);
        const discussing = running(projectChatSkillTurn(state)?.discussion?.at(-1)?.task);
        refreshSoon(state, pending || discussing ? 650 : 2400);
      }
    }
  }

  async function submit(state) {
    if (!active(state) || state.inFlight || state.busy) return;
    state.inFlight = true;
    state.check = false;
    const request = state.request;
    setNote("正在发送…");
    render(state);
    try {
      const { research_choice, ...payload } = request;
      if (research_choice) await guide.enable(state, request);
      if (!active(state)) return;
      const result = validate(state, await api("/api/projects/chat/send", { ...scope(state), ...payload }));
      if (!active(state)) return;
      accept(state, result.turn);
    } catch (error) {
      if (!active(state)) return;
      if (error.status === 401 || error.status === 403) {
        state.check = false;
        setNote("请用 Windows 启动器重新连接后核对原发送。");
      } else if (error.code && error.status >= 400 && error.status < 500) {
        state.request = null;
        sessionStorage.removeItem(key(state));
        const attachmentError = request.attachment && projectChatAttachmentErrors[error.code];
        if (attachmentError) state.attachmentNote = attachmentError;
        else setNote(error.message);
      } else {
        state.check = true;
        setNote("未收到发送确认。请核对原操作。");
      }
    } finally {
      state.inFlight = false;
      if (active(state)) {
        render(state);
        if (!state.request) input.focus();
        refreshSoon(state, 400);
      }
    }
  }

  function open(project, threadId, request = null) {
    clearTimeout(timer);
    materials.close();
    composer.close();
    drafts.save(view);
    const sameProject = view?.project.id === project.id && view.workspace === workspaceIdentity();
    const main = sameProject && threadId && threadId === view.mainThreadId;
    const pendingMain = request?.main && threadId !== sessionStorage.getItem(branchKey({ project, workspace: workspaceIdentity() }));
    view = {
      project, workspace: workspaceIdentity(), threadId, request, turns: [], threads: [], mode: "chat",
      isMain: request?.main ?? threadId === undefined, activities: new Map(), drafts: new Map(), skills: [],
      loaded: false, busy: false, scrollToEnd: true, attachment: request?.attachment || null,
      childReplies: new Map(), childSelection: 0, saveDraft: drafts.save, navigation: navigation(project),
    };
    const owner = main || pendingMain || threadId === undefined ? view.navigation?.main_thread_id : threadId;
    drafts.restore(view, owner);
    timeline.replaceChildren();
    if (request) view.drafts.set(request.kind || "chat", request.text);
    input.value = view.drafts.get(view.mode) || "";
    setNote("正在读取对话…");
    render(view);
    refresh(view);
  }

  function update() {
    const project = selectedProject();
    panel.hidden = !project;
    if (!project) {
      materials.close();
      drafts.save(view);
      clearTimeout(timer);
      get("-children").hidden = true;
      view = undefined;
      timeline.replaceChildren();
      input.value = "";
      return;
    }
    if (view?.project.id === project.id && view.workspace === workspaceIdentity()) return;
    const state = { project, workspace: workspaceIdentity() };
    let request;
    try { request = JSON.parse(sessionStorage.getItem(key(state))); }
    catch { sessionStorage.removeItem(key(state)); }
    const thread = request ? request.thread_id ?? (request.main ? undefined : null) :
      drafts.selected(state, sessionStorage.getItem(branchKey(state)) || undefined);
    const info = navigation(project);
    const hidden = info?.hidden.includes(thread);
    open(project, hidden && !request ? undefined : thread, request);
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const state = view;
    if (!state || !active(state) || sendButton.disabled) return;
    const kind = state.mode;
    const attachment = projectChatAllowsAttachment(state) ? state.attachment : null;
    const prompt = input.value;
    if (!attachment && materials.command(prompt)) return;
    if (!prompt.trim() && !attachment) {
      setNote(kind === "research" ? "请填写一个公开研究主题。" : "请先写下你的创意或消息。");
      input.focus();
      return;
    }
    if (state.busy || guide.busy()) {
      setNote("正在刷新对话，请稍后发送。");
      return;
    }
    if (new TextEncoder().encode(prompt).byteLength > 8192) {
      setNote("消息不能超过 8 KiB。");
      return;
    }
    const tail = latest(state);
    if (attachment && !prompt.trim()) input.value = "";
    state.request = {
      thread_id: state.threadId || null, previous_operation: tail?.operation_id,
      base_revision: revision(selectedProject()), operation_id: crypto.randomUUID(), text: input.value,
      ...(state.isMain && { main: true }), ...(kind !== "chat" && { kind }),
      ...(attachment && { attachment }),
      ...(kind === "research" && { research_choice: state.research }),
      ...((kind === "chat" || kind === "design") && state.referenceChoice &&
        { skill_reference: state.referenceChoice.operation_id }),
    };
    try {
      sessionStorage.setItem(key(state), JSON.stringify(state.request));
    } catch {
      state.request = null;
      setNote("暂时无法保存待发送的消息。请释放浏览器会话存储空间后重试。");
      return;
    }
    state.attachmentNote = "";
    state.scrollToEnd = true;
    submit(state);
  });

  checkButton.addEventListener("click", () => { if (view?.request) submit(view); });
  replaceButton.addEventListener("click", async () => {
    const state = view;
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
    if (!view || !active(view) || view.request || view.forking) return;
    const id = selector.value;
    open(view.project, id === "main" || id === view.mainThreadId ? undefined : id || null);
  });
  newButton.addEventListener("click", () => {
    if (!view || !active(view) || view.request) return;
    open(view.project, null);
    input.focus();
  });
  more.addEventListener("click", async () => {
    const state = view;
    if (!state?.before || !active(state) || state.busy) return;
    state.busy = true;
    try {
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), thread_id: state.threadId, before: state.before,
      }));
      if (!active(state) || result.thread_id !== state.threadId) return;
      applyHistory(state, result, true);
      render(state, { keepPosition: true });
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.busy = false;
      if (active(state)) refreshSoon(state, 650);
    }
  });
  moreThreads.addEventListener("click", async () => {
    const state = view;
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
    if (!view || !active(view) || !view.isMain) return;
    const skill = projectChatSkillTurn(view);
    if (!skill?.operation_id) return;
    view.referenceChoice = { operation_id: skill.operation_id, title: (skill.text || skill.attachment?.filename || "").trim().replace(/\s+/g, " ").slice(0, 96) };
    focusMode("chat");
  });
  get("-reference-clear").addEventListener("click", () => {
    if (!view || !active(view)) return;
    view.referenceChoice = null;
    render(view);
    input.focus();
  });
  function closeChildren(state) {
    state.childSelection++;
    state.childrenOpen = false;
    render(state);
    get("-children-toggle").focus();
  }

  get("-children-close").addEventListener("click", () => {
    if (view && active(view)) closeChildren(view);
  });
  get("-children-toggle").addEventListener("click", () => {
    const state = view;
    if (!state || !active(state)) return;
    if (state.childrenOpen) {
      closeChildren(state);
      return;
    }
    const turn = projectChatSkillTurn(state);
    const first = projectChildEntries(state)[0];
    if (turn) {
      state.childrenOpen = true;
      render(state);
    } else if (first) openChild(state, first);
  });
  get("-more-children").addEventListener("click", async () => {
    const state = view;
    if (!state?.skillsBefore || !state.threadId || !active(state) || state.childrenLoading) return;
    state.childrenLoading = true;
    try {
      const result = validate(state, await api("/api/projects/chat/history", {
        ...scope(state), thread_id: state.threadId, skills_before: state.skillsBefore,
      }));
      if (!active(state) || result.thread_id !== state.threadId) return;
      state.skillsPaged = true;
      state.skillsBefore = result.skills_before;
      const skills = new Map([...state.skills, ...result.skills].map(skill => [skill.operation_id, skill]));
      state.skills = [...skills.values()];
      childChat.render(state);
    } catch (error) {
      if (active(state)) setNote(error.message);
    } finally {
      state.childrenLoading = false;
    }
  });

  function focusResearch(topic) {
    const project = selectedProject();
    if (!project || !view || view.request) return false;
    if (!view.isMain) open(project, undefined);
    if (!focusMode("research")) return false;
    if (!view.branch && topic && !input.value) input.value = topic;
    drafts.save(view);
    return true;
  }

  function switchMode(state, mode) {
    const previous = state.mode;
    if (previous === mode) return;
    const carry = previous === "chat" && !state.request && !state.drafts.has(mode);
    if (carry) state.drafts.delete(previous);
    else state.drafts.set(previous, input.value);
    if (!carry) input.value = state.drafts.get(mode) || "";
    state.mode = mode;
    if (!state.request) setNote();
  }

  function focusMode(mode) {
    if (!view || !active(view)) return false;
    switchMode(view, mode);
    render(view);
    input.focus();
    return true;
  }

  function focusActivity(task) {
    if (!view || !active(view) || task.project_id !== view.project.id || task.workspace_id !== view.workspace) return false;
    let turn = view.turns.find(item => item.activity?.task_id === task.task_id);
    if (!turn) {
      if (!canAnswerGDSCheckpoint(task)) return false;
      const kind = task.gds.workflow_id === "gds-domain-research" ? "research" : "design";
      turn = view.externalActivity = { kind, activity: task };
    }
    view.childSelection++;
    selectChild(view, turn);
    render(view);
    childChat.focus();
    return true;
  }

  function focusCheckpoint(task) {
    return canAnswerGDSCheckpoint(task) && focusActivity(task);
  }

  const canNavigate = () => Boolean(view && active(view) && !view.request && !view.forking && !view.inFlight);
  function navigate(thread) {
    if (!canNavigate()) return false;
    const info = navigation(view.project);
    if (thread && info && !info.threads.some(item => item.thread_id === thread)) return false;
    const main = info?.main_thread_id || view.mainThreadId;
    const target = thread === main || (!main && !thread && !view.threadId) ? undefined : thread;
    if (target !== view.threadId && thread !== view.threadId) open(view.project, target);
    input.dataset.pointerFocus = "";
    input.focus({ preventScroll: true });
    return true;
  }
  function syncNavigation() {
    if (!canNavigate()) return;
    const info = navigation(view.project);
    if (!info) return;
    if (info.hidden.includes(view.threadId)) open(view.project, info.main_thread_id ? null : undefined);
    else if (view.loaded) render(view);
  }
  return { update, focusResearch, focusCheckpoint, navigate, canNavigate, syncNavigation,
    selectedThread: () => view?.threadId };
}
