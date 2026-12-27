"use strict";

// Sidebar state and message row slots adapted from OpenBot (MIT). See OPENBOT.md.
const byId = name => document.getElementById(name);
const session = sessionStorage.getItem("local01.session");
const api = bindWorkbenchRequest(session);
const workspace = byId("workspace");
function showError(error) {
  const message = byId("app-error");
  message.textContent = error?.message || "";
  message.hidden = !error;
}

async function startOperator(identity) {
if (api.operation && !/^[a-f0-9]{64}$/.test(api.operation.storage_id)) throw new Error("无法核对草稿归属，请重新连接。");
api.cacheScope = api.operation ? "." + api.operation.storage_id : "";
const activeKey = "local01.activeProject" + api.cacheScope;
const models = bindModelPicker(api,identity.workspace_id);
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
let activeName = "", activeProject = null;
let rootBinding = "", scanVersion = 0;
let listedProjects = [], navigationTimer;
api.onThreadChange = refreshNavigation;
const projectNavigation = project => project?.id && listedProjects.find(row => row.navigation?.project_id === project.id)?.navigation;
const projectLabel = project => projectNavigation(project)?.title || project?.name;
function refreshNavigation(delay = 250) {
  if (api.closed) return;
  clearTimeout(navigationTimer);
  navigationTimer = setTimeout(() => scan().catch(error => {
    if (!api.closed && listedProjects.some(row => row.navigation?.pending)) refreshNavigation(5000);
    showError(error);
  }), delay);
}
let selection = 0, projectSelection = 0;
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
  projectNavigation, refreshNavigation, () => rootBinding);
if (chat.selectedThread) api.gddThread = () => chat.selectedThread();
function setSidebar(open) {
  workspace.dataset.sidebar = open ? "expanded" : "collapsed";
  byId("toggle-sidebar").setAttribute("aria-expanded", String(open));
  sessionStorage.setItem("local01.sidebar", workspace.dataset.sidebar);
}
function renderProject(project, read) {
  const same = project?.id && project.id === activeProject?.id ? activeProject : null;
  const state = newerOptionState(same?.option_state, project?.option_state);
  const minimum = same ? execution.observedRevision(same) : 0;
  const merged = project && { ...project, design_inputs: mergeDesignInputs(activeProject, project, read, minimum) };
  if (same) merged.revision = Math.max(project.revision, minimum);
  if (state) {
    merged.option_state = state;
    merged.revision = Math.max(merged.revision, state.revision);
    merged.options = { ...project.options };
    for (const [scope, choice] of Object.entries(state.choices)) merged.options[scope] = choice.choice;
  }
  if (same && project?.sources) {
    const bySourceId = new Map(same.sources.map(source => [source.id, source]));
    for (const source of project.sources) bySourceId.set(source.id, source);
    merged.sources = [...bySourceId.values()].sort((left, right) => left.id - right.id);
  }
  activeProject = merged;
  models(merged?.options?.executor === "codex" ? null : merged?.id);
  selectProgress(merged, merged && execution.observedRevision(merged), selection);
  const loaded = chat.update(), epoch = selection;
  if (loaded) loaded.then(() => { if (epoch === selection && !api.closed) execution.update(); });
  else execution.update();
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
  byId("summary-project").textContent = projectLabel(project) || "";
  byId("summary-revision").textContent = Number.isInteger(project?.revision)
    ? "v" + execution.observedRevision(project) : "待初始化";
  renderProjectMaterials(project);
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
  return `local01.intakeRetry.${projectId}.${hash}` + api.cacheScope;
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
    const editChoice = form === txtForm && byId("gdd-edit-source").selectedOptions[0]?.dataset.choice;
    const payload = await readPayload();
    if (payload.edit_source_id && api.gddThread) {
      const item = project.design_inputs.find(i=>i.id===payload.edit_source_id);
      if (item?.thread_id) {
        if (item.thread_id!==api.gddThread()) throw new Error(intakeErrors.gdd_edit_source_mismatch);
        if (!confirm("将用 TXT 修订本会话的 GDD。原核验和机制提取将失效，保存后需重新核验。继续吗？")) return;
        payload.thread_id=item.thread_id;
      }
    }
    retryKey = await intakeRetryKey(project.id, payload);
    if (!isActive()) return;
    if (payload.edit_source_id && (byId("gdd-edit-source").value !== payload.edit_source_id ||
        !currentGddSources(activeProject.design_inputs).some(item =>
          item.id === payload.edit_source_id && gddChoiceKey(item) === editChoice))) {
      throw new Error(intakeErrors.gdd_edit_source_mismatch);
    }
    const metadata = JSON.parse(sessionStorage.getItem(retryKey)) || {
      operation_id: crypto.randomUUID(), base_revision: baseRevision,
    };
    sessionStorage.setItem(retryKey, JSON.stringify(metadata));
    receiptIdentity = metadata;
    const read = beginDesignRead();
    const result = await api("/api/projects/intake", { name: project.name, project_id: project.id, ...metadata, ...payload });
    if (payload.thread_id) {
      if (result.status!=="revised" || result.project_id!==project.id || result.thread_id!==payload.thread_id ||
          result.operation_id!==metadata.operation_id || !result.version_id) throw new Error("修订回执不匹配。");
      sessionStorage.removeItem(retryKey);
      if (!isActive() || api.gddThread()!==payload.thread_id) return;
      form.reset();
      showIntake("已修订当前 GDD，请重新核验。");
      document.dispatchEvent(new CustomEvent("local01-artifacts",{detail:{thread_id:payload.thread_id,kind:"gdd"}}));
      const latest = await api("/api/projects/open", projectRequest(project.name, project.id)).catch(()=>null);
      if (latest && isActive() && latest.project.id===project.id) renderProject(latest.project,read);
      return;
    }
    if (result.project_id !== project.id || result.source?.operation_id !== metadata.operation_id
        || result.source.base_revision !== metadata.base_revision || result.source.edit_source_id !== payload.edit_source_id) {
      throw new Error("保存收据与本次提交不匹配。");
    }
    sessionStorage.removeItem(retryKey);
    if (!isActive()) return;
    const sources = [...project.sources.filter(source => source.id !== result.source.id), result.source];
    sources.sort((left, right) => left.id - right.id);
    renderProject({ ...project, sources, design_inputs: result.design_inputs,
      design_inputs_complete: result.design_inputs_complete, revision: result.revision }, read);
    form.reset();
    const message = result.status === "competing" ? "已保留冲突输入。可在素材下查看差异。" : "已保存原始素材。";
    showIntake(message);
    try {
      const refresh = beginDesignRead();
      const latest = await api("/api/projects/open", projectRequest(project.name, project.id));
      if (!isActive()) return;
      if (latest.project.id !== project.id) throw new Error(intakeErrors.project_changed);
      renderProject(latest.project, refresh);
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
  try { globalThis.localStorage?.removeItem(activeKey); } catch {}
  sessionStorage.removeItem(activeKey);
  txtForm.reset();
  textSourceForm.reset();
  showIntake();
  renderProject(null);
}
async function scan() {
  const request = ++scanVersion;
  const data = await api("/api/projects");
  if (request !== scanVersion) return null;
  models(activeProject?.options?.executor === "codex" ? null : activeProject?.id, data.model_catalog);
  if ((rootBinding && data.root_id !== rootBinding)
      || (activeName && !data.projects.some(project => project.name === activeName))) clearActiveProject();
  rootBinding = data.root_id;
  listedProjects = data.projects;
  if (listedProjects.some(row => row.navigation?.pending)) refreshNavigation(2200);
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
    refresh: scan, projects: listedProjects, active: selectedProject()?.id, selectedName: selectedProject()?.name,
    clearSelection() {
      clearActiveProject();
      // An explicit empty selection overrides automatic resume in this tab only.
      sessionStorage.setItem(activeKey, "none");
      api.recovery?.invalidate();
      projectList.render(listedProjects, activeName, rootBinding);
      showError();
    },
    setRight: chat.setRight, thread: chat.selectedThread(), generation: selection, workspace: connectedWorkspace,
    journalWorkspace: connectedWorkspace + api.cacheScope,
    artifacts: bindArtifactCatalog(api, selectedProject, () => selection, () => connectedWorkspace, { panels, execution }),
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
      if (thread === null) api.activity?.({label:"打开新会话", project:id, status:"completed"});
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
    sessionStorage.setItem(activeKey, JSON.stringify({
      name: activeName, root: rootBinding, id: result.project.id || null,
    }));
    try { globalThis.localStorage?.setItem(activeKey, sessionStorage.getItem(activeKey)); } catch {}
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

let loginCheck = 0, loginTimer;
async function refreshLogin() {
  if (!connectedWorkspace || api.closed) return;
  const check = ++loginCheck;
  const button = byId("local01-chatgpt-login");
  const note = byId("local01-chatgpt-note");
  const receipt = await api("/api/opencode/login").catch(() => null);
  if (check !== loginCheck) return;
  const status = receipt?.workspace_id === connectedWorkspace ? receipt.status : "unknown";
  button.hidden = status === "connected" || status === "pending";
  if (status !== "pending") note.hidden = true;
  if (status === "api_configured" || status === "config_error") {
    button.hidden = true;
    note.hidden = status === "api_configured";
    if (!note.hidden) note.textContent = "模型配置无效，请在主机检查 openai.local.json 后刷新。";
  }
  if (status === "pending") {
    note.hidden = false;
    note.textContent = "请在授权窗口完成 ChatGPT 登录。";
    clearTimeout(loginTimer);
    loginTimer = setTimeout(refreshLogin, 3000);
  }
}
const onFocus = () => { refreshLogin(); refreshNavigation(); };
globalThis.addEventListener?.("focus", onFocus);
api.onClose?.(() => {
  loginCheck++;
  clearTimeout(loginTimer);
  clearTimeout(navigationTimer);
  globalThis.removeEventListener?.("focus", onFocus);
});

bindLocalLogin(byId,api,identity.workspace_id,refreshLogin);

byId("toggle-sidebar").addEventListener("click", () => setSidebar(workspace.dataset.sidebar !== "expanded"));
byId("rescan").addEventListener("click", async () => {
  showError();
  try { await scan(); } catch (error) { showError(error); }
});
bindProjectCreation(document, (name, research, report) => selectProject(name, true, null, research, report));
byId("initialize").addEventListener("click", () => selectProject(activeName, true));
textSourceForm.addEventListener("submit", event => {
  event.preventDefault();
  submitIntake(textSourceForm, () => ({ kind: "chat", text: byId("text-source").value }));
});
txtForm.addEventListener("submit", event => {
  event.preventDefault();
  submitIntake(txtForm, () => readDesignTxt(document, maxInputBytes, intakeErrors));
});

globalThis.studioNavigation = studioNavigation;
connectedWorkspace = identity.workspace_id;
void refreshLogin();
workspace.hidden = false;
setSidebar(sessionStorage.getItem("local01.sidebar") !== "collapsed");
const existing = await scan();
if (api.operation) {
  api.recovery = conversationRecovery(api, () => rootBinding, existing || []);
  const last = api.recovery.last();
  if (last && sessionStorage.getItem(activeKey) !== "none") return selectProject(last.name, false, last.navigation.project_id);
}
let stored = sessionStorage.getItem(activeKey);
try { stored ??= globalThis.localStorage?.getItem(activeKey); } catch {}
if (!stored?.startsWith("{")) return;
const saved = JSON.parse(stored);
const listedProject = existing?.some(project => project.name === saved.name && !project.error);
if (saved.root === rootBinding && listedProject) return await selectProject(saved.name, false, saved.id);
sessionStorage.removeItem(activeKey);
}

if (session) connectParticipant(api, startOperator, showError).catch(showError);
