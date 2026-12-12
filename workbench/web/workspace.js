"use strict";

// Sidebar state and message row slots adapted from OpenBot (MIT). See OPENBOT.md.
const byId = name => document.getElementById(name);
const session = sessionStorage.getItem("local01.session");
const api = bindWorkbenchRequest(session);
const workspace = byId("workspace");
const selectProgress = bindProjectProgress(document);
const projectList = bindProjectList(document, project => {
  if (project.error) showError(new Error(project.error.message));
  else selectProject(project.name);
}, removeProject);
const maxInputBytes = 1024 * 1024;
const intakeErrors = {
  invalid_chat: "请输入非空的聊天文本。",
  unsupported_format: "请选择扩展名为 .txt 的文件。",
  invalid_txt: "无法读取文字。请使用 UTF-8、GB18030 或带字节顺序标记的 Unicode TXT。",
  input_too_large: "请选择不超过 1 MiB 的输入。",
  project_changed: "项目位置已改变。请重新打开项目后再添加素材。",
  invalid_revision: "请重新打开项目，核对修订后再提交。",
  gdd_edit_source_mismatch: "请重新核对要修订的 GDD 来源。",
  not_authenticated: "请用 Windows 启动器重新连接工作台。",
};
const txtForm = byId("txt-form");
const textSourceForm = byId("text-source-form");
const intakeControls = document.querySelectorAll("#intake textarea, #intake input, #intake button, #intake select");
let activeName = "";
let activeProject = null;
let rootBinding = "";
let scanVersion = 0;
let listedProjects = [];
let navigationTimer;
const projectNavigation = project => project?.id && listedProjects.find(row => row.navigation?.project_id === project.id)?.navigation;
const projectLabel = project => projectNavigation(project)?.title || project?.name;
function refreshNavigation(delay = 250) {
  clearTimeout(navigationTimer);
  navigationTimer = setTimeout(() => scan().catch(showError), delay);
}
let selection = 0;
let projectSelection = 0;
let pendingIntake = null;
let connectedWorkspace = "";
const projectRequest = (name, project_id = null) => ({ name, root_id: rootBinding, project_id });
const selectedProject = () => projectSelection === selection && activeProject?.status === "ready" ? activeProject : null;
const execution = bindExecution(document, api, selectedProject, () => selection,
  state => options.observe(state), () => handoffReview.update(), task => chat.focusCheckpoint(task));
const panels = bindProjectChatPanels(document, selectedProject, execution.observedRevision);
const options = bindProjectOptions(document, api, selectedProject, () => selection, (workflow, ...args) =>
  workflow === "gds-domain-research" ? chat.focusResearch(...args) :
    panels.reveal("workflow") && execution.openWorkflow(workflow, ...args));
const interview = bindInterview(document, api, selectedProject, () => selection);
const handoffReview = bindHandoffReview(document, api, selectedProject, () => selection,
  () => connectedWorkspace, execution.observedRevision);
const chat = bindProjectChat(document, api, selectedProject, execution.observedRevision,
  () => connectedWorkspace, (...args) => panels.reveal("tasks") && execution.openTask(...args),
  projectNavigation, refreshNavigation);

function showError(error) {
  const message = byId("app-error");
  message.textContent = error?.message || "";
  message.hidden = !error;
}

function setSidebar(open) {
  workspace.dataset.sidebar = open ? "expanded" : "collapsed";
  byId("toggle-sidebar").setAttribute("aria-expanded", String(open));
  sessionStorage.setItem("local01.sidebar", workspace.dataset.sidebar);
}

function renderProject(project) {
  const same = project?.id && project.id === activeProject?.id ? activeProject : null;
  const state = newerOptionState(same?.option_state, project?.option_state);
  const merged = project && { ...project, design_inputs: mergeDesignInputs(activeProject, project) };
  if (state) {
    merged.option_state = state;
    merged.revision = Math.max(project.revision, same?.revision ?? 0, state.revision);
    merged.options = { ...project.options };
    for (const [scope, choice] of Object.entries(state.choices)) merged.options[scope] = choice.choice;
  }
  if (same && project?.sources) {
    const bySourceId = new Map(same.sources.map(source => [source.id, source]));
    for (const source of project.sources) bySourceId.set(source.id, source);
    merged.sources = [...bySourceId.values()].sort((left, right) => left.id - right.id);
  }
  activeProject = merged;
  selectProgress(merged, merged && execution.observedRevision(merged), selection);
  chat.update();
  execution.update();
  options.update();
  interview.update();
  handoffReview.update();
  byId("intake").hidden = project?.status !== "ready";
  updateIntakeControls();
  byId("project-view").hidden = project?.status !== "ready";
  panels.update();
  byId("project-summary").hidden = !project;
  byId("active-title").textContent = projectLabel(project) || "选择一个项目";
  byId("active-note").textContent = project ? projectStatusLabels[project.status] || "" : "新建项目，或打开已有项目继续。";
  byId("initialize").hidden = project?.status !== "needs_initialization";
  byId("source-name").textContent = project?.design_source || "暂无 GDD 来源";
  const preview = project?.design_preview;
  const previewPanel = byId("design-preview");
  if (previewPanel.dataset.project !== project?.id) previewPanel.open = false;
  previewPanel.dataset.project = project?.id || "";
  previewPanel.hidden = preview?.status !== "ready";
  byId("design-preview-text").textContent = preview?.text || "";
  const previewStatus = byId("design-preview-status");
  previewStatus.hidden = !preview || preview.status === "ready";
  previewStatus.textContent = preview?.status === "too_large"
    ? "本地文件大于 1 MiB，请直接查看原文件。"
    : "无法读取本地 GDD 文件，请检查文件和权限。";
  byId("summary-project").textContent = projectLabel(project) || "";
  byId("summary-revision").textContent = Number.isInteger(project?.revision)
    ? "v" + execution.observedRevision(project) : "待初始化";

  const rows = [];
  for (const message of project?.messages || []) {
    if (typeof message?.text !== "string") continue;
    const row = document.createElement("article");
    row.dataset.slot = "message";
    row.dataset.align = message.role === "user" ? "end" : "start";
    const content = document.createElement("p");
    content.dataset.slot = "message-content";
    content.textContent = message.text;
    row.append(content);
    rows.push(row);
  }
  for (const source of project?.sources || []) {
    rows.push(renderSource(source, project.revision));
  }
  byId("transcript").replaceChildren(...rows);
}

function renderSource(source, revision) {
  const row = document.createElement("article");
  row.className = "intake-source";
  row.dataset.slot = "card";
  row.dataset.sourceId = source.id;
  row.dataset.disposition = source.disposition;
  const title = document.createElement("h4");
  title.textContent = source.kind === "chat" ? "文字素材" : source.filename;
  const status = document.createElement("p");
  status.className = "secondary source-status";
  if (source.disposition === "competing") {
    status.textContent = `冲突输入 · 基础 v${source.base_revision} · 提交时当前 v${source.revision}`;
  } else {
    const label = source.revision === revision ? "当前修订" : "已保存为";
    status.textContent = `${label} v${source.revision}`;
  }
  const text = document.createElement("pre");
  text.className = "source-text";
  text.textContent = source.text;
  row.append(title, status, text);
  if (source.kind === "txt") row.append(renderSourcePositions(source));
  if (source.diff) {
    const comparison = document.createElement("details");
    comparison.open = true;
    const summary = document.createElement("summary");
    summary.textContent = `比较同一基础修订已保存的 v${source.compared_revision} 与此输入`;
    const diff = document.createElement("pre");
    diff.className = "source-diff";
    diff.textContent = source.diff.length
      ? source.diff.map(line => line.replace(/\r\n$/, " [CRLF]").replace(/\n$/, " [LF]").replace(/\r$/, " [CR]")).join("\n")
      : "两份输入的解码正文相同。";
    comparison.append(summary, diff);
    row.append(comparison);
  }
  return row;
}

function renderSourcePositions(source) {
  const offsets = source.offsets;
  const details = document.createElement("details");
  details.className = "source-positions";
  const summary = document.createElement("summary");
  summary.textContent = `原文位置 · ${source.encoding.toUpperCase()}`;
  const label = document.createElement("label");
  label.textContent = "原文行号 ";
  const line = document.createElement("input");
  line.type = "number";
  line.min = "1";
  line.max = String(offsets.line_starts.length);
  line.value = "1";
  label.append(line);
  const position = document.createElement("p");
  position.className = "source-range";
  position.setAttribute("aria-live", "polite");
  function showPosition() {
    const index = line.valueAsNumber - 1;
    const start = offsets.line_starts[index];
    const end = offsets.line_starts[index + 1] ?? offsets.end;
    position.textContent = start === undefined ? `请输入第 1 至 ${line.max} 行。`
      : `第 ${index + 1} 行的字符偏移为 ${start}–${end}（从 0 开始，末端不含）。`;
  }
  line.addEventListener("input", showPosition);
  showPosition();
  details.append(summary, label, position);
  return details;
}

function updateIntakeControls() {
  const disabled = activeProject?.status !== "ready" || projectSelection !== selection
    || pendingIntake?.selection === selection;
  for (const control of intakeControls) control.disabled = disabled;
}

function showIntake(message, error = false) {
  const status = byId("intake-message");
  status.hidden = !message;
  status.textContent = message || "";
  status.classList.toggle("error", error);
}

async function intakeRetryKey(projectId, payload) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify(payload)));
  const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  return `local01.intakeRetry.${projectId}.${hash}`;
}

async function submitIntake(form, readPayload) {
  if (activeProject?.status !== "ready" || projectSelection !== selection
      || pendingIntake?.selection === selection) return;
  const project = activeProject;
  const baseRevision = execution.observedRevision(project);
  const request = { selection, projectId: project.id };
  const isActive = () => request.selection === selection && activeProject?.id === request.projectId;
  pendingIntake = request;
  updateIntakeControls();
  showIntake("正在保存…");
  let retryKey;
  let receiptIdentity;
  try {
    const payload = await readPayload();
    retryKey = await intakeRetryKey(project.id, payload);
    if (!isActive()) return;
    const metadata = JSON.parse(sessionStorage.getItem(retryKey)) || {
      operation_id: crypto.randomUUID(), base_revision: baseRevision,
    };
    sessionStorage.setItem(retryKey, JSON.stringify(metadata));
    receiptIdentity = metadata;
    const result = await api("/api/projects/intake", { name: project.name, project_id: project.id, ...metadata, ...payload });
    if (result.project_id !== project.id || result.source?.operation_id !== metadata.operation_id
        || result.source.base_revision !== metadata.base_revision || result.source.edit_source_id !== payload.edit_source_id) {
      throw new Error("保存收据与本次提交不匹配。");
    }
    sessionStorage.removeItem(retryKey);
    if (!isActive()) return;
    const sources = [...project.sources.filter(source => source.id !== result.source.id), result.source];
    sources.sort((left, right) => left.id - right.id);
    renderProject({ ...project, sources, design_inputs: result.design_inputs,
      revision: Math.max(project.revision, result.revision) });
    form.reset();
    const message = result.status === "competing" ? "已保留冲突输入。可在素材下查看差异。" : "已保存原始素材。";
    showIntake(message);
    try {
      const latest = await api("/api/projects/open", projectRequest(project.name, project.id));
      if (!isActive()) return;
      if (latest.project.id !== project.id) throw new Error(intakeErrors.project_changed);
      renderProject(latest.project);
    } catch {
      if (isActive()) showIntake(message + " 请重新打开项目以刷新详情。");
    }
  } catch (error) {
    const rejected = error.code && error.status >= 400 && error.status < 500;
    if (receiptIdentity && rejected) sessionStorage.removeItem(retryKey);
    if (!isActive()) return;
    const message = intakeErrors[error.code] || error.message;
    showIntake(receiptIdentity && !rejected ? "未收到保存确认。重试相同输入可核对结果。" : message, true);
  } finally {
    if (pendingIntake === request) pendingIntake = null;
    updateIntakeControls();
  }
}

function clearActiveProject() {
  selection++;
  activeName = "";
  sessionStorage.removeItem("local01.activeProject");
  txtForm.reset();
  textSourceForm.reset();
  showIntake();
  renderProject(null);
}

async function scan() {
  const request = ++scanVersion;
  const data = await api("/api/projects");
  if (request !== scanVersion) return null;
  if ((rootBinding && data.root_id !== rootBinding)
      || (activeName && !data.projects.some(project => project.name === activeName))) clearActiveProject();
  rootBinding = data.root_id;
  listedProjects = data.projects;
  if (listedProjects.some(row => row.navigation?.pending)) refreshNavigation(3500);
  projectList.render(listedProjects, activeName, rootBinding);
  const current = selectedProject();
  if (current) {
    byId("active-title").textContent = byId("summary-project").textContent = projectLabel(current);
    chat.syncNavigation?.();
  }
  byId("list-note").textContent = data.projects.length ? "" : "暂无项目";
  return data.projects;
}

// ADR-0031, ADR-0035. Studio uses the paired controller and cannot supply a filesystem path.
function studioNavigation() {
  const root = rootBinding;
  const available = row => root === rootBinding && listedProjects.some(item =>
    item.name === row.name && item.directory_id === row.directory_id &&
    item.navigation?.project_id === row.navigation?.project_id);
  const stale = "项目列表已变化，请刷新页面。";
  return {
    projects: listedProjects, active: selectedProject()?.id, selectedName: selectedProject()?.name,
    thread: chat.selectedThread(),
    async open(row, thread) {
      if (!available(row)) throw new Error(stale);
      if (row.error) throw new Error(row.error.message);
      const id = row.navigation?.project_id;
      if (!id || selectedProject()?.id !== id) {
        if (!await selectProject(row.name, false, id ?? null)) return;
      }
      const project = selectedProject();
      if (thread === undefined || !project || (id && project.id !== id) || project.name !== row.name) return;
      if (!chat.navigate(thread)) throw new Error("请先核对当前发送的回执，再切换对话。");
    },
    async edit(row, thread, action, value) {
      if (!available(row) || !row.navigation) throw new Error(stale);
      const projectId = row.navigation.project_id;
      if (action === "hide" && selectedProject()?.id === projectId && chat.selectedThread() === thread &&
          !chat.canNavigate()) throw new Error("请先核对当前发送的回执。");
      const receipt = await api("/api/projects/navigation", {
        name: row.name, root_id: root, project_id: projectId, thread_id: thread, action, value,
      });
      if (receipt.project_id !== projectId || root !== rootBinding) throw new Error(stale);
      await scan();
    },
  };
}

async function removeProject(request) {
  showError();
  const display = listedProjects.find(row => row.directory_id === request.directory_id)?.navigation?.title || request.name;
  await api("/api/projects/remove", request);
  if (request.root_id !== rootBinding) return;
  if (activeName === request.name) clearActiveProject();
  try {
    if (await scan()) byId("list-note").textContent = "已移除「" + display + "」";
  } catch (error) {
    showError(error);
  }
}

async function selectProject(name, create = false, expectedId = null, researchAction = "", report = showError) {
  if (!rootBinding) return;
  const request = ++selection;
  chat.update();
  execution.update();
  options.update();
  interview.update();
  handoffReview.update();
  updateIntakeControls();
  showError();
  showIntake();
  try {
    const route = create ? "/api/projects" : "/api/projects/open";
    const payload = projectRequest(name, expectedId);
    if (researchAction) payload[researchAction + "_research"] = true;
    const result = await api(route, payload);
    if (request !== selection) return;
    activeName = result.project.name;
    sessionStorage.setItem("local01.activeProject", JSON.stringify({
      name: activeName, root: rootBinding, id: result.project.id || null,
    }));
    if (result.project.id !== activeProject?.id) {
      txtForm.reset();
      textSourceForm.reset();
    }
    projectSelection = request;
    renderProject(result.project);
    await scan();
    if (request !== selection) return;
    byId("list-note").textContent = result.status === "exists" ? "已打开同名项目" : "";
    return result.status;
  } catch (error) {
    if (request === selection) {
      if (["root_changed", "project_changed", "project_removed"].includes(error.code)) clearActiveProject();
      projectSelection = selection;
      chat.update();
      execution.update();
      options.update();
      interview.update();
      handoffReview.update();
      updateIntakeControls();
      const messages = { invalid_name: "请输入有效的 Windows 项目名，避免使用保留名称、特殊符号或末尾空格和句点。",
        root_changed: "项目目录已改变。请刷新页面并选择项目。",
        project_removed: "该项目已从列表移除，原文件仍在磁盘上。" };
      const message = messages[error.code] || error.message;
      report(new Error(message));
    }
  }
}

let loginCheck = 0;
let loginTimer;
async function refreshLogin() {
  if (!connectedWorkspace) return;
  const check = ++loginCheck;
  const button = byId("local01-chatgpt-login");
  const note = byId("local01-chatgpt-note");
  const receipt = await api("/api/opencode/login").catch(() => null);
  if (check !== loginCheck) return;
  const status = receipt?.workspace_id === connectedWorkspace ? receipt.status : "unknown";
  button.hidden = status === "connected" || status === "pending";
  if (status !== "pending") note.hidden = true;
  if (status === "pending") {
    note.hidden = false;
    note.textContent = "请在授权窗口完成 ChatGPT 登录。";
    clearTimeout(loginTimer);
    loginTimer = setTimeout(refreshLogin, 3000);
  }
}
globalThis.addEventListener?.("focus", refreshLogin);

byId("local01-chatgpt-login").addEventListener("click", async event => {
  const button = event.currentTarget;
  const note = byId("local01-chatgpt-note");
  button.disabled = true;
  note.hidden = false;
  note.textContent = "正在打开 ChatGPT 授权…";
  try {
    const receipt = await api("/api/opencode/login", {});
    if (receipt.workspace_id !== connectedWorkspace || receipt.status !== "login_window_started") {
      throw new Error("登录窗口回执与当前工作台不匹配。");
    }
    await refreshLogin();
  } catch (error) {
    note.textContent = error.code === "opencode_login_active" ? "请先完成已打开的 ChatGPT 授权窗口。" : error.message;
  } finally {
    button.disabled = false;
  }
});

byId("toggle-sidebar").addEventListener("click", () => setSidebar(workspace.dataset.sidebar !== "expanded"));
byId("rescan").addEventListener("click", async () => {
  showError();
  try { await scan(); } catch (error) { showError(error); }
});
bindProjectCreation(document, (name, research, report) => selectProject(name, true, null, research, report),
  () => options.openResearch());
byId("initialize").addEventListener("click", () => selectProject(activeName, true));
textSourceForm.addEventListener("submit", event => {
  event.preventDefault();
  submitIntake(textSourceForm, () => ({ kind: "chat", text: byId("text-source").value }));
});
txtForm.addEventListener("submit", event => {
  event.preventDefault();
  submitIntake(txtForm, () => readDesignTxt(document, maxInputBytes, intakeErrors));
});

async function connect() {
  if (!session) return;
  try {
    const identity = await api("/api/browser/identity");
    connectedWorkspace = identity.workspace_id;
    void refreshLogin();
    byId("address").textContent = identity.address;
    byId("connection").textContent = "本机服务已连接";
    workspace.hidden = false;
    setSidebar(sessionStorage.getItem("local01.sidebar") !== "collapsed");
    const existing = await scan();
    const stored = sessionStorage.getItem("local01.activeProject");
    if (!stored?.startsWith("{")) return;
    const saved = JSON.parse(stored);
    const listedProject = existing?.some(project => project.name === saved.name && !project.error);
    if (saved.root === rootBinding && listedProject) return await selectProject(saved.name, false, saved.id);
    sessionStorage.removeItem("local01.activeProject");
  } catch (error) {
    showError(error);
  }
}

connect();
