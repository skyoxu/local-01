// ADR-0031 / ADR-0035. Render background task receipts alongside conversational child turns.
function bindAgentTabs(document,api,active,get,open,redraw,shown) {
  const panel = get("children");
  const tabs = get("children-list");
  const conversation = get("child-conversation");
  const mechanismPanel = get("mechanism");
  let tabsDisplay;
  let displayedMechanism, tabsMechanism;
  // Task tabs never enter the server's list of addressable conversation turns.
  function restoreMechanism(state) {
    if (!state.loaded || !active(state)) return;
    const progress = document.getElementById("project-flow").readProgress?.(state.project.id);
    const draft = state.guideInputs?.drafts?.find(d=>d.version_id===progress?.version);
    const task = progress?.mechanic?.task;
    const tab = state.mechanismTab;
    if (tab && tab.task!==task && task && tab.version===draft?.version_id && tab.source===draft.source_id)
      state.mechanismTab = {...tab,task};
    else if (tab && ((progress?.version && tab.version!==progress.version) ||
        (task && tab.task && task!==tab.task) || !state.guideInputs?.drafts?.some(d=>d.source_id===tab.source && d.version_id===tab.version))) {
      if (tab.selected) state.childrenOpen = false;
      state.mechanismTab = null;
      state.mechanismRestore = false;
      displayedMechanism = null;
      mechanismPanel.replaceChildren();
    }
    if (state.mechanismTab && !state.mechanismTab.task) return;
    if (!state.mechanismTab && (!draft || !task || state.mechanismRestore===false)) return;
    const key = "local01.mechanism-tab."+JSON.stringify([api.cacheScope,state.workspace,state.project.id,state.threadId]);
    try {
      if (!state.mechanismTab) {
        state.mechanismRestore = false;
        const saved = JSON.parse(sessionStorage.getItem(key));
        if (!saved || saved.task!==task || saved.version!==draft.version_id) return;
        const selected = !state.childSelection && !saved.hidden && saved.selected===true;
        state.mechanismTab = {task,source:draft.source_id,version:draft.version_id,
          filename:draft.filename,selected,hidden:saved.hidden===true};
        if (selected && saved.open) state.rightOpen = state.childrenOpen = true;
      }
      const {task:id,version,selected,hidden} = state.mechanismTab;
      const stamp = JSON.stringify({task:id,version,selected,hidden,open:!!(selected && state.rightOpen && state.childrenOpen)});
      if (state.mechanismStamp!==stamp) sessionStorage.setItem(key,stamp);
      state.mechanismStamp = stamp;
    } catch { /* The live view still works if tab storage is unavailable. */ }
  }
  // Background jobs have a task ID, not a chat operation. Never bind a sibling's
  // draft, discussion, or reply target to this tab.
  function showMechanism(state, tab) {
    if (!active(state) || state.mechanismTab !== tab) return;
    state.childSelection++;
    tab.selected = true;
    tab.hidden = false;
    state.rightOpen = state.childrenOpen = true;
    redraw(state);
    mechanismPanel.querySelector("h4")?.focus({preventScroll:true});
  }
  panel.openMechanics = (state,draft,job) => {
    if (!active(state) || !state.loaded || draft.source_id!==state.guideSource) return;
    const tab = state.mechanismTab = {task:job?.task, source:draft.source_id, version:draft.version_id,
      filename:draft.filename};
    showMechanism(state,tab);
  };
  function renderMechanism(state,tab) {
    if (displayedMechanism === tab) return;
    displayedMechanism = tab;
    const heading = Object.assign(document.createElement("h4"),{textContent:"提取并核对机制",tabIndex:-1});
    const file = Object.assign(document.createElement("p"),{textContent:"设计稿 · "+tab.filename});
    const note = Object.assign(document.createElement("p"),{textContent:"正在读取原任务…"});
    note.setAttribute("role","status");
    const summary = Object.assign(document.createElement("button"),{type:"button",className:"quiet",textContent:"查看本版核验"});
    summary.addEventListener("click",()=>{
      if (!active(state) || tab!==state.mechanismTab || state.guideSource!==tab.source) return;
      globalThis.studioNavigation?.().setRight(true);
      requestAnimationFrame(()=>{
        if (!active(state) || state.guideSource!==tab.source) return;
        const section = document.querySelector(".ls-summary .ls-evidence");
        if (section?.dataset.version!==tab.version) return;
        const details = section.querySelector("[data-mechanisms]");
        if (details) details.open = true;
        (details || section.querySelector("[data-job=mechanics]"))?.scrollIntoView({block:"nearest"});
      });
    });
    mechanismPanel.replaceChildren(heading,file,note,summary);
    if (!tab.task) {
      note.textContent="暂未读到本版机制任务。记录加载后会在此显示。未发起新的提取。";
      return;
    }
    const history = document.getElementById("execution-tasks");
    const currentTab = () => active(state) && displayedMechanism===tab && state.mechanismTab===tab;
    history.mechanicsCard(state.workspace,state.project.id,tab.source,tab.task).then(row=>{
      if (!currentTab()) return;
      if (!row) throw new Error();
      note.remove();
      summary.before(row);
    }).catch(()=>{
      if (currentTab()) note.textContent="无法核对原任务与本版设计稿的对应关系。请重新打开此步骤。";
    });
  }
  function renderTabs(state, entries, selected) {
    const tab = state.mechanismTab;
    const display = JSON.stringify([entries.map(({ external, ...item }) => [external?.task_id, item]), selected, [...state.hiddenChildren],tab?.task,tab?.hidden,tab?.selected]);
    if (display === tabsDisplay && shown()?.state === state && tabsMechanism === tab) return;
    tabsMechanism = tab;
    const items = entries.map((item,index) => {
      const id = item.operation_id || item.external.task_id;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet";
      const label = projectChildLabel(item.kind);
      const subject = item.title.trim().replace(/\s+/g, " ").slice(0, 96);
      button.textContent = subject ? label + " · " + subject : label;
      if (entries.filter(other => other.kind === item.kind && other.title === item.title).length > 1)
        button.textContent += " · " + (item.sequence || id.slice(0, 8));
      button.hidden = state.hiddenChildren.has(id);
      button.title = button.textContent;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-selected", String(id === selected));
      button.setAttribute("aria-controls", "project-chat-child-conversation");
      button.addEventListener("click", () => open(state, item));
      const group = document.createElement("span"), close = document.createElement("button");
      group.hidden = button.hidden;
      group.setAttribute("role","presentation");
      Object.assign(close,{type:"button",className:"quiet child-tab-close",title:"关闭标签",textContent:"×"});
      close.setAttribute("aria-label","关闭标签 · "+button.title);
      close.addEventListener("click", () => tabsDisplay === display && closeChildTab(state,entries,index,open,redraw,active));
      group.append(button,close);
      return group;
    });
    if (tab) {
      const group = document.createElement("span"), button = document.createElement("button");
      group.hidden = button.hidden = !!tab.hidden;
      group.setAttribute("role","presentation");
      Object.assign(button,{type:"button",className:"quiet",textContent:"提取并核对机制",title:"提取并核对机制 · "+tab.filename});
      button.setAttribute("role","tab");
      button.setAttribute("aria-selected",String(tab.selected));
      button.setAttribute("aria-controls",mechanismPanel.id);
      button.addEventListener("click",()=>showMechanism(state,tab));
      const close = Object.assign(document.createElement("button"),{type:"button",className:"quiet child-tab-close",title:"关闭标签",textContent:"×"});
      close.setAttribute("aria-label","关闭标签 · 提取并核对机制");
      close.addEventListener("click",()=>{
        if (!active(state) || state.mechanismTab!==tab) return;
        tab.hidden = true;
        if (tab.selected) {
          tab.selected = false;
          state.childrenOpen = !!projectChatSkillTurn(state) && !state.hiddenChildren.has(projectChildId(projectChatSkillTurn(state)));
        }
        redraw(state);
      });
      group.append(button,close);
      items.unshift(group);
    }
    tabs.replaceChildren(...items);
    tabsDisplay = display;
    if (selected && state.childrenOpen) globalThis.requestAnimationFrame?.(() => {
      if (tabsDisplay === display && !panel.hidden) tabs.querySelector('[aria-selected="true"]')?.parentElement
        ?.scrollIntoView({block:"nearest",inline:"nearest"});
    });
  }
  return state => {
    restoreMechanism(state);
    const tab = state.mechanismTab;
    const viewing = tab?.selected;
    const turn = viewing ? null : projectChatSkillTurn(state);
    const selected = viewing ? "mechanics:"+tab.version : projectChildId(turn);
    const entries = projectChildEntries(state);
    const toggle = get("children-toggle");
    toggle.hidden = !entries.length && !tab;
    panel.hidden = !state.rightOpen || !state.childrenOpen || toggle.hidden;
    conversation.hidden = !!viewing;
    mechanismPanel.hidden = !viewing;
    if (viewing && !panel.hidden) renderMechanism(state,tab);
    else if (displayedMechanism && displayedMechanism!==tab) {
      displayedMechanism = null;
      mechanismPanel.replaceChildren();
    }
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    renderTabs(state,entries,selected);
    return {viewing,turn,selected};
  };
}

// An old job can be outside the most recent execution page. Check its full identity before displaying it.
function bindMechanismHistory(list,api,owner,isCurrent,makeCard) {
  // The right pane uses the same live task and receipt controls, without moving the history row.
  let mechanism;
  const waiting = new Set();
  function settle() {
    for (const resolve of waiting) resolve();
    waiting.clear();
  }
  list.mechanicsCard = async (workspace,project,source,id) => {
    const current = owner();
    // The restored chat can precede the first verified execution snapshot.
    if (current && current.projectId===project && !current.workspaceId) {
      await new Promise(resolve=>{
        const finish = () => { clearTimeout(timer); waiting.delete(finish); resolve(); };
        const timer = setTimeout(finish,15000);
        waiting.add(finish);
      });
    }
    const valid = () => current && current === owner() && isCurrent(current) &&
      current.projectId===project && current.workspaceId===workspace;
    const matches = task => task?.task_id===id && task.project_id===project &&
      task.workspace_id===workspace && task.mechanics?.source_id===source;
    if (!valid()) return;
    if (!current.tasks.has(id)) {
      const data = await api(executionEventsRoute,{...executionScope(current),task_id:id,cursor:0});
      if (!valid() || !matches(data.task)) return;
      checkedExecutionScope(current,data);
      if (!current.tasks.has(id)) current.tasks.set(id,data.task);
    }
    const task = current.tasks.get(id);
    if (!matches(task)) return;
    if (mechanism?.id !== id) mechanism = {id,card:makeCard(current,task,true)};
    mechanism.card.update(task);
    return mechanism.card.row;
  };

  return {
    reset() { mechanism = null; settle(); },
    update(current) {
      if (current.workspaceId) settle();
      if (mechanism && current.tasks.has(mechanism.id)) mechanism.card.update(current.tasks.get(mechanism.id));
    },
    refresh(onlyPillars) { mechanism?.card.refreshSources(onlyPillars); }
  };
}

function appendTaskHeading(document,row,child,title,id,operation) {
  if (child) {
    const identifiers = document.createElement("details");
    identifiers.append(Object.assign(document.createElement("summary"),{textContent:"任务与操作编号"}),
        id,document.createElement("br"),operation);
    row.append(title,identifiers);
  } else row.append(title,document.createElement("br"),id,document.createElement("br"),operation);
}
