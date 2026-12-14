"use strict";

// Only two deliberate clicks can reach an H1 write. Recovery only reads its receipt (AD-5, ADR-0032).
function bindHandoffConfirmation(document, api, getScope, isCurrent, refresh) {
  const byId = id => document.getElementById("handoff-" + id);
  const prepare = byId("prepare");
  const confirm = byId("confirm");
  const recover = byId("confirmation-receipt");
  const operationPicker = byId("confirmation-operation");
  const operationPickerRow = byId("confirmation-operation-row");
  const reopen = byId("prepared-reopen");
  const reset = byId("confirmation-reset");
  const detail = byId("confirmation-reference");
  const incomplete = byId("confirmation-incomplete");
  const status = byId("confirmation-status");
  const comparison = byId("confirmation-changes");
  const rejected = byId("confirmation-rejected");
  const busy = new Set();
  const rejections = new Map();
  let shownRejection;
  let screen;

  const prefix = active => "local01.handoff.h1." + active.workspaceId + "." + active.projectId + ".";
  const preparedKey = active => prefix(active) + "prepared";
  const pendingKey = (active, operation) => prefix(active) + "pending." + operation;
  const project = active => ({ name: active.name, project_id: active.projectId });
  const request = (route, body) => api(handoffRoute + route, body, { signal: AbortSignal.timeout(15000) });

  function read(key) {
    try {
      return JSON.parse(readHandoffStorage(key));
    } catch {
      return null;
    }
  }

  function preparedFor(active) {
    const record = read(preparedKey(active));
    return validHandoffIdentifier(record?.preparation_id, handoffReviewId) &&
      validHandoffIdentifier(record.review_id, handoffReviewId) ? record : null;
  }

  function operationRecords(active) {
    const start = pendingKey(active, "");
    const keys = new Set();
    for (const storage of [() => localStorage, () => sessionStorage]) {
      try {
        const entries = storage();
        for (let index = 0; index < entries.length; index++) {
          const key = entries.key(index);
          if (key?.startsWith(start)) keys.add(key);
        }
      } catch {
        // The tab fallback is available when durable storage is disabled.
      }
    }
    const records = [];
    const damaged = [];
    for (const key of keys) {
      const operation = key.slice(start.length);
      const record = read(key);
      if (!record || !validHandoffIdentifier(operation, handoffOperationId)) continue;
      if (record.operation_id === operation && recoverableHandoffOperation(record)) records.push(record);
      else damaged.push(operation);
    }
    return { records, damaged };
  }

  const waiting = records => records.find(record => !record.released);
  const pendingFor = active => waiting(operationRecords(active).records);
  const chosen = (entry, records) => records.find(record => record.operation_id === entry.recoveryOperation) ??
    waiting(records) ?? records[0];

  function showRejected(active) {
    const rejection = active && rejections.get(prefix(active));
    if (shownRejection === rejection) return;
    shownRejection = rejection;
    rejected.replaceChildren();
    if (!rejection) return;
    const { record, message, details } = rejection;
    const changes = document.createElement("div");
    renderHandoffConfirmationChanges(document, changes, details, record);
    const title = (record.operation_id ? "原签认未通过 · 操作 " + record.operation_id : "原准备未通过") +
      " · 编辑 v" + record.project_revision;
    rejected.append(handoffDetail(document, title,
      handoffText(document, "p", message), handoffText(document, "p", "原审阅 " + record.review_id), changes));
  }

  function state(active) {
    if (screen?.active !== active || !screen) {
      screen = { active, attempted: new Set(), verified: null, stale: null, checkedAbsent: null };
      status.textContent = "";
      comparison.replaceChildren();
    }
    return screen;
  }

  const eligible = view => Boolean(view?.source && view.review_id && view.combination?.ready_for_review === true &&
    view.comparison.baseline?.review_id !== view.review_id);

  function render(active, entry, saved, records) {
    const pending = waiting(records);
    const lookup = chosen(entry, records);
    operationPickerRow.hidden = records.length < 2;
    if (!operationPickerRow.hidden) {
      setHandoffOptions(document, operationPicker, records.map(record => [record.operation_id,
        "编辑 v" + record.project_revision + " · " + record.operation_id]), lookup.operation_id, "选择原签认操作");
    }
    const view = active?.view;
    const blocked = !view || busy.has(active && prefix(active));
    const exact = saved && eligible(view) && sameHandoffPreparation(saved, handoffPreparation(view));
    const verified = saved && saved.preparation_id === entry.verified;
    prepare.disabled = blocked || !eligible(view) || Boolean(saved || pending || entry.stale);
    const unverified = api.operation?.can_confirm !== true;
    document.getElementById("owner-proof-note").hidden = !unverified;
    confirm.disabled = unverified || blocked || !exact || !verified || Boolean(pending || entry.stale);
    reopen.hidden = !saved || verified || Boolean(pending);
    reopen.disabled = blocked;
    recover.hidden = !lookup;
    recover.disabled = blocked;
    reset.hidden = pending ? entry.checkedAbsent !== pending.operation_id :
      !entry.stale && (!saved || Boolean(exact && verified));
    reset.disabled = blocked;
    const reference = record => [
      "所见编辑 v" + record.project_revision + " · 原稿 v" + record.source_revision,
      "审阅 " + record.review_id, "准备记录 " + record.preparation_id,
      "H1 基线 " + (record.baseline_confirmation_id ?? "无"),
    ];
    detail.textContent = [
      ...(saved && saved.preparation_id !== lookup?.preparation_id ? reference(saved) : []),
      ...(lookup ? ["待核对操作 " + lookup.operation_id, ...reference(lookup),
        "换端口后可用同一工作区的 CLI confirmation-receipt，以此操作 ID 和项目 ID " + active.projectId + " 核对。"] : []),
    ].join("\n");
    detail.hidden = !detail.textContent;
    status.hidden = !status.textContent;
    showRejected(active);
  }

  function update(auto = true) {
    const active = getScope();
    const entry = state(active);
    const saved = active && preparedFor(active);
    const { records, damaged } = active ? operationRecords(active) : { records: [], damaged: [] };
    incomplete.textContent = damaged.length ? "这些原操作缺少网页核对字段。可在同一工作区通过 CLI confirmation-receipt，" +
      "使用项目 ID " + active.projectId + " 分别核对以下操作 ID：\n" + damaged.join("\n") : "";
    incomplete.hidden = !damaged.length;
    const pending = waiting(records);
    render(active, entry, saved, records);
    if (!auto || !active?.view || busy.has(prefix(active))) return;
    const reference = pending?.operation_id ?? saved?.preparation_id;
    if (!reference || entry.attempted.has(reference)) return;
    entry.attempted.add(reference);
    return pending ? lookUp(active, entry, pending) : reopenPrepared(active, entry, saved);
  }

  async function run(active, entry, action, handleError) {
    const view = active.view;
    const key = prefix(active);
    if (!view || busy.has(key) || !isCurrent(active, view)) return;
    const current = () => isCurrent(active, view) && screen === entry;
    busy.add(key);
    update(false);
    try {
      await action(current);
    } catch (error) {
      await handleError(error, current(), current);
    } finally {
      busy.delete(key);
      update(false);
    }
  }

  function showPrepared(entry, receipt, record, active, current) {
    if (!current()) return;
    if (!matchHandoffPreparation(receipt, active, record)) throw new Error("准备回执与原审阅不匹配。");
    entry.verified = receipt.preparation_id;
    entry.attempted.add(receipt.preparation_id);
    const exact = eligible(active.view) && sameHandoffPreparation(record, handoffPreparation(active.view));
    status.textContent = exact ? "已核对准备记录。请检查所见组合，再明确决定是否签认 H1。" :
      "已找到原准备记录。当前原稿、证据、基线或资格已变化，请重新审阅。";
    return exact;
  }

  function reopenPrepared(active, entry, record) {
    return run(active, entry, async current => {
      const result = await request("prepared", { ...project(active), preparation_id: record.preparation_id });
      if (showPrepared(entry, result, record, active, current) === false) {
        await showPreparationChanges(active, record, result.portfolio, current);
      }
    }, (error, current) => { if (current) status.textContent = "待核对原准备记录。 " + error.message; });
  }

  function showReceipt(active, entry, record, receipt, current) {
    if (!current()) return;
    if (!matchHandoffReceipt(receipt, active, record)) throw new Error("回执与原签认项目或所见组合不匹配。");
    clearHandoffStorage(pendingKey(active, record.operation_id));
    if (preparedFor(active)?.preparation_id === record.preparation_id) {
      clearHandoffStorage(preparedKey(active));
      entry.verified = null;
    }
    entry.checkedAbsent = null;
    // Block another click on the same open review while its server baseline is loading.
    const view = active.view;
    entry.stale = view.review_id === receipt.review_id ? view : null;
    status.textContent = "H1 已记录 · " + receipt.creator + " · " + receipt.confirmed_utc +
      " · 编辑 v" + receipt.project_revision + " · 原稿 v" + receipt.source.revision +
      " · 快照 " + receipt.snapshot_id + " · 确认 " + receipt.confirmation_id;
    if (entry.stale) {
      return refresh().then(() => {
        if (getScope() === active && active.view?.comparison.baseline?.review_id === receipt.review_id) entry.stale = null;
      });
    }
  }

  async function readOperation(active, record) {
    const result = await request("confirmation-receipt", { ...project(active), operation_id: record.operation_id });
    if (!matchHandoffProject(result, active) || result.operation_id !== record.operation_id) {
      throw new Error("核对响应与原操作不匹配。");
    }
    return result;
  }

  function lookUp(active, entry, record) {
    return run(active, entry, async current => {
      entry.checkedAbsent = null;
      const result = await readOperation(active, record);
      if (!current()) return;
      if (result.status === "confirmed") return showReceipt(active, entry, record, result.receipt, current);
      if (result.status !== "not_registered" || result.receipt !== null) throw new Error("无法核实核对结果。");
      entry.checkedAbsent = record.operation_id;
      status.textContent = record.released ? "服务核对时尚未登记此操作。原操作仍可再次核对。" :
        "服务核对时尚未登记此操作。可以继续核对，或明确返回审阅后重新准备。";
    }, (error, current) => { if (current) status.textContent = "原签认结果仍待核对。 " + error.message; });
  }

  async function showPreparationChanges(active, record, before, current, onLate) {
    try {
      const details = await readHandoffPreparationChanges(request, active, record, before);
      if (current()) renderHandoffConfirmationChanges(document, comparison, details, record);
      else onLate?.(details);
    } catch (error) {
      const message = "暂无法核对当前差异。 " + error.message;
      if (current()) status.textContent += " " + message;
      else onLate?.(undefined, message);
    }
  }

  prepare.addEventListener("click", () => {
    const active = getScope();
    const view = active?.view;
    if (prepare.disabled || !eligible(view) || preparedFor(active) || pendingFor(active)) return;
    const entry = state(active);
    const expected = handoffPreparation(view);
    const { selection, project_revision, ...identity } = expected;
    return run(active, entry, async current => {
      const receipt = await request("prepare", { ...project(active), ...selection, ...identity, base_revision: project_revision });
      if (!current()) return;
      if (!matchHandoffPreparation(receipt, active, expected)) throw new Error("准备回执与所见审阅不匹配。");
      const record = { ...expected, preparation_id: receipt.preparation_id };
      writeHandoffStorage(preparedKey(active), JSON.stringify(record));
      showPrepared(entry, receipt, record, active, current);
    }, (error, onScreen, current) => {
      if (!["review_changed", "review_ineligible", "gds_source_mismatch", "review_evidence_mismatch"].includes(error.code)) {
        if (onScreen) status.textContent = "未能核对或保留准备记录。 " + error.message;
        return;
      }
      if (onScreen) {
        entry.stale = view;
        status.textContent = "请重新审阅后准备签认。 " + error.message;
      }
      return showPreparationChanges(active, expected, handoffObservedPortfolio(view), current, (details, failure) => {
        rejections.set(prefix(active), { record: expected, details, message: [error.message, failure].filter(Boolean).join(" ") });
        if (getScope() === active && entry.stale === view && active.view !== view) {
          entry.stale = null;
          status.textContent = "";
        }
      });
    });
  });

  confirm.addEventListener("click", () => {
    const active = getScope();
    const view = active?.view;
    if (confirm.disabled || !eligible(view) || pendingFor(active)) return;
    const entry = state(active);
    const prepared = preparedFor(active);
    if (!prepared || entry.verified !== prepared.preparation_id ||
        !sameHandoffPreparation(prepared, handoffPreparation(view))) return;
    const operation_id = crypto.randomUUID();
    const record = { ...prepared, operation_id };
    if (!isCurrent(active, view)) return;
    try {
      registerHandoffOperation(pendingKey(active, operation_id), record);
    } catch {
      status.textContent = "无法保留签认操作 ID。请恢复本机浏览器存储后再提交。";
      update(false);
      return;
    }
    entry.attempted.add(operation_id);
    return run(active, entry, async current => {
      const result = await request("confirm", { ...project(active), operation_id, confirmed: true,
        preparation_id: prepared.preparation_id, review_id: prepared.review_id, base_revision: prepared.project_revision });
      if (!current()) return;
      if (!matchHandoffReceipt(result, active, record)) throw new Error("回执与原签认项目或所见组合不匹配。");
      if (result.operation_id === operation_id && result.preparation_id === prepared.preparation_id) {
        return showReceipt(active, entry, record, result, current);
      }
      // A duplicate review can return the original H1. Independently bind that receipt to this new operation.
      const lookup = await readOperation(active, record);
      if (!current()) return;
      const fields = ["confirmation_id", "operation_id", "preparation_id"];
      if (lookup.status !== "confirmed" || !lookup.receipt || fields.some(field => lookup.receipt[field] !== result[field])) {
        throw new Error("原 H1 尚未与本次操作核对一致。");
      }
      return showReceipt(active, entry, record, lookup.receipt, current);
    }, (error, current) => {
      const key = pendingKey(active, operation_id);
      const saved = read(key);
      const exact = saved?.operation_id === operation_id && saved.preparation_id === record.preparation_id &&
        sameHandoffPreparation(saved, record);
      const stale = error.code === "review_changed" && error.details?.preparation_id === record.preparation_id &&
        error.details.previous_review_id === record.review_id;
      const rejected = ["review_ineligible", "review_mismatch", "unknown_prepared_review"].includes(error.code);
      if (exact && (stale || rejected)) {
        clearHandoffStorage(key);
        rejections.set(prefix(active), { record, message: error.message, details: error.details });
        if (current) {
          entry.stale = view;
          status.textContent = "请重新审阅后准备签认。 " + error.message;
        }
      } else if (current) {
        status.textContent = "未收到可核对的 H1 回执。请用原操作 ID 核对。 " + error.message;
      }
    });
  });

  reopen.addEventListener("click", () => {
    const active = getScope();
    const saved = active && preparedFor(active);
    if (saved && !reopen.disabled) return reopenPrepared(active, state(active), saved);
  });
  operationPicker.addEventListener("change", () => {
    state(getScope()).recoveryOperation = operationPicker.value;
    update(false);
  });
  recover.addEventListener("click", () => {
    const active = getScope();
    if (!active || recover.disabled) return;
    const entry = state(active);
    const record = chosen(entry, operationRecords(active).records);
    if (record) return lookUp(active, entry, record);
  });
  reset.addEventListener("click", async () => {
    const active = getScope();
    if (!active || reset.hidden || reset.disabled) return;
    const entry = state(active);
    const pending = pendingFor(active);
    if (pending && pending.operation_id !== entry.checkedAbsent) return;
    try {
      if (pending) {
        writeHandoffStorage(pendingKey(active, pending.operation_id), JSON.stringify({ ...pending, released: true }));
      }
      if (!pending || preparedFor(active)?.preparation_id === pending.preparation_id) {
        clearHandoffStorage(preparedKey(active));
        entry.verified = null;
      }
    } catch {
      status.textContent = "无法保存原操作以供后续核对。";
      update(false);
      return;
    }
    entry.checkedAbsent = null;
    status.textContent = "请核对当前原稿、证据和差异后重新准备。";
    comparison.replaceChildren();
    await refresh();
    if (getScope() === active && active.view) entry.stale = null;
    update();
  });
  return { update };
}
