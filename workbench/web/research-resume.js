"use strict";

// AD-8 / ADR-0035. Navigation is local. Never infer an answer, search consent, or a new topic.
function researchStepRequest(text) {
  if (typeof text !== "string" || text.length > 96) return;
  const match = /^(?:(?:那就?|请|帮我|我们|现在|还是|接着|我想|我要|麻烦|直接|从|先)[，,]*)*(?:(?:继续|接续|恢复|回到|返回|接着|打开)(?:进行|执行|做|从|上次的?|之前的?|原来的?|原)?(?:公开(?:领域)?研究|研究)?|(?:公开(?:领域)?研究|研究)(?:继续|恢复|回到|从)?)的?第([一二三四五六1-6])步(?:研究汇总|继续|接着|继续研究|继续执行|吧|了)?[。！!，,]*$/u
    .exec(text.normalize("NFKC").replace(/\s/g,""));
  if (match) return Number(match[1]) || "一二三四五六".indexOf(match[1]) + 1;
}

function matchingResearch(state, step, includeFinished = false) {
  if (!step || state.branch) return [];
  return state.turns.filter(turn => {
    const task = turn.activity, cp = task?.gds?.checkpoint;
    return turn.kind === "research" && !turn.inherited && turn.thread_id === state.threadId &&
      task?.workspace_id === state.workspace && task.project_id === state.project.id &&
      task.option_current !== false && task.gds?.workflow_id === "gds-domain-research" &&
      ((includeFinished && task.status === "completed" && cp?.confirmed_topic && cp.completed_steps?.length >= step) ||
      (["paused","awaiting_answer","retryable","invalid_result","queued","starting","session_ready","running","stopping"].includes(task.status) &&
      cp?.step?.startsWith("domain-steps/step-0" + step + "-") &&
      (cp.completed_steps?.length ?? 0) === step - 1));
  });
}

function researchNavigation(state, input, document, focusMode, setNote, active) {
  const text = input.value, step = researchStepRequest(text);
  if (!step || (state.mode !== "research" && !text.includes("研究") &&
      (state.mode !== "chat" || !state.turns.some(t => t.kind === "research")))) return false;
  if (state.attachment || state.pins.get(state.mode)?.length || state.referenceChoice || state.record?.dispatch ||
      state.mainSending || state.request) {
    setNote("请先处理当前发送、附件或引用，再返回研究步骤。");
    return true;
  }
  const candidates = matchingResearch(state,step);
  if (!candidates.length) candidates.push(...matchingResearch(state,step,true));
  function choose(turn) {
    if (!active(state) || input.value !== text) return;
    const live = matchingResearch(state,step,true).find(t => t.operation_id === turn.operation_id &&
      t.activity.task_id === turn.activity.task_id);
    if (!live) return setNote("研究进度已变化，请重新选择。");
    state.recall = null;
    input.value = "";
    state.mainEdit = null;
    state.drafts.delete(state.mode);
    focusMainTurn(state,live,focusMode);
    state.saveDraft?.(state);
    if (live.activity.status === "completed") {
      setNote("该研究已完成，已定位到原报告。未重新搜索。");
      state.reports?.forEach(row => {
        if (row.dataset.resultTask === live.activity.task_id) row.scrollIntoView?.({block:"start"});
      });
      return;
    }
    const message = "已定位到原研究第 " + step + " 步。" +
      (pausedResearch(live) ? "这一步仍暂停，未重新搜索。" : "尚未提交回复。");
    setNote(message);
    if (pausedResearch(live)) researchPauseHint(document,live,message);
  }
  if (candidates.length === 1) choose(candidates[0]);
  else if (!candidates.length) {
    setNote("当前会话没有停在第 " + step + " 步的研究。请查看更早的消息或打开原会话。未新建研究。");
  } else {
    setNote("有多条研究停在第 " + step + " 步，请选择。");
    const note = document.getElementById("project-chat-note");
    for (const [index,turn] of candidates.entries()) {
      const topic = turn.activity.gds.checkpoint.confirmed_topic || turn.text;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet";
      button.textContent = (index + 1) + ". " + topic.slice(0,70);
      button.addEventListener("click",()=>choose(turn));
      note.append(button);
    }
  }
  return true;
}

// Earlier builds created a first-step task whose topic is itself a navigation command.
function archivedResearchStart(document, row, history, task) {
  const details = document.createElement("details"), summary = document.createElement("summary");
  summary.textContent = "历史记录 · 已定位到原研究";
  row.children[1].textContent = "早期对话已保留，无需确认。";
  details.append(summary, row, ...history);
  const question = task.gds.checkpoint.question;
  if (question) details.append(projectChatMessage(document, "", question, "assistant"));
  return details;
}

function obsoleteResearchStart(state, turn) {
  return turn?.kind === "research" && preferredResearch(state, turn) !== turn;
}

function preferredResearch(state, latest) {
  const step = researchStepRequest(latest.text);
  const task = latest.activity, cp = task?.gds?.checkpoint;
  if (!step || step === 1 || latest.inherited || latest.thread_id !== state.threadId ||
      task?.workspace_id !== state.workspace || task.project_id !== state.project.id || task.option_current === false ||
      task.status !== "awaiting_answer" || task.gds?.workflow_id !== "gds-domain-research" ||
      !cp?.step?.startsWith("domain-steps/step-01-") || cp.confirmed_topic || cp.topic_proposal) return latest;
  const matches = matchingResearch(state, step, true).filter(t => t.sequence < latest.sequence);
  return matches.length === 1 ? matches[0] : latest;
}

// ADR-0033. A fresh search on the original session is separate from checking its receipt.
function appendResearchRepeat(document,row,state,turn,request,current,api,refreshSoon,feedback) {
  const task = turn.activity, generation = task.run.generation;
  const count = task.gds.checkpoint?.completed_steps?.length;
  if (!Number.isSafeInteger(generation) || !count || count > 5) return;
  const button = document.createElement("button"), note = feedback || document.createElement("span");
  if (feedback) button.className = "action-go";
  const key = JSON.stringify([task.task_id,task.operation_id,generation]);
  const show = text => { note.hidden = false; note.textContent = text; };
  const step = "第 " + (count+1) + " 步";
  button.type = "button";
  button.textContent = "重新搜索并继续" + step;
  note.setAttribute("role","status");
  const eligible = () => current() && state.turns.find(t => t.operation_id === turn.operation_id)
    ?.activity?.can_repeat_search === true;
  button.addEventListener("click", async () => {
    if (button.disabled || !eligible()) return;
    if (state.searchSubmission === key) return show("已提交过本次请求。请先核对原结果，不会自动重发。");
    if (!document.defaultView.confirm("上次公开搜索可能已经执行，尚未向模型提交。保留已完成的 " +
        count + " 步，在原研究中重新搜索并继续" + step + "？这可能重复搜索并消耗模型额度。") || !eligible()) return;
    state.searchSubmission = key;
    button.disabled = true;
    show("正在提交" + step + "…");
    try {
      const result = await api("/api/projects/execution/control", {
        ...executionScope(request), task_id:task.task_id, operation_id:task.operation_id,
        generation, action:"repeat_search",
      });
      if (!current()) return;
      if (!matchesExecutionAttempt(request, {...task,run:{generation:generation+1}}, result)) {
        throw new Error("Research attempt changed");
      }
      (state.mainTarget ??= {}).research = turn.operation_id;
      state.recall = null;
      show("已提交" + step + "，请在原研究中查看进度。");
    } catch {
      if (current()) show("无法确认本次提交。请先核对原研究进度，系统不会自动重发。");
    } finally {
      if (current()) refreshSoon(state,0);
    }
  });
  if (feedback) row.append(button);
  else row.append(button,note);
}

// ADR-0035. Keep feedback beside the composer even after a background history read.
function researchPauseHint(document,turn,message) {
  const feedback = document.querySelector?.(".chat-actions [role=status]");
  if (!feedback) return;
  feedback.hidden = false;
  feedback.textContent = message + (turn.activity.can_repeat_search
    ? "点击「重新搜索并继续」并确认后才会再次搜索。" : "请查看暂停步骤并核对原结果。");
}

function pausedResearchIntent(document,turn,prompt,attachment,setNote) {
  if (/^(?:(?:那就?|请|帮我|现在|直接)\s*)?(?:c|continue|继续|恢复|重试|重新搜索|接着|接续)(?:公开研究|研究|执行|搜索|吧)?[。！!]*$/i.test(prompt.trim())) {
    const message = "研究仍在暂停中。「核对原结果」仅检查回执，不会重新搜索。";
    setNote(message);
    researchPauseHint(document,turn,message);
    return;
  }
  const fresh = /^(?:新研究|新建(?:公开)?研究|另开(?:一条)?(?:公开)?研究|新主题|改题)[＋+：:\s]+\S/u.test(prompt.trim());
  return {kind:fresh ? "research" : "chat",prompt,attachment};
}

function mainTargetKey(state, turn) {
  return JSON.stringify([turn?.operation_id, turn?.activity?.task_id, mainPoint(state, turn),
    turn?.activity?.operation_id, stageInterview(state, turn)?.version]);
}

function focusMainTurn(state, turn, focusMode) {
  state.stageScreen = null;
  (state.mainTarget ??= {})[turn.kind] = turn.operation_id;
  return focusMode(turn.kind, pausedResearch(turn) ? turn.activity.task_id : null);
}

function mainSkillCommand(state, input, focusMode, note) {
  const text = input.value.trim();
  if (state.attachment || state.pins.get(state.mode)?.length) return false;
  const exit = state.mode !== "chat" && /^(?:x|exit|退出|暂停)$/i.test(text);
  if (!exit && !/^(?:继续|恢复)上(?:次|一份)工作$/.test(text)) return false;
  input.value = "";
  state.drafts.delete(state.mode);
  if (exit) {
    state.lastSkill = state.mode;
    focusMode("chat");
    note("已回到普通聊天，后台任务不受影响。可从加号再次打开。");
  } else {
    resumeCreation(state,focusMode);
    note("已回到 GDD 创作，未发送消息。");
  }
  return true;
}

function preferredDefaultResearch(state, mode, turn) {
  return mode === "research" && turn ? preferredResearch(state,turn) : turn;
}

// AD-8/9. Resume creation in this conversation. Research requires a separate, explicit choice.
// ADR-0035. Current version receipts only. Never infer stage from generated prose or a button label.
function draftStage(draft) {
  return draft?.stage_status ?? (!draft ? "absent" : draft.ready ? "ready" :
    draft.brief_verified === false ? "needs_brief" : "needs_content");
}
function draftAdvice(draft) {
  const fields = {loop:"核心玩法循环", mechanics:"主要机制", experience:"目标体验"};
  const missing = draft?.missing_fields?.map(key=>fields[key]).filter(Boolean).join("、");
  return draftStage(draft) === "needs_brief" ? "GDD 已保存，请先在项目成果中核对关联的游戏简报。" :
    "GDD 已保存，请核对并补齐" + (missing || "核心玩法循环、主要机制和目标体验") + "。";
}
function designStarted(state) {
  return Boolean(state.stageScreen || state.guideInputs?.briefs?.length || state.guideInputs?.drafts?.length ||
    state.turns.some(t => !t.inherited && t.kind === "design" && t.activity?.option_current !== false &&
      ["gds-create-game-brief","gds-gdd","gds-ux","gds-create-narrative"].includes(t.activity?.gds?.workflow_id)));
}

function interviewInvitation(file, fresh=true) {
  const topic = file.native_name === "DESIGN.md" ? "视觉设计访谈" :
    file.native_name === "EXPERIENCE.md" ? "交互体验访谈" : "";
  if (topic) return fresh ? topic : "重新打开" + topic;
  return fresh ? "进入访谈" : "重新打开访谈";
}
function designResumePoint(state, source = state.guideSource) {
  const candidates = state.turns.filter(t => {
    if (t.kind !== "design" || t.inherited || t.activity?.option_current === false) return false;
    const task = t.activity, g = task?.gds;
    if (!g) return false;
    const input = g.checkpoint?.branch_input?.source_id || g.source_id;
    if (state.stageScreen==="draft" && g.workflow_id==="gds-ux" && input && state.returnedUx===input && task.status==="awaiting_answer") return false;
    if (g.checkpoint?.branch_input || ["gds-ux","gds-create-narrative"].includes(g.workflow_id)) {
      if (source ? input !== source : source === null || state.guideInputs?.drafts?.length > 1) return false;
    }
    const brief = g.checkpoint?.gdd_brief?.version_id;
    if (brief && state.guideBrief && brief !== state.guideBrief) return false;
    const session = stageInterview(state,t);
    return ["queued","starting","session_ready","running","stopping","awaiting_answer","paused","retryable","invalid_result"]
      .includes(task.status) || session && !session.stale_reason && ["active","paused","completed"].includes(session.status);
  });
  return candidates.find(t => t.operation_id === state.mainTarget?.design) ||
    candidates.findLast(t => stageQuestion(state,t) || mainPoint(state,t)) || candidates.at(-1);
}

function resumeCreation(state, focusMode) {
  const point = designResumePoint(state);
  if (point) return focusMainTurn(state,point,focusMode);
  // A completed brief can be used in another conversation without borrowing any child session.
  if (state.guideInputs?.briefs?.length && !state.guideInputs?.drafts?.length) {
    state.stageScreen = "draft";
    state.stageOperation = null;
  }
  return focusMode("design");
}

// Let the creator pick an exact file only at the point of use. Never dispatch from this dialog.
function chooseGuideFile(document, state, active, slot, selected) {
  const draft = slot === "draft", kind = draft ? "GDD" : "游戏简报";
  const picker = document.getElementById("guide-" + slot);
  const choices = state.guideInputs?.[slot+"s"];
  if (!document.body || !choices?.length || picker.disabled || !active(state)) return;
  if (document.querySelector("dialog.chat-guide-files[open]")) return;
  const dialog = document.createElement("dialog");
  dialog.className = "chat-previous chat-guide-files";
  const heading = document.createElement("h3");
  heading.textContent = "使用哪份" + (draft ? " GDD" : kind) + "？";
  dialog.setAttribute("aria-label",heading.textContent);
  const note = document.createElement("p");
  note.setAttribute("role","status");
  note.textContent = picker.dataset.withdrawn === "true" ? "原" + kind + "已变化，请重新核对。草稿已保留。" : "选定后保留草稿，不会立即发送。";
  dialog.append(heading,note);
  const original = picker.dataset.choices;
  function pick(file) {
    if (!active(state) || state.mode !== "design" || picker.disabled || picker.dataset.choices !== original ||
        !state.guideInputs?.[slot+"s"]?.some(i => i.version_id === file.version_id && i.sha256 === file.sha256 &&
          (!draft || i.source_id === file.source_id))) return kind + " 或会话已变化，请关闭后重新选择。";
    picker.value = file.version_id;
    picker.dispatchEvent(new Event("change",{bubbles:true}));
    if (dialog.open) dialog.close();
    if (active(state) && picker.value === file.version_id) selected?.(file);
  }
  if (picker.openVersions) return picker.openVersions({slot, choices, selected:picker.value, heading:heading.textContent, note:note.textContent, pick});
  for (const file of choices) {
    const item = document.createElement("button");
    item.type = "button";
    item.dataset.version = file.version_id;
    item.textContent = file.filename + " · " + file.version_id.slice(0,10);
    item.setAttribute("aria-pressed",String(file.version_id === picker.value));
    item.addEventListener("click",()=>{const error=pick(file); if(error) note.textContent=error;});
    dialog.append(item);
  }
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.textContent = "取消";
  cancel.addEventListener("click",()=>dialog.close());
  dialog.append(cancel);
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
}

// ADR-0031/35. A completed extraction may still require a human check of facts on this exact draft.
function currentMechanicsJob(state, projectId, draft) {
  const check = state.checks;
  return draft && check?.project_id === projectId && check.project_revision === state.revision &&
    check.source_status === "current" && check.source?.id === draft.source_id && check.source.sha256 === draft.sha256 &&
    check.source.revision === state.revision && check.save_evidence?.version_id === draft.version_id ?
    check.save_evidence.jobs.find(j=>j.kind==="mechanics") : undefined;
}

// ADR-0047. The same frozen source cannot be made smaller by retrying its job.
function mechanicsProgress(job) {
  if (!job) return job;
  const notice = job.diagnostic==="mechanics_input_too_large" ? "自动分段后仍有内容超过单次 256 KiB 或所选模型的上下文预算。原稿已保留，请拆分过长的单行、精简修正内容或选择上下文更大的模型。" : "";
  const exhausted = !!job.can_recheck && (job.correction??0)>=(job.correction_limit??5);
  return {state:job.state,task:job.task_id,retry:!!job.retry&&!notice,recheck:!!job.can_recheck&&!exhausted,exhausted,notice};
}

// ADR-0046/47. Only an explicit gap for this exact GDD authorizes an offer to extract.
function needsFullMechanics(tree,project,draft) {
  if (!draft || tree?.project_id!==project || tree.snapshot_id || tree.owner?.current) return false;
  if (!tree.root_id) return tree.roots?.some(r=>r.version_id===draft.version_id && r.pending_stage==="mechanics")===true;
  if (tree.root_id!==draft.version_id || tree.source?.id!==draft.source_id || tree.source.sha256!==draft.sha256 ||
      tree.options?.mechanics?.length || tree.gaps?.some(g=>g.location==="gdd")) return false;
  const gaps = tree.gaps?.filter(g=>g.location==="mechanics") || [];
  return gaps.length>0 && gaps.every(g=>["unavailable","full_extraction_required"].includes(g.actual));
}

// The same version-bound projection drives the flow, the next-step explanation and its primary action.
function designStep(progress, draft) {
  if (!draft || draftStage(draft)!=="ready" || progress?.version!==draft.version_id) return;
  let step = progress.steps.find(item=>item.status!=="done");
  // AD-8/10, ADR-0035. Pending factual review does not block authored work on a ready draft.
  const pending = !progress.needsMechanics && step?.id==="mechanics" && step.status==="answer" && progress.mechanic?.state==="completed";
  if (pending) {
    const authoring = progress.steps.find(s=>["narrative","direction"].includes(s.id) && s.status!=="done");
    if (authoring) step = authoring;
  }
  if (!step || !["mechanics","narrative","direction","review"].includes(step.id)) return;
  const job = step.id==="mechanics" ? progress.mechanic : undefined;
  const reason = step.id==="mechanics" ?
    job?.state==="running" || step.status==="active" ? "机制正在提取，可查看进度，无需重复提交。" :
    job?.notice ? job.notice :
    progress.needsMechanics && job?.exhausted ? "交付预审缺少本版完整机制。旧任务的自动修正已用完，可确认重新提取，原任务会保留。" :
    progress.needsMechanics && job?.recheck ? "交付预审缺少本版完整机制。先核验已保存的结果，可用时直接复用。" :
    progress.needsMechanics && (job?.retry || !job || ["stale","completed"].includes(job.state)) ?
      "交付预审缺少本版完整机制。点击后可确认重新提取，原稿不变。" :
    job?.retry ? "机制尚未提取完成，可在本版记录中核对后手动重试。" :
    ["unknown","cancelled_unknown"].includes(job?.state) ? "上次机制提取的结果待核对。请在右侧子智能体中点击「核对原结果」，不会重新发送。" :
    job?.state==="completed" ? "已提取，请核对本版机制的原文依据与未决项。打开右侧任务，点击「查看本版核验」。" : "请先核对本版设计稿中的玩家操作、规则和反馈。" :
    step.id==="review" ? "请在摘要中核对预审材料，确认后再启动预审。" :
    step.id==="narrative" ? "本项目已启用叙事，请继续完善故事与玩法的关系。" :
    "请核对画面信息、操作方式和反馈是否清楚。";
  const reviewLater = pending && step.id!=="mechanics";
  const reminder = reviewLater ? "机制已提取，仍有待核对项，可在交付预审前处理。" : "";
  const label = pending && step.id==="mechanics" ? "查看待核对机制" : step.title;
  return {key:"stage",id:step.id,label,job,reviewLater,extract:step.id==="mechanics" && !!progress.needsMechanics,reason:"下一步 · "+label+"。"+reason+reminder};
}

function openMechanics(document,state,active,focusMode,notice,offer) {
  const draft = state.guideInputs?.drafts?.find(d=>d.source_id===state.guideSource);
  if (!draft) {
    if (state.guideSource===null && state.guideInputs?.drafts?.length) {
      if (state.mode!=="design") focusMode("design");
      return chooseGuideFile(document,state,active,"draft",()=>openMechanics(document,state,active,focusMode,notice));
    }
    notice.textContent = "请先保存设计稿。";
    return;
  }
  const flow = document.getElementById("project-flow");
  const panel = document.getElementById("rule-checks");
  if (!panel?.selectSource?.(draft.source_id)) {
    notice.textContent = "当前无法核对所选 GDD，请刷新后重选。";
    return;
  }
  const progress = flow.readProgress?.(state.project.id);
  const job = progress?.version===draft.version_id && progress.mechanic;
  const children = document.getElementById("project-chat-children");
  if (offer && progress?.version===draft.version_id && progress.needsMechanics)
    return children.requestMechanics(state,draft,offer);
  children.openMechanics(state,draft,job);
}

function openGuideChecks(document, state, active, focusMode, source, notice) {
  const reveal = id => {
    if (id && !document.getElementById("rule-checks").selectSource?.(id))
      notice.textContent = "当前无法核对所选 GDD，请刷新后重选。";
    else projectChatPanels.get(document)?.reveal("checks", "rule-checks", true);
  };
  if (source !== null) return reveal(source);
  if (!state.guideInputs?.drafts?.length) {
    notice.textContent = "原设计稿已不可用，请先核对项目成果。";
    return;
  }
  if (state.mode !== "design") focusMode("design");
  chooseGuideFile(document,state,active,"draft",file=>reveal(file.source_id));
}
