"use strict";

function readInterviewCitation(api, project, citation) {
  const { source_id, source_revision, document_id, sha256, line, start, end, excerpt } = citation;
  return api("/api/projects/execution/gdd-check-original", {
    name: project.name, project_id: project.id, source_id, source_revision, document_id, sha256,
    line, start, end, excerpt,
  });
}

function bindInterviewHistory(document, api, selectedProject, selection) {
  const byId = id => document.getElementById(id);
  const panel = byId("interview-history");
  const list = byId("interview-history-items");
  const detail = byId("interview-history-detail");
  const more = byId("interview-history-more");
  const report = byId("interview-history-message");
  const original = byId("interview-history-original");
  let before = null;
  let cursor = 0;
  let selected = -1;

  function reset() {
    if (selected === selection()) return;
    selected = selection();
    cursor++;
    panel.open = false;
    list.replaceChildren();
    detail.replaceChildren();
    original.hidden = true;
    more.hidden = true;
    report.textContent = "";
    before = null;
  }

  async function query(fields, render) {
    const project = selectedProject();
    if (!project) return;
    const request = ++cursor;
    const epoch = selection();
    report.textContent = "";
    try {
      const result = await api("/api/projects/interview", { name: project.name, project_id: project.id, ...fields });
      if (request === cursor && epoch === selection() && project.id === result.project_id) {
        render(result);
      }
    } catch (error) {
      if (request === cursor && epoch === selection()) report.textContent = error.message;
    }
  }

  function text(tag, content) {
    const element = document.createElement(tag);
    element.textContent = content;
    return element;
  }

  function button(label, click) {
    const control = text("button", label);
    control.type = "button";
    control.addEventListener("click", click);
    return control;
  }

  async function cite(reference) {
    const owner = selectedProject();
    const epoch = selection();
    const request = ++cursor;
    if (!owner) return;
    try {
      const result = await readInterviewCitation(api, owner, reference);
      if (request !== cursor || epoch !== selection() || result.project_id !== owner.id) return;
      original.textContent = result.context.map(row => row.line + "  " + row.text).join("\n");
      original.hidden = false;
    } catch (error) {
      if (request === cursor && epoch === selection()) report.textContent = error.message;
    }
  }

  function card(question, caption) {
    const element = document.createElement("article");
    element.className = "source-card";
    element.append(text("h4", question.decision));
    if (caption) element.append(text("p", caption));
    element.append(text("p", question.impact));
    if (question.suggested_answer) element.append(text("p", "建议答案 · " + question.suggested_answer));
    if (question.answer) element.append(text("p", "你的决定 · " + question.answer));
    for (const chosen of question.related_decisions || []) {
      element.append(text("p", chosen.scope + " · " + chosen.entity + " · " + chosen.choice));
    }
    for (const source of question.sources) {
      element.append(button(source.name + " 第 " + source.line + " 行", () => void cite(source)));
    }
    for (const source of question.original_sources || []) {
      element.append(button("先前原文 · " + source.name + " 第 " + source.line + " 行", () => void cite(source)));
    }
    return element;
  }

  function showRecord(result) {
    const record = result.interview;
    const status = { awaiting_answer: "待答", answered: "已答", deferred: "以后决定", historical: "历史",
      resolved_from_answer: "已有决定" };
    original.hidden = true;
    detail.replaceChildren(text("p", record.source.filename + " v" + record.source.revision
      + " · 三轮已问 " + (record.counts || [0, 0, 0]).join(" / ")));
    for (const question of [...(record.asked || []), ...(record.resolved || []), ...result.historical_results]) {
      detail.append(card(question, "第 " + question.round + " 轮 · " + status[question.status]));
    }
    if (record.closed_attempts?.length) {
      detail.append(text("h4", "已结束的派工尝试"));
      for (const attempt of record.closed_attempts) {
        detail.append(text("p", attempt.task.task_id + " · " + attempt.reason));
      }
    }
    if (record.unresolved?.length) {
      detail.append(text("h4", "待决定事项"));
      for (const question of record.unresolved) detail.append(card(question, ""));
    }
  }

  async function page(append) {
    if (!append) {
      before = null;
      original.hidden = true;
      detail.replaceChildren();
    }
    await query({ before }, result => {
      const entries = result.history.map(entry => {
        const item = document.createElement("li");
        const label = new Date(entry.started_utc).toLocaleString() + " · "
          + entry.source.filename + " · " + entry.scope.map(scope => scope.kind).join(" / ");
        item.append(button(label, () => void query({ history_id: entry.id }, showRecord)));
        return item;
      });
      if (append) list.append(...entries);
      else list.replaceChildren(...entries);
      if (!list.children.length) report.textContent = "还没有访谈记录。";
      before = result.next_before;
      more.hidden = before === null;
    });
  }

  panel.addEventListener("toggle", () => {
    if (panel.open) void page(false);
  });
  more.addEventListener("click", () => void page(true));
  return { reset };
}
