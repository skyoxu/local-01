"use strict";

// AD-6, ADR-0035. Keep the exact browser draft until acknowledged. Never mix its label into a public topic.
function projectArtifactRequest(request) {
  if (!["design", "research"].includes(request.kind)) return request;
  const lines = request.text.split("\n");
  const isName = line => /^\s*(?:文件名|filename)\s*[:：]/i.test(line);
  const names = lines.filter(isName);
  if (!names.length) return request;
  const filename = names.length === 1 ? names[0].replace(/^[^:：]*[:：]/, "").trim() : "";
  const text = lines.filter(line => !isName(line)).join("\n");
  if (!filename || (!text.trim() && !request.attachment)) {
    throw Object.assign(new Error("请写下任务正文，并只用一行指定 .md 文件名。"),
      { status: 400, code: "invalid_artifact_request" });
  }
  return { ...request, text, artifact_filename: filename };
}

function matchesProjectArtifactRequest(request, turn) {
  const payload = projectArtifactRequest(request);
  return turn.text === payload.text && turn.artifact_filename === payload.artifact_filename;
}

function projectArtifactMessage(error) {
  if (error.code === "brief_topic_required") return "请在简报请求中指出报告里的具体主题，或取消这条引用。";
  if (error.code === "artifact_name_conflict") return "文件名已被占用或保留，请换一个 .md 文件名。尚未派工。";
  if (error.code === "invalid_name") return "请填写有效的 .md 文件名，不要包含路径。尚未派工。";
  return error.code === "invalid_artifact_request" ? error.message : "";
}

// AD-9, ADR-0035. This only selects the existing design route. The service checks the original turn.
function projectMaterialQuestion(text) {
  const question = text.replace(/https?:\/\/[^\s<>"'，。！？；、）】]+/gi, " ").normalize("NFKC").trim().replace(/^[,;:、。]+\s*/u, "");
  return question.length >= 6 &&
    !/下[载載]|另存为|打开网页|保存链接|执行命令|^(?:讨论|聊聊|先聊|先讨论|let['’]s\s+talk\b)|\b(?:download|wget|curl|discuss|save as|open url)\b/i.test(question) &&
    !/(?:不要|无需|不能|禁止|并非|不需|不用|别|不必|不得|不)[^。！？\n]{0,16}(?:查|访问|核|上网|读取|联网|获取)|\b(?:never|do not|don['’]t|no need to)\s+(?:look|check|read|fetch|verify|access)/i.test(question) &&
    /公开|公共资料|官方|权威|(?:国际|行业|国家|外部)标准|https?:\/\/|\b(?:public|official|published|external)\b|(?<![a-z0-9])(?:wcag|rfc|iso)(?![a-z])/i.test(text) &&
    /查证|核实|核对|查阅|查找|查一下|[?？]|\b(?:verify|check|confirm|compare)\b|^(?:请问|什么|如何|哪[一项些种]|(?:what|which|how|does|is|are)\b)|(?:多少|是什么|是否适用|有哪些)[。！.\s]*$/i.test(question);
}

// Only display service receipts, never interpret a URL in a creator message, native response or excerpt.
function projectMaterialReceipt(document, turn) {
  const item = turn.material;
  const refusal = {
    no_authorized_source: "没有可用于这项查证的来源。请说明要核实的事实和对应的公开出处。",
    material_url: "该来源不在允许访问的公开 HTTPS 范围内。",
    material_size: "资料超过大小限制。阅读上限为 2 MiB，留档上限为 10 MiB。",
    material_redirect: "该来源需要跳转，工作台不会跟随跳转。",
    material_type: "来源内容或文件类型不符合资料限制。",
    invalid_name: "来源没有可安全留档的文件名。",
  };
  let text = "无法确认查证或保存结果。请核对原任务与项目的 downloads 目录，未重新获取。";
  if (item.outcome === "refused") text = "查证被拒绝。" + (refusal[item.reason] || "请检查公开来源。") + "未保存文件。";
  else if (item.outcome === "failed") text = "获取失败。公开来源暂时无法读取，请核对网址和网络。未保存文件。";
  else if (item.outcome === "unverified") text = "在可读范围内没有找到相关依据。未保存文件。\n来源 " + item.source;
  else if (item.outcome === "read" || item.outcome === "saved") {
    const result = item.outcome === "read" ? "仅读取，未保存文件。" : "已保存至项目 downloads/" + item.file;
    text = "相关原文「" + item.excerpt + "」\n来源 " + item.source + "\n" + result;
  } else if (item.outcome === "binary") {
    text = "已留档，文件内容及其与问题的关联尚未核实。\n来源 " + item.source +
      "\n已保存至项目 downloads/" + item.file + "（" + item.bytes + " 字节）";
  }
  const row = projectChatMessage(document, "公开资料核对", text, "assistant");
  row.dataset.materialOutcome = item.outcome;
  appendReplyTime(document, row, turn);
  return row;
}
