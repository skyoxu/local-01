"use strict";

// AD-8 / ADR-0035. Navigation is local. Never infer an answer, search consent, or a new topic.
function researchStepRequest(text) {
  if (typeof text !== "string" || text.length > 96) return;
  const match = /^(?:(?:那就?|请|帮我|我们|现在|还是|接着|我想|我要|麻烦|直接|从|先)[，,]*)*(?:(?:继续|接续|恢复|回到|返回|接着|打开)(?:进行|执行|做|从|上次的?|之前的?|原来的?|原)?(?:公开(?:领域)?研究|研究)?|(?:公开(?:领域)?研究|研究)(?:继续|恢复|回到|从)?)的?第([一二三四五六1-6])步(?:研究汇总|继续|接着|继续研究|继续执行|吧|了)?[。！!，,]*$/u
    .exec(text.normalize("NFKC").replace(/\s/g,""));
  if (match) return Number(match[1]) || "一二三四五六".indexOf(match[1]) + 1;
}

function matchingResearch(state, step) {
  if (!step || state.branch) return [];
  return state.turns.filter(turn => {
    const task = turn.activity, cp = task?.gds?.checkpoint;
    return turn.kind === "research" && !turn.inherited && turn.thread_id === state.threadId &&
      task?.workspace_id === state.workspace && task.project_id === state.project.id &&
      task.option_current !== false && task.gds?.workflow_id === "gds-domain-research" &&
      ["paused","awaiting_answer","retryable","invalid_result","queued","starting","session_ready","running","stopping"].includes(task.status) &&
      cp?.step?.startsWith("domain-steps/step-0" + step + "-") &&
      (cp.completed_steps?.length ?? 0) === step - 1;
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
  function choose(turn) {
    if (!active(state) || input.value !== text) return;
    const live = matchingResearch(state,step).find(t => t.operation_id === turn.operation_id &&
      t.activity.task_id === turn.activity.task_id);
    if (!live) return setNote("研究进度已变化，请重新选择。");
    state.recall = null;
    input.value = "";
    state.mainEdit = null;
    state.drafts.delete(state.mode);
    focusMainTurn(state,live,focusMode);
    state.saveDraft?.(state);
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
function preferredResearch(state, latest) {
  const step = researchStepRequest(latest.text);
  if (!step || step === 1 || latest.activity?.gds?.checkpoint?.confirmed_topic) return latest;
  const matches = matchingResearch(state, step);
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

function preferredDefaultResearch(state, mode, turn) {
  return mode === "research" && turn ? preferredResearch(state,turn) : turn;
}
