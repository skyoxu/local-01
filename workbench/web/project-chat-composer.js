"use strict";

const projectChatAttachmentErrors = {
  unsupported_format: "这里只接受 .txt 纯文本文件。",
  invalid_txt: "无法读取这份 TXT。请选择有文字内容的 TXT 文件。",
  invalid_txt_name: "请选择文件名有效的 TXT。",
  input_too_large: "消息或附件太大。TXT 附件上限为 1 MiB。",
  research_attachment_unsupported: "请直接输入可公开检索的研究主题。",
};

function projectChatAllowsAttachment(state) {
  return state.mode === "chat" || state.mode === "design";
}

function bindProjectChatAttachment(document, current, active, render, prefix = "project-chat") {
  const get = id => document.getElementById(prefix + "-attachment" + id);
  const fileInput = get("-file");
  const chip = get("");
  const name = get("-name");
  const clear = get("-clear");
  const note = get("-note");

  fileInput.addEventListener("change", async () => {
    const state = current();
    const file = fileInput.files[0];
    fileInput.value = "";
    if (!state || !active(state) || !file || state.request || state.attachmentReading ||
        (prefix === "project-chat" && !projectChatAllowsAttachment(state))) return;
    state.attachment = null;
    state.attachmentReading = true;
    state.attachmentNote = "";
    render(state);
    try {
      if (!file.size) throw new Error(projectChatAttachmentErrors.invalid_txt);
      state.attachment = await encodeTxtFile(file, 1024 * 1024, projectChatAttachmentErrors);
    } catch (error) {
      state.attachmentNote = error.message;
    } finally {
      state.attachmentReading = false;
      if (active(state)) render(state);
    }
  });
  clear.addEventListener("click", () => {
    const state = current();
    if (!state || !active(state) || state.request || state.attachmentReading) return;
    state.attachment = null;
    state.attachmentNote = "";
    render(state);
    document.getElementById(prefix + "-text").focus();
  });
  return {
    pick() { fileInput.click(); },
    update(state, allowed) {
      chip.hidden = !allowed || !state.attachment;
      name.textContent = chip.hidden ? "" : "TXT · " + state.attachment.filename;
      clear.disabled = Boolean(state.request || state.attachmentReading);
      note.textContent = allowed ? state.attachmentNote || "" : "";
      note.hidden = !note.textContent;
    },
  };
}
function appendChatAttachment(document, row, attachment, hasText) {
  if (!attachment) return;
  row.children[1].hidden = !hasText;
  const file = document.createElement("p");
  file.className = "project-chat-attachment-receipt";
  file.textContent = "TXT · " + attachment.filename;
  row.append(file);
}

function bindProjectChatComposer(document, selectMode, chooseAttachment) {
  const get = id => document.getElementById("project-chat-" + id);
  const input = get("text");
  // Textareas also match :focus-visible on click. Keep the keyboard ring on the next focus.
  for (const field of [input, get("child-text")]) {
    field.addEventListener("pointerdown", () => { field.dataset.pointerFocus = ""; });
    field.addEventListener("blur", () => { delete field.dataset.pointerFocus; });
  }
  const send = get("send");
  const picker = get("mode-picker");
  const toggle = get("mode-toggle");
  const menu = get("mode-options");
  const upload = get("mode-upload");
  const current = get("mode-label");
  const name = get("mode-name");
  const exit = get("mode-exit");
  const note = get("note");
  const modes = {
    design: { button: get("mode-design"), label: "开始GDD创作", placeholder: "说说你的想法，或选择上方操作" },
    research: { button: get("mode-research"), label: "公开研究", placeholder: "想研究哪款游戏或哪类玩法？可先讨论，确认后再搜索" },
  };
  let selected = "chat";

  function close() {
    menu.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
  }

  toggle.addEventListener("click", () => {
    if (toggle.disabled) return;
    if (!menu.hidden) {
      close();
      return;
    }
    menu.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
    const available = [upload, ...Object.values(modes).map(mode => mode.button)]
      .filter(button => !button.hidden && !button.disabled);
    const selectedButton = modes[selected]?.button;
    (available.includes(selectedButton) ? selectedButton : available[0])?.focus();
  });
  for (const [mode, { button }] of Object.entries(modes)) {
    button.addEventListener("click", () => {
      if (menu.hidden || button.hidden || button.disabled) return;
      close();
      selectMode(mode);
    });
  }
  upload.addEventListener("click", () => {
    if (menu.hidden || upload.disabled) return;
    close();
    chooseAttachment();
  });
  exit.addEventListener("click", () => {
    close();
    selectMode("chat");
  });
  picker.addEventListener("keydown", event => {
    if (event.key !== "Escape" || menu.hidden) return;
    event.preventDefault();
    close();
    toggle.focus();
  });
  const closeOutside = event => {
    if (!menu.hidden && !picker.contains(event.target)) close();
  };
  document.addEventListener("pointerdown", closeOutside);
  document.addEventListener("focusin", closeOutside);

  return {
    close,
    setNote(message = "") {
      note.textContent = message;
      note.hidden = !message;
    },
    update(mode, showResearch, loaded, blocked, canAttach) {
      selected = mode;
      upload.disabled = !canAttach;
      modes.research.button.hidden = !showResearch;
      for (const [kind, { button }] of Object.entries(modes)) {
        button.disabled = !loaded;
        button.setAttribute("aria-pressed", String(kind === mode));
      }
      toggle.disabled = !loaded;
      if (toggle.disabled && !menu.hidden) close();
      send.disabled = blocked;
      current.hidden = mode === "chat";
      const skill = modes[mode];
      const label = skill?.label || "";
      if (name.textContent !== label) name.textContent = label;
      if (skill) exit.setAttribute("aria-label", mode === "design" ? "退出GDD创作" : "退出" + skill.label);
      input.placeholder = skill?.placeholder || "写下你的消息";
    },
  };
}

// AD-8. Older answers are a read-only timeline projection. Never append them to task or model input.
function appendProjectCheckpointRows(document, rows, card, task, state, api, active, scope, render) {
  const cache = state.answerPages ??= new Map();
  const replies = [...(task.replies || [])];
  const key = cursor => JSON.stringify([task.task_id,cursor]);
  let before = task.replies_before;
  const seen = new Set();
  while (before && cache.has(key(before)) && !seen.has(before)) {
    seen.add(before);
    const page = cache.get(key(before));
    replies.unshift(...page.replies);
    before = page.replies_before;
  }
  if (before) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    button.textContent = "查看更早的回答";
    button.addEventListener("click", async () => {
      if (!active(state) || button.disabled) return;
      button.disabled = true;
      try {
        const page = await api(executionEventsRoute, {...scope(state),task_id:task.task_id,answers_before:before});
        if (!active(state) || projectChatSkillTurn(state)?.activity?.task_id !== task.task_id) return;
        if (page.workspace_id !== state.workspace || page.project_id !== state.project.id ||
            page.task_id !== task.task_id || page.answers_before !== before || !Array.isArray(page.replies) ||
            page.replies.length > 12 || page.replies.some(r=>typeof r.text !== "string" || !r.operation_id) ||
            page.replies_before !== null && page.replies_before !== page.replies[0]?.operation_id) throw new Error();
        cache.set(key(before),page);
        state.answerPage = (state.answerPage || 0) + 1;
        render(state);
      } catch {
        button.textContent = "无法核对更早的回答，点击重试";
      } finally { button.disabled = false; }
    });
    rows.push(button);
  }
  for (const reply of replies) {
    if (task.gds?.workflow_id === "gds-domain-research" && typeof reply.prior_response === "string")
      rows.push(projectChatMessage(document, "", reply.prior_response, "assistant"));
    const row = projectChatMessage(document, "创作者", reply.text, "creator");
    row.dataset.operationId = reply.operation_id;
    rows.push(row);
  }
  rows.push(card);
}

async function refreshProjectExternalCheckpoint(api, state, active, scope, validate) {
  const current = state.externalActivity;
  const task = current.activity;
  const response = validate(state, await api(executionEventsRoute, {
    ...scope(state), task_id: task.task_id, cursor: 0,
  }));
  const observed = response.task;
  if (!active(state) || state.externalActivity !== current) return;
  if (observed?.task_id !== task.task_id || observed.gds?.workflow_id !== task.gds.workflow_id ||
      observed.project_id !== task.project_id || observed.workspace_id !== task.workspace_id) {
    throw new Error("步骤状态与对话任务不匹配。");
  }
  if (keepChatReceipt(state, current.activity, observed)) return;
  current.activity = { ...observed, replies: observed.replies ?? task.replies };
  current.discussion = mergeDiscussions(state, current.discussion, response.discussion || []);
}

// OpenCode branches are independent conversations with their own skill tabs (AD-3, AD-4).
function chatThreadOptions(state) {
  const visibleTitles = new Map(state.navigation?.threads.map(item => [item.thread_id, item.title]));
  const options = [new Option(visibleTitles.get(state.mainThreadId) || "项目主对话", state.mainThreadId || "main")];
  if (state.threadId === null) options.push(new Option("新对话", ""));
  const children = new Map();
  const threads = state.threads.filter(t => !state.navigation?.hidden.includes(t.thread_id));
  if (state.branch && !threads.some(row => row.thread_id === state.threadId)) {
    threads.push({ ...state.branch, thread_id: state.threadId });
  }
  const visible = new Set(threads.map(thread => thread.thread_id));
  for (const thread of threads) {
    if (thread.thread_id === state.mainThreadId) continue;
    const parent = thread.parent_thread_id;
    const key = parent && (parent === state.mainThreadId || visible.has(parent)) ? parent : null;
    if (!children.has(key)) children.set(key, []);
    children.get(key).push(thread);
  }
  const visited = new Set();
  function append(id, depth) {
    for (const thread of children.get(id) || []) {
      if (visited.has(thread.thread_id)) continue;
      visited.add(thread.thread_id);
      const prefix = thread.parent_thread_id ? "　".repeat(Math.min(depth, 8)) + "└ " : "";
      const title = (visibleTitles.get(thread.thread_id) || thread.title)?.trim().replace(/\s+/g, " ") || "项目对话";
      options.push(new Option(prefix + title, thread.thread_id));
      append(thread.thread_id, depth + 1);
    }
  }
  if (state.mainThreadId) append(state.mainThreadId, 0);
  append(null, 0);
  return options;
}

// Compact SVG paths adapted from Lucide Copy, GitFork, PanelRight and Check (ISC).
function replyIcon(document, button, label) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const circle = (x, y) => "M" + x + " " + y + "a3 3 0 1 0 6 0a3 3 0 1 0 -6 0";
  path.setAttribute("d", label === "复制"
    ? "M10 8h10q2 0 2 2v10q0 2-2 2H10q-2 0-2-2V10q0-2 2-2ZM4 16q-2 0-2-2V4q0-2 2-2h10q2 0 2 2"
    : label === "打开子会话" ? "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM15 3v18"
    : label === "关闭子会话" ? "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM15 3v18M8 9l3 3-3 3"
    : label === "已复制" ? "M4 12l5 5L20 6"
    : circle(9, 18) + circle(3, 6) + circle(15, 6) + "M18 9v2q0 1-1 1H7q-1 0-1-1V9M12 12v3");
  svg.append(path);
  button.replaceChildren(svg);
  button.title = label;
  button.setAttribute("aria-label", label);
}

function appendReplyTime(document, bar, turn) {
  const instant = new Date(turn.task.updated_utc || "");
  if (!Number.isFinite(instant.getTime())) return;
  const stamp = document.createElement("time");
  stamp.dateTime = instant.toISOString();
  stamp.title = instant.toLocaleString("zh-CN", { hour12: false, timeZoneName: "short" });
  stamp.textContent = instant.toLocaleString("sv-SE", { hour12: false }).slice(0, 16);
  bar.append(stamp);
}

function bindChatBranches(document, api, active, scope, validate, open, render, refreshSoon) {
  const get = id => document.getElementById("project-chat-" + id);
  const note = get("branch-note");
  const parent = get("branch-parent");
  let current;
  const feedback = text => {
    note.textContent = text;
    note.hidden = !text;
  };
  function update(state) {
    if (current !== state) feedback("");
    current = state;
    parent.hidden = !state.branch || Boolean(state.navigation?.hidden.includes(state.branch.parent_thread_id));
    parent.disabled = Boolean(state.request || state.forking);
    if (state.branch?.edition_warning && !note.textContent)
      feedback("仅复制了分支起点前能核实的稿件。请在摘要核对缺少的内容。");
    if (state.branch) parent.title = "分支起点 · " + state.branch.title;
  }
  parent.addEventListener("click", () => {
    if (!active(current) || parent.disabled || !current.branch) return;
    open(current.project, current.branch.parent_thread_id);
  });

  async function branch(state, turn, digest) {
    if (!active(state) || state.forking || api.operation?.role === "observer") return;
    if (!state.loaded || state.request || state.inFlight) return feedback("请等待当前消息处理完再创建分支。");
    if (state.attachmentReading) return feedback("请等 TXT 读取完成后再创建分支。");
    const key = ["local01.fork", state.workspace, state.project.id, state.threadId, turn.operation_id, ...(digest ? [digest] : [])].join(".") + (api.cacheScope || "");
    state.forking = true;
    feedback(digest ? "正在核对结果并创建独立分支…" : "正在核对回复并创建独立分支…");
    render(state);
    try {
      const prior = sessionStorage.getItem(key);
      const operation = prior || crypto.randomUUID();
      sessionStorage.setItem(key, operation);
      const result = validate(state, await api("/api/projects/chat/fork", {
        ...scope(state), thread_id: state.threadId, anchor_operation: turn.operation_id, operation_id: operation,
        ...(digest && {result_digest:digest}),
      }));
      if (result.parent_thread_id !== state.threadId || !result.thread_id || result.thread_id === state.threadId ||
          result.anchor_operation !== turn.operation_id || result.operation_id !== operation || result.result_digest !== digest) {
        throw new Error("分支回执与选择的回复不匹配。");
      }
      sessionStorage.removeItem(key);
      // A running desktop may still return only the fork IDs. Never rename a replayed receipt.
      if (!prior && !result.title && active(state) && typeof studioNavigation === "function") {
        const nav = studioNavigation();
        const row = nav.projects.find(p => p.navigation?.project_id === state.project.id);
        const source = row?.navigation.threads.find(t => t.thread_id === state.threadId);
        if (source && !row.navigation.threads.some(t => t.thread_id === result.thread_id)) {
          const label = source.title?.trim().replace(/\s+/g, " ") ||
            (state.threadId === row.navigation.main_thread_id ? "项目主对话" : "新对话");
          try {
            await nav.edit(row, result.thread_id, "rename", Array.from("分支-" + label).slice(0, 100).join(""));
          } catch {
            if (active(state)) feedback("分支已创建，未能保存名称。可在会话菜单中重命名。");
          }
        }
      }
      if (active(state)) open(state.project, result.thread_id);
    } catch (error) {
      if (!active(state)) return;
      const messages = {
        chat_result_changed: "这份结果已经变化或无法核对，请刷新后重新选择。",
        chat_fork_scope: "请选择已完成的 OpenCode 聊天回复。",
        task_pending: "原会话仍在处理消息，请等它结束再分支。",
        chat_fork_unverified: "无法核对这条回复的原生历史，未打开分支。原对话已保留。",
      };
      feedback(messages[error.code] || (error.status ? error.message : "尚未确认分支。再次点击同一条回复可核对结果。"));
    } finally {
      state.forking = false;
      if (active(state)) {
        render(state);
        refreshSoon(state, 0);
      }
    }
  }

  function actions(state, turn, row, digest) {
    const bar = document.createElement("div");
    bar.className = "chat-reply-actions";
    const button = (label, action) => {
      const control = document.createElement("button");
      control.type = "button";
      replyIcon(document, control, label);
      control.addEventListener("click", action);
      bar.append(control);
      return control;
    };
    const copy = button("复制", async () => {
      try {
        await navigator.clipboard.writeText(turn.reply);
        replyIcon(document, copy, "已复制");
        setTimeout(() => replyIcon(document, copy, "复制"), 1600);
      } catch {
        if (active(state)) feedback("浏览器未允许复制，请选中回复文字复制。");
      }
    });
    if ((digest || turn.task.executor === "opencode") && api.operation?.role !== "observer") {
      const fork = button(digest ? "从这份结果创建分支" : "在新聊天中创建分支", async () => {
        fork.disabled = true;
        try { await branch(state, turn, digest); } finally { fork.disabled = false; }
      });
    }
    appendReplyTime(document, bar, turn);
    row.append(bar);
  }
  return { update, actions };
}
