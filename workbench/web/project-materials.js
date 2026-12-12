"use strict";

// Only an explicit user action can fetch a URL. Never parse model output or uploaded text.
function bindMaterials(document, api, current, active, scope, composer) {
  const get = key => document.getElementById("material-" + key);
  const dialog = get("dialog");
  const input = get("url");
  const result = get("result");
  const preview = get("preview");
  const conflict = get("conflict");
  let operation;
  const errors = {
    material_type: "格式不支持或内容与类型不符。程序、脚本和压缩包不能下载。",
    material_url: "请使用公开 HTTPS 直链。工作台不访问 GitHub、内网、程序或压缩包。",
    material_fetch: "无法读取该链接。请检查网址、网络及站点访问限制。",
    material_redirect: "该网址需要跳转，请直接填写最终的公开 HTTPS 地址。",
    material_size: "文件超出上限。阅读限 2 MiB，下载限 10 MiB。",
    material_changed: "文件已变化或确认已过期，请先检查项目中的两份文件。",
    invalid_name: "请使用文件名有效的资料直链。",
    unsafe_path: "资料目录或文件无法安全访问。",
  };

  function busy(value) {
    input.disabled = value;
    for (const key of ["save", "read", "replace", "keep"]) get(key).disabled = value;
  }
  function show(message) {
    result.textContent = message;
    result.hidden = !message;
  }
  function reset() {
    preview.hidden = conflict.hidden = true;
    preview.textContent = "";
    if (operation) operation.proof = null;
    show("");
  }
  function close() {
    operation = undefined;
    if (dialog.open) dialog.close();
  }
  function open(url = "") {
    const state = current();
    if (!state || !active(state) || dialog.open) return;
    composer.close();
    operation = { state, scope: scope(state) };
    reset();
    busy(false);
    get("project").textContent = state.project.name + " / downloads";
    input.value = url;
    dialog.showModal();
    input.focus();
  }

  async function run(action) {
    const op = operation;
    if (!op || !active(op.state) || input.disabled) return;
    const url = input.value.trim();
    if (!/^https:\/\/\S+$/i.test(url)) {
      show("请粘贴一个公开 HTTPS 链接。");
      return;
    }
    const confirmation = op.proof;
    if (action === "replace" && (!confirmation || !document.defaultView.confirm(
      "确认覆盖「" + confirmation.original + "」？原文件将保留为带 previous 编号的旧版。"))) return;
    reset();
    busy(true);
    show(action === "read" ? "正在读取网页正文…" : "正在处理资料…");
    try {
      const body = { ...op.scope, action, ...(action === "replace" ? { confirmation } : { url }) };
      const reply = await api("/api/projects/materials", body);
      if (operation !== op || !active(op.state)) return;
      if (reply.project_id !== op.scope.project_id) throw new Error("资料回执与当前项目不匹配。");
      if (action === "read") {
        show(reply.truncated ? "仅展示前 24,000 字，未保存文件。" : "已读取，未保存文件。");
        preview.textContent = reply.text;
        preview.hidden = false;
      } else {
        const receipt = "已保存至 downloads/" + reply.file + (reply.previous ? "，旧版为 " + reply.previous : "");
        show(receipt);
        composer.setNote(receipt);
        if (reply.confirmation) {
          op.proof = reply.confirmation;
          get("original").textContent = "原文件「" + op.proof.original + "」未改动。5 分钟内可确认替换。";
          conflict.hidden = false;
          get("keep").focus();
        }
      }
    } catch (error) {
      if (operation === op && active(op.state)) show(errors[error.code] || error.message || "无法确认操作，请先核对下载目录。");
    } finally {
      if (operation === op) busy(false);
    }
  }

  input.addEventListener("input", reset);
  dialog.addEventListener("cancel", close);
  get("close").addEventListener("click", close);
  get("keep").addEventListener("click", close);
  for (const action of ["read", "save", "replace"]) get(action).addEventListener("click", () => run(action));
  document.getElementById("project-chat-mode-material").addEventListener("click", () => open());
  document.getElementById("project-chat-child-material").addEventListener("click", () => open());
  return {
    close,
    command(text) {
      const match = text.trim().match(/^(?:请(?:帮我)?|帮我)?(?:下载|阅读(?:网页)?|打开网页|download|read)\s*[:：]?\s*(https:\/\/\S+)$/i);
      if (!match) return false;
      open(match[1]);
      return true;
    },
  };
}
