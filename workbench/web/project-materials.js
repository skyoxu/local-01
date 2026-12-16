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

// AD-8 / ADR-0035. Timing is display-only. Never treat a whole multi-step task as a reply.
function replyHeading(document, label, turn) {
  const name = document.createElement("p");
  name.className = "project-chat-author";
  name.textContent = label;
  name.hidden = !label;
  if (!turn?.created_utc || turn.original_task) return name;
  const task = turn.task;
  if (!task || task.run?.generation > 0 || task.run?.stop_checkpoint ||
      (turn.operation_id && task.operation_id && task.operation_id !== turn.operation_id)) return name;
  const live = ["queued","starting","session_ready","running"].includes(task.status);
  if (!live && !["completed","awaiting_answer"].includes(task.status)) return name;
  const start = Date.parse(turn.created_utc);
  const end = live ? Date.now() : Date.parse(task.updated_utc);
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return name;
  name.hidden = false;
  name.dataset.elapsed = live ? "live" : "final";
  name.setAttribute("aria-live","off");
  name.title = "从收到消息到回复的用时";
  const clock = document.defaultView;
  function tick(now) {
    const seconds = Math.max(0,Math.floor((now-start)/1000));
    const parts = [seconds >= 3600 && Math.floor(seconds/3600) + " 小时",
      seconds % 3600 >= 60 && Math.floor(seconds/60)%60 + " 分",
      (seconds%60 || !seconds) && (seconds%60) + " 秒"];
    const text = live && !seconds ? "已用时 0 秒" : !seconds ? "用时不足 1 秒" :
      (live ? "已用时 " : "用时 ") + parts.filter(Boolean).join(" ");
    if (name.textContent !== text) name.textContent = text;
    if (live) clock?.setTimeout?.(() => {
      if (name.isConnected && !name.hidden) tick(Date.now());
    }, 1000 - (now-start)%1000);
  }
  tick(end);
  return name;
}

// AD-8 / ADR-0035. An interactive target belongs to the conversation, independently of its inspector.
function mainSkillTurn(state, mode = state.mode) {
  if (mode === "chat") return;
  if (mode === "research" && state.recall?.phase === "active") {
    const turn = recalledResearchTurn(state);
    if (turn?.activity?.option_current !== false && projectChildId(turn) === state.mainTarget?.research) return turn;
  }
  if (mode === "design" && state.stageScreen) return state.turns.find(t => t.operation_id === state.stageOperation && t.activity?.option_current !== false);
  const eligible = t => t.kind === mode && !t.inherited && t.activity?.option_current !== false;
  const selected = state.turns.find(t => eligible(t) && t.operation_id === state.mainTarget?.[mode]);
  return preferredDefaultResearch(state, mode, selected || state.turns.findLast(eligible));
}

function mainPoint(state, turn) {
  if (!obsoleteResearchStart(state,turn)) return stageQuestion(state, turn)?.id || projectChildCheckpoint(turn)?.id;
}

// AD-8 / ADR-0035. Keep the originating prompt and confirmed history in place.
// Insert only the returned result before the next message created after it was ready.
function mergeChildResults(rows, deliveries, turns) {
  if (!deliveries.length) return;
  const anchors = new Map(rows.filter(row => row.dataset?.operationId).map(row => [row.dataset.operationId,row]));
  for (const {time, result} of deliveries.sort((a,b) => a.time - b.time)) {
    const next = turns.find(turn => Date.parse(turn.created_utc) > time);
    const index = next ? rows.indexOf(anchors.get(next.operation_id)) : -1;
    rows.splice(index < 0 ? rows.length : index, 0, ...result);
  }
}

// AD-8 / ADR-0035. Use live task state only. The second paragraph is the status, not streamed content.
function markChatWork(row, task) {
  const label = row.children[1];
  if (task?.option_current !== false && !task?.diagnostic &&
      ["starting","session_ready","running"].includes(task?.status)) label.dataset.working = "true";
  else delete label.dataset.working;
  return row;
}

function childSessionButton(document, open) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "chat-child-open";
  replyIcon(document, button, "打开子会话");
  button.addEventListener("click", open);
  return button;
}

function mainSkillInfo(document, state, turn, rows, openChild, childChat, report, view) {
  const task = turn.activity || turn.task;
  const point = mainPoint(state, turn);
  const message = (...args) => projectChatMessage(document, ...args);
  const firstReply = !task.replies?.length && !task.main_answers?.length && !task.replies_before
    ? {created_utc:turn.created_utc, task} : null;
  const current = mainSkillTurn(state) === turn;
  const closed = closedResearchReason(task);
  const status = closed || projectChatStatuses[task.status] || "请查看任务";
  const title = turn.kind === "design" && task.gds ? publicDesignLabel(task.gds.workflow_id) : projectChildLabel(turn.kind);
  const row = markChatWork(message(title, status, "status"), task);
  row.dataset.childStatus = task.status;
  row.append(childSessionButton(document, () => openChild(state, turn)));
  const interview = stageInterview(state, turn);
  const history = [];
  for (const item of task.main_answers || []) {
    const prior = [item.draft, item.question?.replace("输入「采纳简报」保存", "选择「采纳简报」保存")].filter(Boolean);
    if (prior.length) history.push(message("", prior.join("\n\n"), "assistant"));
    if (item.answer !== undefined) history.push(message("创作者", item.answer, "creator"));
  }
  if (obsoleteResearchStart(state,turn)) {
    rows.push(archivedResearchStart(document, row, history, task));
    return;
  }
  rows.push(...history);
  const time = Date.parse(task.updated_utc);
  if (!turn.inherited && time >= Date.parse(turn.created_utc) &&
      ["completed","awaiting_answer","paused","retryable","invalid_result"].includes(task.status)) {
    rows = [];
    view.deliveries.push({time, result:rows});
  }
  rows.push(turn.kind === "research" ? researchReceiptRow(document, row, state, turn, view) : row);
  if (turn.activity && task.status === "running" && task.gds?.mode === "guided" && task.question_preview)
    rows.push(message("", task.question_preview, "assistant", firstReply));
  if (task.gds?.unaccepted_draft) rows.push(message("待整理 · 尚未采纳，原步骤已保留", task.gds.unaccepted_draft, "assistant", firstReply));
  if (turn.activity && point && !stageQuestion(state, turn)) {
    const gds = task.gds, cp = gds.checkpoint;
    const reviewing = gds.mode === "guided" && gds.stage_review;
    const details = [gds.stage_review || gds.stage_draft, reviewing ? "" : cp.question];
    if (cp.confirmed_topic) details.unshift("当前主题 · " + cp.confirmed_topic);
    if (gds.pending_reply !== undefined) details.push("原回复待核对，请在子会话核对后重试。");
    else if (cp.topic_proposal) details.push("待确认的公开检索主题 · " + cp.topic_proposal,
      "确认主题后才会开始搜索。也可以直接补充或修改主题。");
    else if (gds.mode === "guided" && gds.stage_review) details.push("请核对简报，选择「采纳简报」或直接写下修改意见。");
    else if (!cp.question && cp.choices?.length) details.push("请选择下一步。");
    rows.push(message("", details.filter(Boolean).join("\n\n"), "assistant", firstReply));
  }
  if (turn.activity && task.status === "completed" && task.gds && task.task_id &&
      task.project_id === state.project.id && task.workspace_id === state.workspace) rows.push(report(state,task,turn));
  if (current && interview) childChat.mainGrill.append(state, interview, rows);
  if (current && !interview && task.status === "completed" && (turn.activity || !turn.delegation)) {
    const tip = "这一步已完成，可以继续创作或返回普通聊天。";
    rows.push(message("", tip, "assistant"));
  }
}

// Move only the submitted text into the existing checkpoint transaction. Never overwrite an inspector edit.
async function sendMainPoint(state, turn, input, sendReply, active, render, note, choice) {
  const point = mainPoint(state, turn), id = projectChildId(turn);
  const text = choice ?? input.value, mode = state.mode;
  const entry = childDraftEntry({...state, discussion:false}, turn);
  const interview = stageQuestion(state, turn);
  if (choice === undefined && state.mainEdit && state.mainEdit !== mainTargetKey(state, turn))
    return note("问题已更新，请核对后编辑再发送。");
  if (entry.pending || entry.request || entry.inFlight || entry.text || entry.attachment || entry.attachmentReading ||
      entry.versions?.length || state.earlierDrafts.some(d => d.child === id && d.checkpoint === point))
    return note("此步骤已有未发草稿或待核对回复，请先在子会话处理。");
  if (turn.activity.gds?.pending_reply !== undefined)
    return note("原回复待核对，请在子会话核对后重试。");
  if (interview && /^(c|continue|继续)$/i.test(text.trim())) return note("请写下具体决定，或输入 X 离开。");
  const checkpoint = turn.activity.gds?.checkpoint;
  if (mode === "research" && checkpoint?.step === "domain-steps/step-01-init.md" && !checkpoint.topic_proposal && /^(?:c|continue|继续)$/i.test(text.trim()))
    return note("还没有待确认的主题。请先说明想研究的游戏和目标。");
  const versions = choice === undefined ? state.pins.get(mode) || [] : [];
  Object.assign(entry, {text, versions, checkpoint:point, key:projectChildCheckpoint(turn)?.key, edit:entry.edit+1});
  const edit = entry.edit;
  if (choice === undefined) {
    state.pins.delete(mode);
    state.drafts.delete(mode);
    input.value = "";
    state.mainEdit = null;
  }
  Object.assign(state, {scrollToEnd:true, mainSending:true, display:null});
  try {
    await sendReply(false, turn);
  } finally {
    state.mainSending = false;
    if (active(state)) {
      if (!entry.pending && !entry.inFlight && entry.edit === edit && entry.text === text &&
          state.childReplies.get(id) === entry && (choice !== undefined || !input.value && state.mode === mode && !state.pins.get(mode)?.length)) {
        if (choice === undefined) {
          input.value = text;
          state.pins.set(mode, versions);
          state.mainEdit = mainTargetKey(state, turn);
        }
        Object.assign(entry, {text:"", versions:[]});
      }
      render(state);
      if (entry.note) note(entry.note);
    }
  }
}

// ADR-0031 / ADR-0035. Share a read only while in flight. Never forward task events or discussions.
function readSkillResult(api, state, scope, task) {
  const reads = state.readingResults ??= new Map();
  const key = JSON.stringify([state.threadId, task.task_id, task.operation_id, state.reportEpoch]);
  if (!reads.has(key)) {
    const request = Promise.resolve(api("/api/projects/execution/parent-result", {...scope(state), task_id:task.task_id}))
      .then(response => {
        state.reports?.get(key)?.showResult(response);
        return response;
      }).finally(() => reads.delete(key));
    reads.set(key, request);
  }
  return reads.get(key);
}

function mainReport(document, api, state, scope, task, active, turn, branches) {
  const key = JSON.stringify([state.threadId, task.task_id, task.operation_id, state.reportEpoch]);
  const cache = state.reports ??= new Map();
  if (cache.has(key)) return cache.get(key);
  const row = projectChatMessage(document, "", "正在读取已完成的结果…", "assistant");
  row.dataset.resultTask = task.task_id;
  cache.set(key, row);
  const owner = {workspace_id:state.workspace, project_id:state.project.id, task_id:task.task_id};
  const valid = () => active(state) && state.reports?.get(key) === row;
  row.showResult = response => {
    try {
      if (!valid()) return;
      if (response.project_id !== owner.project_id || response.task_id !== owner.task_id ||
          response.workspace_id && response.workspace_id !== owner.workspace_id || response.status !== "completed")
        throw new Error();
      const parts = executionResultRows(document, response, owner, true);
      if (!parts.length) throw new Error();
      const timeline = document.getElementById("project-chat-timeline");
      const pinned = row.parentNode === timeline && timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 56;
      row.children[1].replaceChildren(...parts);
      if (turn && typeof response.result_digest === "string" && /^[a-f0-9]{64}$/.test(response.result_digest)) {
        const reply = parts.map(part => part.textContent).join("\n\n");
        branches.actions(state, {operation_id:turn.operation_id, task, reply}, row.children[1], response.result_digest);
      }
      if (pinned) timeline.scrollTop = timeline.scrollHeight;
    } catch {
      if (!valid()) return;
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "quiet";
      retry.textContent = "重新读取结果";
      retry.addEventListener("click", load);
      row.children[1].textContent = "本次结果暂时无法核对。";
      row.children[1].append(retry);
    }
  };
  async function load() {
    if (!valid()) return;
    row.children[1].replaceChildren();
    try { await readSkillResult(api, state, scope, task); }
    catch { row.showResult(null); }
  }
  load();
  return row;
}

function mainMaterial(document, turn, state, openChild) {
  const {outcome, excerpt, source} = turn.material;
  const verified = outcome === "saved" || outcome === "read";
  const text = verified ? "相关原文「" + excerpt + "」\n来源 " + source +
      (outcome === "saved" ? "\n已保存资料。" : "\n仅读取，未保存文件。") :
    ({failed:"获取失败，请核对来源。", refused:"查证被拒绝。", binary:"资料已保存，内容和关联尚未核实。",
      unverified:"没有找到相关依据。"})[outcome] || "暂时无法确认结果。";
  const row = projectChatMessage(document, "公开资料核对", text, "assistant");
  row.dataset.materialOutcome = outcome;
  row.append(childSessionButton(document, () => openChild(state, turn)));
  appendReplyTime(document, row, turn);
  return row;
}

// Keep the chosen interaction separate from the viewed task. Restoring a pointer cannot submit work.
function rememberMainSkill(state, scope) {
  if (!state.loaded || !state.threadId) return;
  const key = "local01.skillPosition." + JSON.stringify([scope,state.workspace,state.project.id,state.threadId]);
  try {
    if (state.positionKey !== key) {
      const stored = JSON.parse(sessionStorage.getItem(key) || "{}");
      for (const mode of ["research","design"]) {
        if (state.turns.some(t => t.kind === mode && !t.inherited && t.operation_id === stored?.[mode]))
          (state.mainTarget ??= {})[mode] ??= stored[mode];
      }
      if (["research","design"].includes(stored?.last)) state.lastSkill ??= stored.last;
      state.positionKey = key;
    }
    if (state.mode !== "chat") state.lastSkill = state.mode;
    const value = JSON.stringify({...state.mainTarget,last:state.lastSkill});
    if (value !== state.positionValue) {
      sessionStorage.setItem(key, value);
      state.positionValue = value;
    }
  } catch { /* The server still owns the active mode and drafts. */ }
}

function projectChatSkillTurn(state) {
  if (state.skillOperation) {
    return state.turns.find(turn => turn.operation_id === state.skillOperation) || state.detachedTurn;
  }
  return state.replyTaskId && state.externalActivity?.activity.task_id === state.replyTaskId ? state.externalActivity : null;
}

function projectChildId(turn) {
  return turn?.operation_id || turn?.activity?.task_id;
}

function mainComposerIntent(state, input, {document, active, render, focusMode, setNote, guide, childChat, visibleTask}) {
  const kind = state.mode;
  const attachment = projectChatAllowsAttachment(state) ? state.attachment : null;
  const prompt = input.value;
  if (!prompt.trim() && !attachment) {
    setNote(kind === "research" ? "请填写一个公开研究主题。" : "请先写下你的创意或消息。");
    input.focus();
    return;
  }
  if (new TextEncoder().encode(prompt).byteLength > 8192) return setNote("消息不能超过 8 KiB。");
  if (attachment && prompt.split("\n")[0] === "原始GDD整理分析" && !state.progressOnly)
    return {kind:"chat",attachment,prompt};
  if (researchNavigation(state, input, document, focusMode, setNote, active)) return;
  if (answerProgress(document, state, input, active, render)) return;
  if (mainSkillCommand(state, input, focusMode, setNote)) return;
  if (state.progressOnly) return;
  delete state.progressReply;
  if (guide.question(state, prompt, input)) return;
  if ((state.busy && !state.busy.background) || guide.busy()) {
    setNote("正在刷新对话，请稍后发送。");
    return;
  }
  const target = mainSkillTurn(state);
  const aside = /^(?:讨论|聊聊|先聊|先讨论|discuss\b)/i.test(prompt.trim());
  const newTask = state.mode === "design" && /^(?:请|帮我|先|重新|\s)*(?:新建|创建|生成|核对|制作|create\s+|generate\s+)(?:一份|新的|新|\s)*(?:简报|设计稿|叙事|视觉|交互|brief|gdd|ux|narrative)/i.test(prompt.trim());
  if (target && !newTask && !state.referenceChoice && !attachment && !aside && mainPoint(state, target))
    return {reply:childChat.sendMain(state, target, input, setNote)};
  if (pausedResearch(target) && !aside)
    return pausedResearchIntent(document,target,prompt,attachment,setNote);
  const busy = target && ["running","starting","session_ready","queued","stopping"].includes(visibleTask(target)?.status);
  if (/^(?:c|continue|继续)$/i.test(prompt.trim())) {
    if (busy) return setNote("正在处理上一步，请等待下一条问题。");
    if (kind === "research") return setNote("当前没有可确认的研究步骤。请先查看已保存的公开研究，或输入新的研究主题。");
  }
  return {kind:busy || target && aside ? "chat" : guide.intent(state, prompt, attachment), attachment, prompt};
}
