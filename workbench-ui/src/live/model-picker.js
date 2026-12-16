// ADR-0039. A model choice contains no transport details, depth overrides or credentials.
function bindModelPicker(api, workspace) {
  let catalog, active, opener;
  const remembered = new Map();
  const controls = ["project-chat-send","project-chat-child-send"].map((id,i) => {
    const send = document.getElementById(id);
    const button = document.createElement("button");
    button.type = "button";
    button.id = id + "-model";
    button.className = "ls-model-trigger";
    button.hidden = true;
    button.setAttribute("aria-haspopup","menu");
    button.setAttribute("aria-controls","ls-model-options");
    button.setAttribute("aria-expanded","false");
    button.onclick = () => open(button);
    button.dataset.channel = i ? "子会话" : "主会话";
    const group = document.createElement("span");
    group.className = "ls-model-group";
    send.before(group);
    group.append(button,send);
    return button;
  });
  const panel = document.createElement("div");
  panel.id = "ls-model-options";
  panel.popover = "auto";
  panel.setAttribute("role","menu");
  panel.setAttribute("aria-label","选择模型");
  document.body.append(panel);
  const key = project => "local01.model." + [workspace,project,catalog.mode].join(".");
  function current(project) {
    if (!project || !catalog?.models?.length) return;
    let id = remembered.get(key(project));
    try { id ??= localStorage.getItem(key(project)); } catch {}
    return catalog.models.find(m => m.id === id) || catalog.models[0];
  }
  api.modelChoice = project => {
    const model = current(project);
    return model ? {id:model.id,revision:catalog.revision} : undefined;
  };
  function draw() {
    const model = current(active);
    for (const control of controls) {
      control.hidden = !active || !catalog;
      const name = model?.name || "检查配置";
      const label = document.createElement("span");
      label.textContent = name;
      control.replaceChildren(label);
      control.setAttribute("aria-label",control.dataset.channel + "模型 · " + name);
      control.title = model ? name + " · " + (catalog.mode === "api" ? "API" : "ChatGPT 订阅") +
        " · 思考深度 " + model.reasoningEffort : "请检查本机模型配置";
    }
  }
  function open(button) {
    if (panel.matches(":popover-open")) {
      panel.hidePopover();
      if (button === opener) return;
    }
    opener = button;
    const selected = current(active);
    const header = document.createElement("div");
    header.textContent = catalog.mode === "api" ? "API 模型" : catalog.mode === "subscription" ? "订阅模型" : "模型配置无效";
    panel.replaceChildren(header);
    for (const item of catalog.models) {
      const option = document.createElement("button");
      option.type = "button";
      option.setAttribute("role","menuitemradio");
      option.setAttribute("aria-checked",String(selected?.id === item.id));
      option.textContent = item.name;
      option.title = item.id + " · 思考深度 " + item.reasoningEffort;
      option.onclick = () => {
        remembered.set(key(active),item.id);
        try { localStorage.setItem(key(active),item.id); } catch {}
        panel.hidePopover();
        draw();
        button.focus();
      };
      panel.append(option);
    }
    if (catalog.error) {
      const note = document.createElement("p");
      note.textContent = catalog.mode === "api" ? "请在本机检查 API 地址和密钥。" : "请检查本机 openai.local.json 的模式和模型列表。";
      panel.append(note);
    }
    panel.showPopover();
    button.setAttribute("aria-expanded","true");
    const box = button.getBoundingClientRect();
    panel.style.left = Math.max(8,Math.min(innerWidth-panel.offsetWidth-8,box.right-panel.offsetWidth)) + "px";
    panel.style.top = Math.max(8,box.top-panel.offsetHeight-6) + "px";
    panel.querySelector('[aria-checked="true"]')?.focus({preventScroll:true});
  }
  panel.addEventListener("beforetoggle",event => {
    if (event.newState === "closed") opener?.setAttribute("aria-expanded","false");
  });
  panel.onkeydown = event => {
    const items = Array.from(panel.querySelectorAll("button"));
    if (!items.length || !["ArrowUp","ArrowDown","Home","End"].includes(event.key)) return;
    event.preventDefault();
    const index = items.indexOf(document.activeElement) + (event.key === "ArrowDown" ? 1 : -1);
    items[event.key === "Home" ? 0 : event.key === "End" ? items.length-1 : (index+items.length)%items.length].focus();
  };
  return function show(project, next=catalog) {
    if (active !== project || catalog?.revision !== next?.revision) panel.hidePopover();
    catalog = next;
    active = project;
    api.connectionMode = catalog?.mode;
    draw();
  };
}

function bindLocalLogin(byId,api,workspace,refreshLogin) {
  byId("local01-chatgpt-login").addEventListener("click", async event => {
    const button = event.currentTarget;
    const note = byId("local01-chatgpt-note");
    button.disabled = true;
    note.hidden = false;
    note.textContent = "正在打开 ChatGPT 授权…";
    try {
      const receipt = await api("/api/opencode/login", {});
      if (receipt.workspace_id !== workspace || receipt.status !== "login_window_started") {
        throw new Error("登录窗口回执与当前工作台不匹配。");
      }
      await refreshLogin();
    } catch (error) {
      note.textContent = error.code === "opencode_login_active" ? "请先完成已打开的 ChatGPT 授权窗口。" : error.message;
    } finally {
      button.disabled = false;
    }
  });
}
