"use strict";

function handoffExportKey(active) {
  return "local01.exported." + active.workspaceId + "." + active.projectId;
}

// Download the validated bytes for one immutable confirmation (AD-5, ADR-0032).
function hasHandoffZipDirectory(bytes) {
  // The handoff writer emits single-disk ZIPs without archive comments.
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const footer = bytes.length - 22;
  const get16 = offset => data.getUint16(offset, true);
  const get32 = offset => data.getUint32(offset, true);
  if (get32(footer) !== 0x06054b50 || get16(footer + 4) !== 0 || get16(footer + 6) !== 0 ||
      get16(footer + 20) !== 0) return false;
  const count = get16(footer + 10);
  const size = get32(footer + 12);
  const directory = get32(footer + 16);
  if (!count || count !== get16(footer + 8) || directory + size !== footer || directory < 30) return false;
  let offset = directory;
  for (let index = 0; index < count; index++) {
    if (offset + 46 > footer || get32(offset) !== 0x02014b50) return false;
    const nameLength = get16(offset + 28);
    const local = get32(offset + 42);
    if (!nameLength || get16(offset + 34) !== 0 || local + 30 > directory || get32(local) !== 0x04034b50) {
      return false;
    }
    const start = local + 30 + get16(local + 26) + get16(local + 28);
    if (start + get32(offset + 20) > directory) return false;
    offset += 46 + nameLength + get16(offset + 30) + get16(offset + 32);
  }
  return offset === footer;
}

async function verifiedHandoffZip(response, active, confirmationId) {
  const headers = response.headers;
  const media = headers.get("Content-Type")?.split(";", 1)[0].trim().toLowerCase();
  const expected = headers.get("X-Local01-SHA256");
  if (media !== "application/zip" || headers.get("X-Local01-Workspace") !== active.workspaceId ||
      headers.get("X-Local01-Project") !== active.projectId ||
      headers.get("X-Local01-Confirmation") !== confirmationId || !handoffReviewId.test(expected)) {
    throw new Error("交付响应的格式、项目、确认 ID 或摘要不匹配。");
  }

  const bytes = new Uint8Array(await response.arrayBuffer());
  if (bytes.length < 22 || bytes[0] !== 80 || bytes[1] !== 75 || bytes[2] !== 3 || bytes[3] !== 4) {
    throw new Error("交付文件缺少有效的 ZIP 文件头。");
  }
  if (!hasHandoffZipDirectory(bytes)) throw new Error("交付 ZIP 的中央目录或结束记录不完整。");
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const actual = Array.from(digest, byte => byte.toString(16).padStart(2, "0")).join("");
  if (actual !== expected) throw new Error("交付文件的 SHA-256 核验失败。");
  return new Blob([bytes], { type: "application/zip" });
}

function saveHandoffZip(document, blob, confirmationId) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "handoff-" + confirmationId + ".zip";
  link.hidden = true;
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
}

function bindHandoffExport(document, api, getScope, isSelected) {
  const input = document.getElementById("handoff-export-id");
  const download = document.getElementById("handoff-export");
  const latestLabel = document.getElementById("handoff-export-latest");
  const status = document.getElementById("handoff-export-status");
  let displayed;

  const latest = active => active?.confirmationBaseline;
  const selectedId = active => input.value.trim() || latest(active)?.confirmation_id || "";
  function note(message = "") {
    status.textContent = message;
    status.hidden = !message;
  }

  function update() {
    const active = getScope();
    if (!displayed || displayed.active !== active) {
      displayed = { active, generation: 0, pending: false };
      input.value = "";
      note();
    }
    const baseline = latest(active);
    const custom = input.value.trim();
    input.placeholder = baseline?.confirmation_id ?? "";
    input.disabled = !active || !isSelected(active);
    download.disabled = input.disabled || displayed.pending || !handoffConfirmationId.test(selectedId(active));
    const named = handoffConfirmationId.test(custom);
    const known = baseline && (!custom || custom === baseline.confirmation_id);
    if (known) {
      latestLabel.textContent = (named ? "指定确认" : "最近 H1") + " · " + baseline.confirmation_id +
        " · 编辑 v" + baseline.project_revision + " · 原稿 v" + baseline.source_revision;
    } else if (named) {
      latestLabel.textContent = "指定确认 " + custom + " · 编辑与原稿版本见包内确认决定 decision.json。";
    } else {
      latestLabel.textContent = custom ? "" : "尚无最近 H1。";
    }
    if (custom && !named) note("请输入回执中的 32 位确认 ID。");
  }

  input.addEventListener("input", () => {
    displayed.generation++;
    note();
    update();
  });
  download.addEventListener("click", async () => {
    const active = getScope();
    const confirmation_id = selectedId(active);
    if (download.disabled || !active || !isSelected(active) || !handoffConfirmationId.test(confirmation_id)) return;
    const entry = displayed;
    const generation = entry.generation;
    const current = () => entry === displayed && entry.generation === generation && isSelected(active) &&
      selectedId(active) === confirmation_id;
    entry.pending = true;
    update();
    note("正在读取并核验 H1 交付包。");
    try {
      const response = await api(handoffRoute + "export", {
        name: active.name, project_id: active.projectId, confirmation_id,
      }, { signal: AbortSignal.timeout(15000), raw: true });
      if (!current()) return;
      const blob = await verifiedHandoffZip(response, active, confirmation_id);
      if (!current()) return;
      saveHandoffZip(document, blob, confirmation_id);
      if (latest(active)?.confirmation_id === confirmation_id) {
        try { writeHandoffStorage(handoffExportKey(active), confirmation_id); } catch { /* Display only. */ }
        document.getElementById("project-flow")?.observe?.({ exported: confirmation_id });
      }
      note("已核验交付包并开始下载 · " + confirmation_id);
    } catch (error) {
      if (current()) note("无法下载此 H1 交付包。 " + error.message);
    } finally {
      if (entry === displayed) {
        entry.pending = false;
        if (entry.generation === generation && !current()) note();
        update();
      }
    }
  });
  return { update };
}
