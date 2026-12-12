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
    design: { button: get("mode-design"), label: "设计流程", placeholder: "写下想交给设计流程的任务" },
    research: { button: get("mode-research"), label: "公开研究", placeholder: "输入一个可公开检索的研究主题" },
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
      if (skill) exit.setAttribute("aria-label", "退出" + skill.label);
      input.placeholder = skill?.placeholder || "写下你的消息";
    },
  };
}

function appendProjectCheckpointRows(document, rows, card, task) {
  for (const reply of task.replies || []) {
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
  current.activity = { ...observed, replies: task.replies };
  current.discussion = response.discussion || [];
}
