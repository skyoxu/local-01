"use strict";

// ADR-0035. Only the disposable project navigator runs on the invitation host.
(() => {
  const get = id => document.getElementById(id);
  const api = bindWorkbenchRequest(sessionStorage.getItem("local01.session"));
  const list = bindProjectList(document, project => select(project.name, false).catch(showError));
  let root;
  let active = "";
  let sequence = 0;

  function showError() {
    get("app-error").textContent = "验收区暂时不可用，请刷新后重新登录。";
    get("app-error").hidden = false;
  }

  async function scan() {
    const data = await api("/api/projects");
    if (root && data.root_id !== root) throw new Error("Acceptance instance changed.");
    root = data.root_id;
    list.render(data.projects.map(({ name, status }) => ({ name, status })), active, root);
    get("app-error").hidden = true;
    return data.projects;
  }

  async function select(name, create) {
    const version = ++sequence;
    const result = await api(create ? "/api/projects" : "/api/projects/open",
      { root_id: root, name, project_id: null });
    if (version !== sequence) return result.status;
    active = result.project.name;
    get("active-title").textContent = active;
    get("sample").textContent = result.project.sources.map(row => row.text).join("\n") ||
      "这是一个新的临时项目。重新扫描后仍可打开，验收区关闭时清除。";
    await scan();
    return result.status;
  }

  async function start() {
    document.title = document.querySelector("h1").textContent = "GDD 工作台 · 隔离验收区";
    get("connection").textContent = "正在核对受邀身份…";
    get("project-research-options").hidden = true;
    get("project-name").placeholder = "请只使用虚构名称";
    get("new-project-title").textContent = "新建临时测试项目";
    get("scope-note").textContent = "仅供受邀用户扫描、打开和创建测试项目。请勿输入真实资料。这里不会调用模型或访问正式项目。";
    get("toggle-sidebar").addEventListener("click", () => {
      const open = get("workspace").dataset.sidebar === "collapsed";
      get("workspace").dataset.sidebar = open ? "expanded" : "collapsed";
      get("toggle-sidebar").setAttribute("aria-expanded", String(open));
    });
    get("rescan").addEventListener("click", () => scan().catch(showError));
    get("rescan").hidden = false;
    const identity = await api("/api/browser/identity");
    if (identity.address !== location.origin || !["operator", "observer"].includes(identity.role)) {
      throw new Error("Unexpected invitation identity.");
    }
    const observer = identity.role === "observer";
    get("new-project").disabled = get("create-project").disabled = observer;
    if (observer) {
      get("new-project").title = "只读观察期间无法新建项目。";
      get("scope-note").textContent = "只读观察期间可浏览合成样本。只有主操作人可以新建临时项目。";
    } else {
      bindProjectCreation(document, name => select(name, true));
    }
    const projects = await scan();
    get("address").textContent = identity.address;
    get("connection").textContent = (observer ? "只读观察" : "主操作人") + " · 仅合成数据 · 关闭后清除";
    get("workspace").hidden = false;
    const sample = projects.find(row => row.name === "Synthetic Harbor") || projects[0];
    if (sample) await select(sample.name, false);
  }

  start().catch(showError);
})();
