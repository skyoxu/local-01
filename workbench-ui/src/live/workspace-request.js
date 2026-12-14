"use strict";

function bindWorkbenchRequest(session) {
  // ADR-0035. A terminal denial retires only this page's paired session.
  const reasons = new Map([
    ["round_ended", "本轮已结束，请重新登录。"],
    ["access_expired", "访问已失效，请重新登录。"],
    ["invitation_required", "邀请访问已失效，请重新登录。"],
    ["not_authenticated", "身份验证已失效，请重新登录。"],
  ]);
  const cleanup = new Set();
  let failure;
  api.onClose = callback => cleanup.add(callback);
  api.close = (code, status = 401) => {
    if (api.closed) return;
    const reason = reasons.has(code) ? code : "not_authenticated";
    failure = Object.assign(new Error(reasons.get(reason)), { code: reason, status });
    api.closed = true;
    delete api.operation;
    try {
      const storage = globalThis.sessionStorage;
      if (storage?.getItem("local01.session") === session) storage.removeItem("local01.session");
    } catch { /* Storage may be blocked. The page still has to close. */ }
    for (const stop of cleanup) {
      try { stop(failure.message); } catch (error) { console.error(error); }
    }
    cleanup.clear();
  };
  // Both Studio and the isolated invitation page use this transport.
  const area = globalThis.document?.getElementById("workspace");
  if (area) api.onClose(message => {
    const byId = name => document.getElementById(name);
    const end = byId("operation-end");
    area.hidden = true;
    area.inert = true;
    delete area.dataset.operation;
    end.hidden = true;
    byId("toggle-sidebar").hidden = true;
    byId("connection").textContent = message;
    for (const dialog of document.querySelectorAll?.("dialog[open]") || []) dialog.close();
  });
  // ADR-0031/35. Only operation labels and scoped status metadata reach the activity panel.
  api.activity = detail => {
    if (!api.closed && area && typeof CustomEvent === "function")
      document.dispatchEvent(new CustomEvent("local01-activity", {detail}));
  };
  return api;

  function operationName(route, input) {
    if (!input || typeof route !== "string") return;
    if (route === "/api/projects") return "新建项目";
    if (route === "/api/opencode/login") return "打开登录窗口";
    if (!route.startsWith("/api/projects/")) return;
    const action = route.slice("/api/projects/".length);
    if (action === "options" && !input.action || action === "interview" && !input.operation_id) return;
    if (action === "navigation") {
      const verb = input.action === "pin" ? (input.value ? "置顶" : "取消置顶") :
        input.action === "rename" ? "重命名" : input.action === "hide" ? "删除" : "";
      return verb && verb + (input.thread_id ? "会话" : "项目");
    }
    if (action === "chat/send") return input.child_task_id ? "提交子会话消息" :
      input.kind === "research" ? "提交公开研究" : input.kind === "design" ? "提交创作任务" : "提交主会话消息";
    if (action === "delivery/select") return input.action === "match" ? "匹配交付产物" : "更新交付选材";
    return ({
      remove:"删除项目", intake:"导入资料", "chat/fork":"创建分支会话", executor:"切换执行器",
      "artifacts/revise":"更新产物", "artifacts/download":"读取下载内容", "artifacts/reuse":"引用产物",
      "delivery/preflight":"提交交付预审", "delivery/confirm":"提交签认决定",
      "execution/run":"提交执行任务", "execution/design-flow":"提交创作任务", "execution/gds-adapter":"提交设计任务",
      "execution/control":"提交任务操作", "execution/resume":"提交子会话回复", "execution/replace-session":"恢复会话",
      "execution/retry-evidence":"提交重新核验", "execution/review-pillars":"提交支柱评审",
      "execution/interview-next":"提交访谈回答", "execution/extract-mechanics":"提交机制提取",
      "execution/check-gdd":"提交设计稿核验", "execution/interview-recovery":"恢复访谈",
      "execution/discard-mechanic-fact":"更新机制依据", "execution/dispose-pillar-finding":"处理支柱建议",
      "handoff/return":"提交退回意见", "handoff/defer":"暂缓处理交付意见",
      interview:"提交访谈", options:"更新项目选项",
    })[action];
  }

  async function api(route, input, options) {
    const label = operationName(route, input);
    if (!label || api.closed) return request(route, input, options);
    const project = input.project_id;
    api.activity({label,project,status:"starting"});
    try {
      const data = await request(route, input, options);
      const mismatch = project && data?.project_id && project !== data.project_id ||
        input.operation_id && data?.operation_id && input.operation_id !== data.operation_id;
      if (!mismatch && route === "/api/projects/chat/send" && input.thread_id === null &&
          !input.child_task_id && data?.turn?.thread_id && data.turn.operation_id === input.operation_id)
        api.activity({project,label:"创建会话",status:"completed",key:"thread:"+data.turn.thread_id});
      const turn = data?.turn;
      if (!mismatch && route === "/api/projects/chat/send" && !input.child_task_id &&
          project && data.project_id === project && turn?.thread_id && (!input.thread_id || turn.thread_id === input.thread_id) &&
          input.operation_id && turn.operation_id === input.operation_id && turn.kind === input.kind &&
          ["design","research"].includes(turn.kind))
        api.activity({project,label:"创建子会话",status:"completed",key:"child:"+turn.operation_id});
      api.activity({label,project:project || data?.project?.id,status:mismatch ? "unknown" : "completed"});
      return data;
    } catch (error) {
      api.activity({label,project,status:error.status >= 400 && error.status < 500 ? "failed" : "unknown"});
      throw error;
    }
  }

  async function request(route, input, { raw = false, signal, keepalive = false } = {}) {
    if (api.closed) throw failure;
    if (typeof route !== "string" || !/^\/api\/[a-z0-9-]+(?:\/[a-z0-9-]+)*$/.test(route)) {
      throw new Error("仅允许访问工作台内部接口。");
    }
    const options = { headers: { Authorization: "Local01Browser " + session }, cache: "no-store",
      redirect: "error", mode: "same-origin", signal };
    if (input !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(input);
      if (keepalive && new TextEncoder().encode(options.body).length < 60000) options.keepalive = true;
    }
    // A separate request may retire this page after dispatch. Its denial is
    // not evidence that this operation failed. Preserve its reconciliation ID.
    function checkReceipt() {
      if (!api.closed) return;
      if (input === undefined) throw failure;
      throw Object.assign(new Error("请重新登录后核对原操作回执。"), {code: "outcome_unknown"});
    }
    let response;
    try { response = await fetch(route, options); }
    catch (error) {
      if (error.name !== "TypeError" || signal?.aborted) throw error;
      checkReceipt();
      const message = input?.operation_id ? "连接中断，操作结果待核对。请勿重复提交。" :
        "暂时无法连接工作台，请检查网络。若持续断开，请从原入口重新登录。";
      throw Object.assign(new Error(message), {code:"connection_interrupted", cause:error});
    }
    checkReceipt();
    if (raw && response.ok) return response;
    let data;
    try {
      if (response.status === 403 && response.text) {
        // The invitation gateway can deny a lost session without a JSON body.
        const body = await response.text();
        data = body.trim() ? JSON.parse(body) : {error: {code: "invitation_required"}};
      } else data = await response.json();
    } catch (error) {
      checkReceipt();
      // An evicted gateway session may have an empty 401 body.
      if (response.status !== 401) throw error;
    }
    checkReceipt();
    if (!response.ok) {
      const code = data?.error?.code;
      // The worker also uses invitation_required for oversized requests (413).
      if (response.status === 401 || (code === "invitation_required" ? response.status === 403 : reasons.has(code))) {
        api.close(code, response.status);
        throw failure;
      }
      const message = {
        artifact_changed: "引用已失效或不适用于当前步骤，草稿已保留。请移除后输入 @ 重新选择。",
        artifact_unavailable: "原件未生成或已失效，请重新选择已核实版本。",
        observer_only: "观察期间可签认和导出，其他操作由主操作人完成。",
        owner_unverified: "请重新登录或配对，再核对签认版本。",
        manual_material_denied: "链接和下载指令不会触发取材。请在设计流程中说明需要查证的公开事实。",
        restricted_request: "已拦截，未发送给模型。请只输入设计内容或研究主题。工作台禁止操作 GitHub、获取程序或压缩包、访问其他目录或删除文件。请在设计流程中说明需要查证的公开事实。",
        browser_scope: "此请求超出工作台范围。请重新打开已授权项目和会话。",
        gds_original_changed: "原件或配套文件已变化。请刷新成果目录，重新核对原文。",
      }[data.error?.code];
      const error = new Error(message || data.error?.message || "工作台无法执行此操作");
      error.code = data.error?.code;
      error.details = data.error?.details;
      error.status = response.status;
      throw error;
    }
    return data;
  }
}

// ADR-0031, ADR-0035. Capture the paired selection, including its generation, before issuing any catalog request.
function bindArtifactCatalog(api, selectedProject, selection, workspace, controls) {
  const project = selectedProject(), epoch = selection(), owner = workspace();
  const current = () => !!project && selection() === epoch && workspace() === owner && selectedProject()?.id === project.id;
  return async (action, fields = {}) => {
    if (!["export", "confirm", "receipt", "preflight", "grill", "question", "grill-recovery", "reconcile", "tree", "select", "list", "read", "download", "revise", "reuse", "prepareValidation"].includes(action)) throw new Error("不支持的成果操作。");
    if (!current()) throw new Error("项目已切换，请重新打开摘要。");
    if (action === "export") {
      // AD-12. The separate generation receipt binds this operation to the immutable ZIP.
      const {signed, generation, operation_id} = fields;
      const scope = {name:project.name, project_id:project.id, operation_id};
      const invalid = () => new Error("交付回执、所选版本或文件不一致。请刷新选材后核对导出记录。");
      if (signed?.status !== "confirmed" || signed.decision !== "H1" || signed.project_id !== project.id ||
          signed.workspace_id !== owner || !/^[a-f0-9]{32}$/.test(signed.snapshot_id)) throw invalid();
      let response;
      try {
        response = await api("/api/projects/delivery/export", {...scope, generation,
          snapshot_id:signed.snapshot_id, export:true}, {raw:true, signal:AbortSignal.timeout(30000)});
      } catch (error) {
        // Only an explicit rejection of the generation request establishes refusal.
        if (current() && [400,403,404,409].includes(error?.status) && typeof error.code === "string")
          throw Object.assign(new Error("导出已拒绝。"), {exportDenial:error.code});
        throw error;
      }
      if (!current()) throw invalid();
      const blob = await verifiedHandoffZip(response, {workspaceId:owner,projectId:project.id}, signed.confirmation_id);
      if (!current()) throw invalid();
      const result = await api("/api/projects/delivery/export-receipt", scope);
      const receipt = result.receipt;
      if (!current() || result.workspace_id !== owner || result.project_id !== project.id ||
          result.operation_id !== operation_id || receipt?.status !== "generated" ||
          receipt.generation !== generation || receipt.operation_id !== operation_id ||
          receipt.sha256 !== response.headers.get("X-Local01-SHA256") || receipt.size_bytes !== blob.size ||
          ["workspace_id","project_id","confirmation_id","snapshot_id","root_id","revision","members_sha256"]
            .some(key => receipt[key] !== signed[key])) throw invalid();
      return blob;
    }
    if (action === "prepareValidation") {
      // Only select the existing GDS controls. Keep drafts and require a separate, explicit submission.
      const { design_id, base_revision, project_id, validation_sha256 } = fields;
      const found = project_id === project.id && selectedProject().design_inputs?.some(input =>
        input.id === design_id && input.revision === base_revision && ["intake", "recovered"].includes(input.kind));
      if (!found || !/^[0-9a-f]{64}$/.test(validation_sha256) || !controls.panels.reveal("workflow") ||
          !await controls.execution.openWorkflow("gds-gdd", "", design_id, validation_sha256) || !current() ||
          document.getElementById("gds-source").value !== design_id) {
        throw new Error("未能锁定旧稿原件。请刷新项目并检查 GDS 工作流。");
      }
      const mode = document.getElementById("gds-mode");
      mode.value = "validate";
      mode.dispatchEvent(new Event("change"));
      mode.focus();
      mode.scrollIntoView({ block: "nearest" });
      return;
    }
    const routes = new Map([["preflight", "delivery/preflight"], ["grill", "interview"],
      ["grill-recovery", "execution/interview-recovery"], ["question", "execution/interview-next"], ["reconcile", "execution/control"]]);
    if (routes.has(action)) {
      const result = await api("/api/projects/" + routes.get(action), {...fields, name:project.name, project_id:project.id});
      if (!current() || (result.project_id && result.project_id !== project.id)) throw new Error("项目已切换，请重新核对。");
      return result;
    }
    const prefix = ["tree","select","confirm","receipt"].includes(action) ? "/api/projects/delivery/" : "/api/projects/artifacts/";
    const data = await api(prefix + action, { ...fields, name: project.name, project_id: project.id });
    if (!current() || data.project_id !== project.id || data.workspace_id !== owner) {
      throw new Error("项目已切换，请重新打开摘要。");
    }
    return data;
  };
}

// ADR-0035. Authenticate before activating any editor or restoring a draft.
async function connectParticipant(api, start, showError) {
  const byId = name => document.getElementById(name);
  const area = byId("workspace");
  const end = byId("operation-end");
  const identity = await api("/api/browser/identity");
  const access = await api("/api/operation");
  if (!["observer", "operator"].includes(access.role)) throw new Error("无法确认本轮访问身份。");
  api.operation = access;
  api.pairedWorkspace = identity.workspace_id;
  const observer = access.role === "observer";
  area.dataset.operation = access.role;
  byId("address").textContent = identity.address;
  byId("connection").textContent = observer ? "只读观察" : access.local ? "已连接 · 本机" : "已连接 · 主操作人";
  if (observer) {
    byId("toggle-sidebar").hidden = true;
    area.hidden = false;
    return;
  }
  end.hidden = false;
  end.addEventListener("click", async () => {
    if (!globalThis.confirm("结束本轮操作？所有页面都需要重新登录，下一轮由首位公网登录者操作，本机不占名额。")) return;
    end.disabled = true;
    try {
      const receipt = await api("/api/operation/end", {action: "end"});
      if (receipt.status !== "ended") throw new Error("未收到本轮结束回执，请先核对状态。");
      api.close("round_ended");
    } catch (error) {
      if (api.closed) return;
      end.disabled = false;
      showError(error);
    }
  });
  await start(identity);
}
