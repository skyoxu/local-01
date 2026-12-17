"use strict";

// AD-9 / ADR-0035. A local guide activity never creates a model turn, task or design source.
function orientationTopics(text) {
  if (typeof text !== "string" || !text || text.length > 160) return;
  const parts = text.normalize("NFKC").toLowerCase().replace(/你是谁(?=你)/g, "你是谁,").trim().split(/[，,。.!！?？、;；\n]+/).map(s=>s.trim()).filter(Boolean);
  const topics = new Set();
  for (const part of parts) {
    const q = part.replace(/^(?:你好|您好|嗨|hello\b|hi\b)?\s*(?:请问|麻烦你|请你|请|能不能|可以|帮我|能否|please\b)?\s*/, "")
      .replace(/\s*(?:呢|啊|呀|吧|吗|嘛|谢谢)$/, "").trim();
    if (!q) continue;
    if (/^(?:你是谁|你是什么(?:助手|系统|工具|平台|软件)?|(?:你)?(?:做个|来个|做一下)?自我介绍|(?:你)?介绍(?:一下|下)?(?:你自己|自己|你|这个工作台|这个系统)|你是(?:用来)?(?:干|做)什么的|who are you|introduce yourself|tell me about yourself)$/.test(q)) topics.add("identity");
    else if (/^(?:你(?:都)?(?:可以|能|能够|会)(?:为我|帮我|帮助我|给我)?(?:做|干|提供)?(?:些|点)?什么(?:工作|事情|事|帮助|功能)?|(?:你|这里|这个工作台|这个系统|你们)(?:都)?有(?:哪些|什么)(?:功能|能力|用途|技能)|(?:你的)?(?:功能|能力)(?:介绍|有哪些|是什么)|what can you do(?: for me)?|how can you help(?: me)?)$/.test(q)) topics.add("capabilities");
    else if (/^(?:(?:我|我们|新手)?(?:应该|该|要|可以)?(?:如何|怎么|怎样)(?:才能|能|来)?(?:开始(?:我的工作|工作|使用|设计|做游戏|项目|创作|一个项目|这个项目)?|上手|入门|使用(?:你|这个系统|这个工作台)?|用你|和你(?:配合|合作))|(?:我|我们)?(?:应该|该|要)?从(?:哪里|哪儿|哪|何处)开始|(?:我|我们)?(?:的)?第一步(?:该|要|应该)?(?:做什么|是什么|怎么做)|(?:我)?不知道(?:怎么|如何|从哪里)开始|带我入门|新手引导|how (?:do|can|should) (?:i|we) (?:get started|start(?: working)?|use this)|where (?:do|should) i start)$/.test(q)) topics.add("start");
    else if (/^(?:你(?:是)?(?:如何|怎么|怎样)工作(?:的)?|(?:你的|这里的|整个|这个项目的)?(?:工作|设计|创作)流程(?:是什么|是怎样的|有哪些步骤|介绍|怎么走)|how (?:does this|do you) work)$/.test(q)) topics.add("process");
    else return; // Quoted dialogue, mixed requests and concrete design questions keep their original route.
  }
  return topics.size ? topics : undefined;
}

function orientationAnswer(topics, stage, recommendResearch) {
  const guide = {
    identity: "我是 Local 01 的游戏设计助手。你可以带着一个模糊的点子来，我会通过提问帮你把它变成能试玩、能验证的设计。",
    capabilities: "我能陪你发散玩法、比较方案、梳理玩家目标和核心循环，也能帮你整理简报、写设计稿，检查机制、叙事和视觉交互是否一致。",
    process: "先用游戏简报确定玩家和目标体验，再把玩法写进设计稿，检查机制、视觉和交互，需要时补充叙事。最后在摘要里选定版本、做交付预审，等你亲自确认后再导出。",
    research: "建议先进行公开研究。从加号选择「公开领域研究」，例如「同类解谜游戏如何教玩家理解规则」。只写适合公开检索的内容，也可以跳过，直接讨论。",
    topic: "尚未启动新的公开研究。你想研究哪款游戏或哪类玩法，想弄清什么问题？例如「推箱子的关卡难度如何递进」。可先讨论细节，确认主题后才会搜索。",
    start: "可以直接讨论想法，例如「我想做一个用潮汐移动箱子的解谜游戏」。想法明确后，输入「创建简报」。你的游戏里，玩家最有成就感的一刻是什么？",
    brief: "项目里已有游戏简报。可以先讨论你想改的部分，或选定一版简报，输入「生成 GDD」。你想先验证哪条玩法？",
    draft: "项目里已有设计稿。可以先选定要继续的版本，再输入「核对视觉与交互」，或告诉我最想验证的机制。你担心玩家在哪一步遇到困难？",
  };
  const answer = [];
  if (topics.has("identity") || topics.has("capabilities")) answer.push(guide.identity, guide.capabilities);
  if (topics.has("process") || topics.has("start")) answer.push(guide.process);
  if (recommendResearch) answer.unshift(guide.research);
  answer.push(guide[stage] || guide.start);
  return answer.join("\n\n");
}

function answerOrientation(state, text, input, focusMode, notice) {
  if (!["chat","design","research"].includes(state.mode) || !state.loaded || state.attachment || state.referenceChoice ||
      state.pins.get(state.mode)?.length || state.request || state.inFlight || state.record?.dispatch) return false;
  const topics = orientationTopics(text);
  if (!topics) return false;
  const stage = state.mode === "research" ? "topic" : state.guideInputs?.drafts?.some(d=>d.ready) ? "draft" : state.guideInputs?.briefs?.length ? "brief" : "start";
  delete state.deliveryAnswer;
  notice.textContent = "";
  const entry = {question:text.trim(), stage, research:stage !== "topic" && state.needsResearch, after:state.turns.at(-1)?.operation_id || ""};
  state.orientation = [...(state.orientation || []).slice(-7), entry];
  state.display = null;
  state.scrollToEnd = true;
  state.drafts.delete(state.mode);
  input.value = "";
  focusMode(stage === "topic" ? "research" : "design");
  state.saveDraft(state);
  return true;
}

function appendOrientations(document, state, rows, scope) {
  if (!state.loaded) return;
  const key = "local01.orientation." + JSON.stringify([scope, state.workspace, state.project.id,
    state.threadId === undefined ? "" : state.threadId]);
  try {
    if (state.orientation === undefined) {
      const saved = state.threadId !== null && JSON.parse(sessionStorage.getItem(key) || "[]");
      state.orientation = Array.isArray(saved) ? saved.slice(-8) : [];
    }
    if (state.orientation.length && state.threadId !== null) {
      sessionStorage.setItem(key, JSON.stringify(state.orientation));
      if (state.orientationKey && state.orientationKey !== key) sessionStorage.removeItem(state.orientationKey);
    }
    state.orientationKey = key;
  } catch { /* In-memory guidance remains usable without browser storage. */ }
  for (const entry of state.orientation || []) {
    if (typeof entry?.question !== "string" || !["start","brief","draft","topic"].includes(entry.stage)) continue;
    const topics = orientationTopics(entry.question);
    if (!topics) continue;
    const index = entry.after ? rows.findIndex(row=>row.dataset.operationId === entry.after) : -1;
    if (entry.after && index < 0) continue;
    const next = rows.findIndex((row,i)=>i>index && row.dataset.operationId);
    const reply = projectChatMessage(document, "入门指南", orientationAnswer(topics, entry.stage, entry.research === true), "assistant");
    reply.setAttribute("role","status");
    rows.splice(next<0 ? rows.length : next, 0, projectChatMessage(document,"创作者",entry.question,"creator"), reply);
  }
}

// Read-only status questions must never become research topics or checkpoint answers.
function asksProjectProgress(text) {
  const query = text.trim().toLowerCase().replace(/[。？?！!]+$/u,"").replace(/\s+/g," ");
  if (!query || query.length > 150) return false;
  const parts = query.replace(/^(?:请问|请告诉我|麻烦问下|我想知道|告诉我)[，, ]*/,"").split(/[，,、。？！?!；;]+/);
  return parts.every(raw => {
    const part = raw.trim();
    if (/^(?:what(?:'s| is) (?:next|(?:the |our )?(?:current |project )?(?:progress|status|stage))|where are we|what (?:stage are we (?:at|in)|should (?:i|we) do next))$/i.test(part)) return true;
    const q = part.replace(/\s/g,"")
      .replace(/^(?:那么|那|我们|我|现在|当前|目前|这个项目|本项目|项目|工作流|流程|整体|的|已经|处于|到了|在|是|查看|查询|看看|看一下)+/,"")
      .replace(/[了呢呀啊吗吧]+$/,"");
    return /^(?:什么|哪个|哪一|第几|哪)个?(?:阶段|步|环节|流程|进度)$/.test(q) ||
      /^(?:进行|进展|做|完成|走|进度|进展情况)?到?了?(?:哪|哪儿|哪里|哪一步|哪步|第几步|哪个阶段|哪一阶段|什么阶段|什么程度)$/.test(q) ||
      /^(?:进度|进展|阶段|状态|完成度)(?:查询|情况|如何|怎么样|怎样|是多少|多少|是什么|是什么样|还有多少)?$/.test(q) ||
      /^(?:还差|还缺)什么$|^(?:还剩|还差)(?:多少|几)步$|^完成了?(?:多少|哪些步骤)$/.test(q) ||
      /^(?:下一步|接下来|之后)(?:我|我们)?(?:应该|需要|该|要|可以)?(?:做什么|干什么|做啥|怎么做|怎么办|是什么|干嘛|如何做|怎么走|怎么继续|是什么阶段)?$/.test(q);
  });
}

function progressText(state, view, turn) {
  if (!view?.steps?.length) return "暂时无法核对当前项目进度。请刷新项目后再问。";
  const {steps, source, reason, chooseDraft} = view;
  const done = steps.filter(step => step.status === "done");
  const pending = steps.filter(step => step.status !== "done");
  const activeSteps = pending.filter(step => ["active","answer","available","blocked"].includes(step.status));
  const current = activeSteps.length ? activeSteps : pending.slice(0,1);
  const lines = ["「" + state.project.name + "」已完成 " + done.length + "/" + steps.length + " 步 · " + source,
    "当前阶段 · " + (current.map(step => step.title + "（" + step.label + "）").join("、") || "全部完成")];
  if (done.length) lines.push("已完成 · " + done.map(step => step.title).join("、"));
  const task = turn?.activity;
  if (task?.option_current !== false && task?.gds && task.project_id === state.project.id) {
    const status = projectChatStatuses[task.status] || (task.status === "awaiting_answer" ? "待回复" : "");
    if (status) lines.push("子会话 · " + publicDesignLabel(task.gds.workflow_id) + "（" + status + "）");
  }
  const next = pending.find(step => step.status === "available") || pending[0];
  const hints = {
    brief:state.guideInputs?.briefs?.length ? "选择简报版本后继续设计。" :
      (state.needsResearch ? "建议先做公开研究，也可直接输入「创建简报」。" : "在「开始GDD创作」中输入「创建简报」。"),
    draft:"选择简报版本，输入「生成 GDD」。", mechanics:"查看本版 GDD 的机制提取和核对结果。",
    narrative:"输入「创建叙事」，或继续已有叙事任务。", direction:"输入「核对视觉与交互」。",
    review:"点击摘要里的「交付预审」，核对匹配的材料后手动启动。", sign:"在摘要核对预审结果后，由你确认 H1。",
    export:"在摘要核对已签认版本，再单独导出交付包。",
  };
  const action = !next ? "当前版本已完成导出。" : reason || (chooseDraft ? "先选择要继续的 GDD 版本。" :
    next.status === "answer" ? "在右侧子会话回复「" + next.title + "」的当前问题。" :
    next.status === "active" ? "查看「" + next.title + "」的运行进度，无需重复启动。" :
    next.status === "blocked" ? "查看「" + next.title + "」的阻塞原因。" : hints[next.id]);
  return [...lines,"下一步 · " + action].join("\n");
}

function showProgressReply(document, rows, reply) {
  if (!reply) return;
  const status = projectChatMessage(document,"项目进度 · 查询时",reply.text,"assistant");
  status.setAttribute("role","status");
  rows.push(projectChatMessage(document,"创作者",reply.question,"creator"),status);
}

function canAskProgress(document, state, input, entry) {
  const owner = entry || state;
  return Boolean(document.getElementById("project-flow")?.readProgress && state.loaded && !owner.request &&
    !owner.inFlight && !owner.pending && !owner.attachment && !owner.attachmentReading &&
    !(entry ? entry.versions : state.pins.get(state.mode))?.length && asksProjectProgress(input.value));
}

function answerProgress(document, state, input, active, render, entry, turn) {
  if (!canAskProgress(document, state, input, entry)) return false;
  const flow = document.getElementById("project-flow");
  const owner = entry || state;
  const reply = {question:input.value.trim()};
  owner.progressReply = reply;
  input.value = "";
  if (entry) { entry.text = ""; entry.scroll = true; entry.edit++; }
  else { state.drafts.delete(state.mode); state.scrollToEnd = true; delete state.deliveryAnswer; }
  const update = () => {
    if (!active(state) || owner.progressReply !== reply) return;
    const view = flow.readProgress(state.project.id);
    const research = state.turns.findLast(item => item.kind === "research" && item.activity?.option_current !== false);
    const selected = turn || (state.referenceChoice && state.turns.find(item => item.operation_id === state.referenceChoice.operation_id));
    reply.text = progressText(state, view, selected || (state.mode === "research" && research));
    if (!entry) {
      state.display = null;
      document.getElementById("project-chat-guide-note").textContent = reply.text.split("\n").at(-1);
    }
    render(state);
  };
  update();
  flow.refreshDelivery?.().then(update);
  return true;
}

function publicDesignLabel(id) {
  const labels = {
    "gds-create-game-brief":"游戏简报", "gds-domain-research":"公开研究", "gds-gdd":"游戏设计稿",
    "gds-ux":"视觉与交互", "gds-create-narrative":"叙事设计", "gds-prd":"需求梳理", "gds-brainstorm-game":"创意讨论",
  };
  return Object.hasOwn(labels, id) ? labels[id] : "设计任务";
}

function bindProjectChatActivities(document, api, active, getScope, refresh) {
  let catalogVersion = 0;
  document.addEventListener?.("local01-artifacts", () => { catalogVersion++; });
  function card(state, kind, task) {
    const label = kind === "research" ? "公开领域研究" : "GDD 创作";
    const row = projectChatMessage(document, label, "", "status");
    row.className += " project-chat-activity";
    row.dataset.taskId = task.task_id;
    row.id = "project-chat-activity-" + task.task_id;
    row.tabIndex = -1;
    const status = row.children[1];
    const step = document.createElement("div");
    const stream = document.createElement("p");
    stream.className = "project-chat-content";
    const resultPanel = document.createElement("details");
    const resultLabel = document.createElement("summary");
    resultLabel.textContent = kind === "research" ? "查看研究报告与来源" : "查看设计结果";
    const result = document.createElement("div");
    resultPanel.append(resultLabel, result);
    const feedback = document.createElement("p");
    feedback.setAttribute("role", "status");
    const request = { workspaceId: state.workspace, projectId: state.project.id, name: state.project.name,
      tasks: new Map() };
    const current = () => active(state) && state.rightOpen && state.childrenOpen &&
      projectChatSkillTurn(state)?.activity?.task_id === task.task_id;
    const redraw = () => refresh(state);
    const stop = bindExecutionStop(document, api, request, current, projectChatStatuses, redraw);
    const recovery = bindExecutionResultRecovery(document, api, request, current, redraw);
    const login = bindOpenCodeResearchLogin(document, api, current, () => getScope(state),
      message => { feedback.textContent = message; });
    row.append(step, resultPanel, stop.panel, recovery.panel, feedback, login.button, stream);

    let shown, checkpointKey, renderedReport, reading = false;
    function refreshCard(next, autoReveal) {
      if (autoReveal && next.status === "completed" && shown?.status !== "completed") resultPanel.open = true;
      shown = next;
      request.tasks.set(next.task_id, next);
      row.dataset.status = next.status;
      markChatWork(row, next);
      const closed = closedResearchReason(next);
      const diagnostic = closed || projectChatDiagnostics[next.diagnostic] || next.diagnostic;
      const searchScope = kind === "research" && next.executor === "opencode" && next.status === "awaiting_answer" ?
        "TinyFish 仅接收确认后的公开主题和步骤关键词，不接收项目文件和对话记录。" : "";
      const change = kind === "research" && next.status === "awaiting_answer" && next.option_current !== false &&
        next.gds.checkpoint.confirmed_topic ? "当前主题 · " + next.gds.checkpoint.confirmed_topic +
        "。可直接提问，或输入「改题 + 新主题」重新确认范围。改题会从头研究，旧资料不会带入。" : "";
      status.textContent = [closed ? "本次研究已关闭" : projectChatStatuses[next.status] || next.status, publicDesignLabel(next.gds.workflow_id), diagnostic, searchScope, change,
        next.option_current === false ? "这项结果属于较早的项目决定或修订。" : ""].filter(Boolean).join(" · ");
      login.update(next);
      stream.textContent = next.status === "running" ? next.question_preview || "" : "";
      stream.hidden = !stream.textContent;
      const checkpoint = next.gds.checkpoint;
      const same = JSON.stringify([next.operation_id, next.run?.generation, checkpoint, next.status, next.gds.stage_draft,
        next.gds.stage_review, next.gds.pending_reply, next.gds.blocker_message, next.option_current, next.diagnostic]);
      if (same !== checkpointKey) {
        checkpointKey = same;
        step.replaceChildren(...gdsCheckpointInfo(document, next));
        feedback.textContent = "";
      }
      resultPanel.hidden = next.status !== "completed";
      if (resultPanel.open) readResult();
      stop.update(next);
      recovery.update(next);
    }

    async function readResult() {
      const target = shown;
      const key = target.operation_id + "/" + catalogVersion;
      if (!current() || target.status !== "completed" || reading || renderedReport === key) return;
      result.replaceChildren();
      reading = true;
      try {
        const response = await readSkillResult(api, state, getScope, target);
        if (!current() || shown.operation_id + "/" + catalogVersion !== key) return;
        if (response.project_id !== request.projectId || response.task_id !== target.task_id || response.status !== "completed") {
          throw new Error("结果与对话任务不匹配。");
        }
        const owner = { workspace_id: request.workspaceId, project_id: request.projectId, task_id: target.task_id };
        result.replaceChildren(...executionResultRows(document, response, owner, true));
        renderedReport = key;
      } catch (error) {
        if (current()) feedback.textContent = error.message;
      } finally {
        reading = false;
      }
    }
    resultPanel.addEventListener("toggle", () => {
      if (resultPanel.open) readResult(); else renderedReport = undefined;
    });
    return { row, update: refreshCard };
  }

  return (state, kind, task, autoReveal) => {
    if (task.workspace_id !== state.workspace || task.project_id !== state.project.id ||
        !task.gds || !task.task_id) return null;
    let activity = state.activities.get(task.task_id);
    if (!activity) {
      activity = card(state, kind, task);
      state.activities.set(task.task_id, activity);
    }
    activity.update(task, autoReveal);
    return activity.row;
  };
}

function projectChildEntries(state) {
  const entries = state.turns.filter(turn => turn.kind === "design" || turn.kind === "research").map(turn => ({
    operation_id: turn.operation_id, kind: turn.kind, sequence: turn.sequence,
    title: turn.text || turn.attachment?.filename || "",
  }));
  const ordered = [...new Map([...entries, ...state.skills].map(skill => [skill.operation_id, skill])).values()]
    .sort((left, right) => right.sequence - left.sequence);
  if (state.externalActivity) {
    const task = state.externalActivity.activity;
    ordered.push({ external: task, kind: state.externalActivity.kind, title: "已保存的任务" });
  }
  return ordered;
}

// AD-8, ADR-0035. Keep the confirmation node alive through preview changes. Never reuse it for another attempt.
function childAttemptRow(document, api, state, turn, task, label, active, scope, refresh, discussion) {
  const slot = discussion ? "discussionControl" : "routingControl";
  const owner = projectChildId(turn);
  const request = {workspaceId:state.workspace, projectId:state.project.id};
  const key = JSON.stringify([owner, state.childSelection, task.base_revision, task.role, task.directory,
    task.executor, task.task_id, task.operation_id, task.run?.generation,
    task.status, task.diagnostic, task.run?.dispatch_state, task.run?.stop_checkpoint, task.write_review, task.session_id]);
  const current = () => {
    const chosen = projectChatSkillTurn(state);
    const item = discussion ? chosen?.discussion?.at(-1) : chosen;
    return active(state) && state.childrenOpen && state.rightOpen && projectChildId(chosen) === owner &&
      state[slot]?.key === key && task.status === item?.task?.status &&
      matchesExecutionAttempt(request, item.task, task);
  };
  if (state[slot]?.key === key && current()) return state[slot].row;
  const status = projectChatStatuses[task.status] || task.status;
  const diagnostic = projectChatDiagnostics[task.diagnostic] || task.diagnostic;
  const next = canRetryStoppedTask(task) ? "可重试原任务或取消未发消息。" :
    task.status === "paused" ? "请先核对原回执，再继续。" :
    task.status === "cancelled" ? "可在原会话继续。" : "";
  const row = projectChatMessage(document, label, [status, diagnostic, next].filter(Boolean).join(" · "), "status");
  markChatWork(row, task);
  state[slot] = state.childrenOpen && state.rightOpen ? {key, row} : undefined;
  if (current()) {
    const redraw = () => { if (active(state)) refresh(state); };
    addProjectChatGPTActions(document, api, row, task, scope(state), current, redraw);
    appendChatAttempt(document, api, row, state, task, current, redraw);
  }
  return row;
}

function projectChildLabel(kind) {
  return kind === "research" ? "公开研究" : "GDD 创作";
}

function projectChildCheckpoint(turn) {
  const task = turn?.activity;
  if (!canAnswerGDSCheckpoint(task)) return null;
  const id = task.gds.checkpoint.id;
  return { task, id, key: [task.task_id, id, task.operation_id, task.run?.generation].join(".") };
}

// AD-9, ADR-0035. A new model checkpoint can ask for attention. Polls and chat replies cannot.
function bindGuideVisibility(document, api, guide) {
  const get = suffix => document.getElementById("project-chat-" + suffix);
  const reveal = get("guide-show");
  let owner, key, signals, muted;
  const save = value => {
    muted = value;
    try {
      if (value) sessionStorage.setItem(key, JSON.stringify(value));
      else sessionStorage.removeItem(key);
    } catch { /* Keep the preference in this page when storage is unavailable. */ }
  };
  get("guide-close").addEventListener("click", () => {
    if (!key || guide.hidden) return;
    save(signals);
    guide.hidden = true;
    reveal.hidden = false;
    get("text").focus({preventScroll:true});
  });
  reveal.addEventListener("click", () => {
    if (reveal.hidden || !key) return;
    save(null);
    guide.hidden = false;
    reveal.hidden = true;
    get("mode-options").hidden = true;
    get("mode-toggle").setAttribute("aria-expanded","false");
    get("guide-close").focus();
  });
  return (state, task) => {
    if (!state.loaded) { reveal.hidden = true; return; }
    const id = JSON.stringify([api.cacheScope, state.workspace, state.project.id, state.threadId || null]);
    const address = "local01.guide." + id;
    if (key !== address) {
      const carry = owner === state && muted;
      if (carry) save(null);
      key = address;
      try { muted = JSON.parse(sessionStorage.getItem(key)); } catch { muted = null; }
      if (!Array.isArray(muted)) save(carry || null);
    }
    owner = state;
    signals = state.turns.map(t => t.activity).filter(t => t?.option_current !== false &&
      t?.status === "awaiting_answer" && t.gds?.checkpoint?.question).map(t => t.task_id + "/" + t.gds.checkpoint.id);
    const session = globalThis.bindChatActions && state.mode === "design" && stageInterview(state,mainSkillTurn(state));
    if (session && !session.stale_reason && ["offered","active","paused","completed"].includes(session.status)) {
      const event = "interview/" + session.id + "/" + session.status + "/" + session.round;
      signals.push(event);
      if (muted && !muted.includes(event)) save(null);
    }
    if (muted && task && signals.includes(task.task_id + "/" + task.gds?.checkpoint?.id) &&
        !muted.includes(task.task_id + "/" + task.gds.checkpoint.id)) save(null);
    reveal.hidden = guide.hidden || !muted;
    if (muted) guide.hidden = true;
  };
}
