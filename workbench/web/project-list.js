"use strict";

const projectStatusLabels = {
  ready: "已就绪", recoverable: "可恢复", needs_initialization: "待初始化", unavailable: "无法读取",
};

function bindProjectList(document, openProject, removeProject) {
  const list = document.getElementById("projects");
  const dialog = document.getElementById("remove-project-dialog");
  const note = document.getElementById("remove-project-note");
  const errorMessage = document.getElementById("remove-project-error");
  const cancel = document.getElementById("cancel-remove-project");
  const confirm = document.getElementById("confirm-remove-project");
  let removal;

  cancel.addEventListener("click", () => dialog.close());
  dialog.addEventListener("cancel", event => {
    if (confirm.disabled) event.preventDefault();
  });
  document.getElementById("remove-project-form").addEventListener("submit", async event => {
    event.preventDefault();
    if (confirm.disabled) return;
    confirm.disabled = cancel.disabled = true;
    errorMessage.hidden = true;
    try {
      await removeProject(removal.request);
      removal.row.remove();
      dialog.close();
      document.getElementById("new-project").focus();
    } catch (error) {
      const stale = ["root_changed", "project_changed", "unknown_project"].includes(error.code);
      errorMessage.textContent = stale ? "项目列表已变化，请取消并重新扫描。"
        : "尚未确认移除。请检查本机连接后重试。";
      errorMessage.hidden = false;
    } finally {
      confirm.disabled = cancel.disabled = false;
    }
  });

  function render(projects, activeName, rootId) {
    const rows = projects.map(project => {
      const row = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "project-row";
      button.dataset.project = project.name;
      button.setAttribute("aria-current", String(project.name === activeName));
      const name = document.createElement("span");
      name.textContent = project.name;
      const status = document.createElement("small");
      status.textContent = projectStatusLabels[project.status] || "";
      button.append(name, status);
      button.addEventListener("click", () => openProject(project));
      row.append(button);
      if (project.directory_id) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "quiet project-remove";
        remove.textContent = "删除";
        remove.setAttribute("aria-label", "删除项目 " + project.name);
        remove.addEventListener("click", () => {
          removal = { row, request: { name: project.name, root_id: rootId, directory_id: project.directory_id } };
          note.textContent = "将「" + project.name + "」从项目列表移除？目录和文件会保留。";
          errorMessage.hidden = true;
          dialog.showModal();
        });
        row.append(remove);
      }
      return row;
    });
    list.replaceChildren(...rows);
  }

  return { render };
}

// Ordered for a delivery. The optional workflows can be started independently.
const projectSteps = [
  ["ideas", "创意发散", "gds-brainstorm-game"],
  ["research", "公开领域研究", "gds-domain-research"],
  ["brief", "游戏简报", "gds-create-game-brief"],
  ["draft", "设计稿（GDD）", "gds-gdd", true],
  ["narrative", "叙事设计", "gds-create-narrative"],
  ["interview", "深入访谈"],
  ["prd", "需求文档（PRD）", "gds-prd"],
  ["rules", "GDD 分层核验", null, true],
  ["mechanics", "提取并核对机制", null, true],
  ["pillars", "评审设计支柱", null, true],
  ["direction", "核对视觉与交互", "gds-ux", true],
  ["review", "审阅交付材料", null, true],
  ["sign", "创作者签认（H1）", null, true],
  ["export", "导出交付包", null, true],
];

function projectProgress(project, { revision, review, checks, interview, tasks = [], exported }) {
  if (project?.status !== "ready") return {};
  const view = review?.project_revision === revision && review.project_id === project.id ? review : null;
  const options = project.option_state;
  const result = {};
  const choicesForTask = window => options?.choices?.[window.scope]?.generation === window.generation &&
    options?.revision === window.revision;
  const busy = new Set(["queued", "starting", "session_ready", "running", "stopping", "awaiting_answer"]);
  const research = options?.research_task;
  if (research?.current && research.status === "completed") result.research = "done";
  for (const task of tasks) {
    if (task.choice_window && choicesForTask(task.choice_window) === false) continue;
    if (task.option_current === false || task.base_revision !== revision) continue;
    const step = projectSteps.find(([, , workflow]) => workflow && workflow === task.gds?.workflow_id);
    const key = task.mechanics ? "mechanics" : task.pillars ? "pillars" :
      task.role === "local01-design-flow" ? "draft" : step?.[0];
    if (!key) continue;
    if (busy.has(task.status)) result[key] = "active";
    else if (task.status === "completed" && !step?.[3] && !task.mechanics && !task.pillars &&
             task.role !== "local01-design-flow" && !result[key]) result[key] = "done";
  }
  const choices = options?.choices;
  if (choices?.research?.choice === "skipped") result.research = "skipped";
  if (choices?.narrative?.choice === "declined") result.narrative = "skipped";
  if (interview?.current_source && interview.revision === revision && interview.project_id === project.id) {
    const status = interview.interview?.status;
    if (status === "completed") result.interview = "done";
    if (status === "active") result.interview = "active";
    if (status === "paused") result.interview = "paused";
  }
  const hasDraft = view?.source || view?.source_choices?.length ||
    project.design_inputs?.some(item => item.revision === revision) ||
    (project.design_preview?.status === "ready" && project.revision === revision);
  if (hasDraft && !result.draft) result.draft = "done";
  const bundle = view?.combination;
  if (!view?.source && checks?.project_id === project.id && checks.project_revision === revision &&
      checks.source_status === "current" && checks.next_action === "review_checks") result.rules = "done";
  if (view?.source && bundle) {
    const blocked = pattern => bundle.blockers.some(item => pattern.test(item.code));
    if (!blocked(/^rule_/)) result.rules = "done";
    if (bundle.mechanics && !blocked(/^mechanic/)) result.mechanics = "done";
    if (bundle.pillars && !blocked(/^pillar/)) result.pillars = "done";
    if (!blocked(/^(visual|interaction)_/)) result.direction = "done";
    if (bundle.ready_for_review && view.review_id) {
      result.review = "done";
      const baseline = view.comparison.baseline;
      if (baseline?.review_id === view.review_id) {
        result.sign = "done";
        if (exported && exported === baseline.confirmation_id) result.export = "done";
      }
    }
  }
  if (!Object.values(result).includes("active")) {
    const next = projectSteps.find(([id, , , required]) => required && !result[id]);
    if (next) result[next[0]] = "active";
  }
  return result;
}

function bindProjectProgress(document) {
  const list = document.getElementById("project-flow");
  let selected, state = {};
  const span = (name, text = "") => {
    const node = document.createElement("span");
    node.className = name;
    node.textContent = text;
    return node;
  };
  const rows = projectSteps.map(([id, title, , required], index) => {
    const row = document.createElement("li");
    row.dataset.step = id;
    row.append(span("flow-icon"), span("flow-required", required ? "*" : ""),
      span("flow-number", String(index + 1) + "."), span("flow-title", title), span("flow-note"));
    return row;
  });
  list.replaceChildren(...rows);
  const labels = { done: "已完成", active: "进行中", skipped: "已跳过", paused: "已暂停", waiting: "待进行" };
  list.observe = changes => {
    Object.assign(state, changes);
    if (!selected) return;
    const progress = projectProgress(selected, state);
    rows.forEach((row, i) => {
      const [id, title, , required] = projectSteps[i];
      const status = progress[id] || "waiting";
      if (row.dataset.status === status) return;
      row.dataset.status = status;
      row.setAttribute("aria-label", [i + 1, title, required ? "必做" : "可跳过", labels[status]].join("，"));
      row.children[4].textContent = ["paused", "skipped"].includes(status) ? labels[status] : "";
    });
  };
  return (project, revision, selection) => {
    if (project?.id !== selected?.id || state.selection !== selection) state = { selection };
    selected = project;
    list.observe({ revision });
  };
}
