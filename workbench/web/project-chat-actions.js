"use strict";

// ADR-0031 / ADR-0035. Commands come from trusted UI state or the current checkpoint.
// Model prose, quoted material and old timeline messages never become executable controls.
function bindChatActions({document, api, current, active, form, input, timeline, focusMode, setNote, render, childChat, refreshSoon}) {
  const byId = id => document.getElementById(id);
  const card = byId("project-chat-actions");
  const next = byId("project-chat-next-action"), skip = byId("project-chat-research-skip");
  const flow = byId("project-flow");
  let signature, owner, sendingChoice, choiceNote;
  const busy = turn => ["queued","starting","session_ready","running","stopping"].includes(
    (turn?.activity || turn?.task)?.status);
  const target = state => mainSkillTurn(state);
  const empty = state => !input.value && !state.attachment && !state.attachmentReading &&
    !state.pins.get(state.mode)?.length && !state.referenceChoice;
  function tell(message) {
    const feedback = card.querySelector("[role=status]");
    if (feedback) { feedback.textContent = message; feedback.hidden = false; }
    else setNote(message);
    input.focus();
  }
  function deliver(state, text, slot) {
    if (!empty(state)) return tell("保留了输入框里的草稿或引用。请先处理，再点击操作。");
    if (slot && !byId("guide-"+slot).value) {
      if (state.guideInputs?.[slot+"s"]?.length) return chooseGuideFile(document,state,active,slot);
      return setNote(slot === "brief" ? "请先选择一份简报，再开始编写 GDD。" : "请先选择一份 GDD。");
    }
    if (byId("project-chat-send").dataset.action === "stop" || byId("project-chat-send").disabled || state.request || state.mainSending || state.record?.dispatch)
      return tell("请先等待当前操作完成。");
    input.value = text;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    state.explicitDesign = true;
    try { form.requestSubmit(); } finally { delete state.explicitDesign; }
  }
  function runDesign(state, text, slot) {
    if (!empty(state)) return tell("草稿或引用已保留。请先处理后再开始新任务。");
    if (state.mode !== "design") focusMode("design");
    if (active(state)) deliver(state,text,slot);
  }
  const routes = {brief:"gds-create-game-brief",draft:"gds-gdd",direction:"gds-ux",narrative:"gds-create-narrative"};
  function inspect(state, id, slot) {
    const picker = slot && byId("guide-"+slot);
    if (picker && !picker.value) {
      return chooseGuideFile(document,state,active,slot,()=>inspect(state,id,slot));
    }
    const version = picker?.value, digest = picker?.dataset.digest;
    globalThis.studioNavigation?.().setRight(true);
    requestAnimationFrame(() => {
      if (!active(state)) return;
      const check = id === "mechanics";
      const node = check ? byId("rule-checks") : id === "catalog" ? document.querySelector(".ls-artifacts") :
        byId("flow-summary")?.querySelector('[data-action="'+id+'"]');
      if (!node || node.closest("[hidden]")) return setNote("当前版本还没有对应材料，请先核对 GDD 选择。");
      if (node.matches?.("button.delivery-action")) return node.click();
      if (check) node.open = true;
      if (version && picker.value === version && picker.dataset.digest === digest) {
        const selected = Array.from(node.querySelectorAll("button.ls-artifact")).find(item =>
          item.dataset.version === version && item.dataset.sha256 === digest);
        if (selected) selected.click();
        else if (node.querySelector("article")?.dataset.version !== version)
          setNote("请在项目成果中返回全部版本，核对所选文件。");
      }
      node.scrollIntoView({block:"nearest"});
      if (node.tagName === "BUTTON") node.focus({preventScroll:true});
    });
  }
  function visit(state, id, extract=false) {
    if (!active(state) || !state.loaded || state.request || state.mainSending || state.forking || state.record?.dispatch) return;
    if (id==="mechanics" && (extract || !flow.delivery?.root_id)) return openMechanics(document,state,active,focusMode,byId("project-chat-guide-note"),extract && tell);
    if (!Object.hasOwn(routes,id)) return inspect(state,id);
    if (flow.delivery?.project_id === state.project.id && flow.delivery.root_id)
      return tell("正在核对已选的交付版本。请先在摘要中结束选材，再切换创作流程。");
    if (state.mode === "design" && !empty(state)) return tell("已保留当前草稿。请先处理草稿或引用，再切换流程。");
    const version = byId("guide-brief").value;
    const source = state.guideInputs?.drafts?.find(x=>x.version_id === byId("guide-draft").value)?.source_id;
    const match = state.turns.findLast(t => {
      const g = t.activity?.gds;
      if (t.inherited || t.kind !== "design" || t.activity?.option_current === false || g?.workflow_id !== routes[id]) return false;
      if (id === "draft" && g.checkpoint.gdd_brief) return g.checkpoint.gdd_brief.version_id === version;
      if (g.checkpoint.branch_input) return g.checkpoint.branch_input.source_id === source;
      return true;
    });
    state.returnedUx = id==="draft" && uxStage(flow,state)?.saved ? state.guideSource : null;
    if (id === "direction" && source) state.revealDraft = byId("guide-draft").value;
    state.stageScreen = id;
    state.stageOperation = match?.operation_id;
    if (match) (state.mainTarget ??= {}).design = match.operation_id;
    focusMode("design");
    if (match) {
      const row = Array.from(timeline.children).find(node => node.dataset.operationId === match.operation_id);
      row?.scrollIntoView({block:"start"});
    }
  }
  function wireFlow() {
    if (!flow) return;
    const sync = () => {
      for (const row of flow.querySelectorAll("li[data-step]")) {
        row.tabIndex = 0;
        row.setAttribute("role","button");
      }
    };
    const observer = new MutationObserver(sync);
    observer.observe(flow,{childList:true});
    api.onClose?.(()=>observer.disconnect());
    sync();
    const navigate = event => {
      const row = event.target.closest("li[data-step]");
      const state = current();
      if (!row || !state || !active(state) || api.operation?.role === "observer") return;
      if (event.type === "keydown" && !["Enter"," "].includes(event.key)) return;
      event.preventDefault();
      visit(state,row.dataset.step);
    };
    flow.addEventListener("click",navigate);
    flow.addEventListener("keydown",navigate);
  }
  wireFlow();
  function draw(state) {
    state.reviewInterview = turn => active(state) && state.turns.some(t=>t.operation_id===turn.operation_id && !t.inherited && t.activity?.task_id===turn.activity.task_id) && focusMainTurn(state,turn,focusMode);
    const stage = state.mode === "design" && state.stageScreen;
    const turn = target(state), task = turn?.activity, gds = task?.gds;
    const point = mainPoint(state,turn), interview = stageQuestion(state,turn);
    const session = stageInterview(state,turn);
    const merged = childChat.mainGrill.compact(state,session);
    const proposal = gds?.checkpoint?.topic_proposal;
    const guides = state.guideInputs || {}, drafts = guides.drafts || [], briefs = guides.briefs || [];
    const hasDraft = Boolean(drafts.length || state.hasDesign);
    const ready = drafts.some(d=>draftStage(d)==='ready' && (!state.guideSource || d.source_id===state.guideSource));
    const ux = uxStage(flow,state);
    const waiting = designResumePoint(state), resume = Boolean(waiting || designStarted(state));
    const signed = flow?.delivery?.project_id === state.project.id && flow.delivery.root_id;
    const guide = byId("project-chat-guide");
    const answering = point && state.mode === "design" && (waiting === turn || !waiting);
    const interviewGuide = merged && state.mode === "design" && !busy(turn) &&
      (session.status !== "offered" || !signed && !point);
    const help = childChat.mainGrill.guidance(state,merged ? session : null,waiting,answering);
    if (interviewGuide) {
      const hint = byId("project-chat-guide-text");
      if (session.status === "offered") {
        hint.textContent = [hasDraft && state.guidance,help].filter(Boolean).join("\n");
      } else {
        hint.textContent = session.status === "completed" ? help : interviewProgress(session) + "，可提前结束。\n" + help;
      }
    } else if (!signed && api.operation?.role !== "observer" &&
        state.mode === "chat" && state.turns.length && resume) {
      guide.hidden = byId("project-chat-guide-show").hidden = true;
    }
    const choiceKey = mainTargetKey(state,turn);
    const pendingChoice = sendingChoice?.state === state && sendingChoice.key === choiceKey;
    const detail = choiceNote?.state === state && choiceNote.key === choiceKey ? choiceNote.text : "";
    const disabled = Boolean(pendingChoice || state.request || state.mainSending || state.record?.dispatch ||
      state.forking || state.grillBusy || state.replacing);
    const unavailable = ["loading","choose","checking"].includes(state.recall?.phase) ||
      !state.loaded || api.operation?.role === "observer";
    const canOrganize = guides.original_gdd && projectChatAllowsAttachment(state);
    const raw = canOrganize && state.attachment && !state.attachmentReading;
    const analysis = canOrganize && state.turns.findLast(t => t.kind === "design" ||
      t.kind === "chat" && t.attachment && t.text.split("\n")[0] === "原始GDD整理分析");
    const source = analysis?.kind === "chat" && !analysis.inherited && analysis.reply &&
      analysis.thread_id === state.threadId && analysis.operation_id !== state.dismissedActions && !state.referenceChoice
      && !signed && !state.stageScreen && !state.attachmentReading ? analysis.operation_id : null;
    const offer = flow?.deliveryAction;
    const handoff = !state.designNext?.extract && offer?.project === state.project.id && flow.delivery?.project_id === offer.project &&
      flow.delivery.generation === offer.generation && !busy(turn) && !answering && !raw && !source &&
      (state.mode === "chat" || state.mode === "design" && (signed || !stage || stage === "direction" && ux?.saved) && (!merged || session.status === "offered")) &&
      !(state.mode === "chat" && state.dismissedActions && state.dismissedActions === state.turns.at(-1)?.operation_id) && offer;
    const quiet = !handoff && !raw && !source && state.mode === "chat" && (state.threadId === null || !state.turns.length ||
      state.dismissedActions === state.turns.at(-1)?.operation_id);
    // Keep unique navigation shortcuts, including a pending task in another design stream.
    const shortcuts = !unavailable && state.mode !== "research" && !answering && !busy(turn) &&
      (!merged || session.status === "offered") && !(state.mode === "chat" && state.turns.length && resume);
    const route = next.dataset.route;
    next.hidden = !shortcuts || !(route === "saved-research" || route === "activity" ||
      route === "compose" && next.dataset.mode === "research" ||
      state.mode === "chat" && (route === "research" || quiet && (route !== "compose" || next.dataset.mode)));
    skip.hidden = skip.hidden || !shortcuts;
    const progress = state.mode === "design" && point && !busy(turn) &&
      globalThis.checkpointRecommendation?.(state,turn,point,interview && session);
    if (raw || source || progress || handoff) next.hidden = skip.hidden = true;
    if (unavailable || quiet && next.hidden && skip.hidden) {
      card.hidden = true;
      signature = null;
      return;
    }
    card.hidden = false;
    const key = JSON.stringify([state.threadId, state.mode, stage, state.turns.at(-1)?.operation_id,
      quiet, handoff, progress, raw && state.attachment.filename, source, interviewGuide, next.hidden, skip.hidden,
      choiceKey, help, session?.status, session?.in_flight?.status, merged, task?.can_repeat_search, pendingChoice, detail, task?.previous_question?.id, resume, waiting?.operation_id, task?.status, busy(turn), disabled,
      gds?.pending_reply !== undefined, state.needsResearch, state.dismissedActions,
      briefs.map(x=>x.version_id), drafts.map(x=>[x.version_id,draftStage(x)]), state.hasDesign, state.guideSource, state.designNext, ux?.saved, ux?.busy, signed]);
    const atBottom = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 90;
    if (owner !== state || signature !== key) {
      signature = key;
      owner = state; const title = document.createElement("strong"), buttons = document.createElement("div");
      const feedback = document.createElement("span");
      feedback.setAttribute("role","status");
      feedback.hidden = !detail;
      feedback.textContent = detail;
      buttons.append(next,skip);
      card.replaceChildren(title,buttons,feedback);
      if (quiet) { title.hidden = true; return; }
      if (!handoff && !progress && help && !interviewGuide && !raw && !source) {
        const hint = document.createElement("span");
        hint.className = "chat-step-help";
        hint.textContent = help;
        title.after(hint);
      }
      function action(label, click, primary=false, submit=false) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.disabled = submit && disabled;
        button.className = primary ? "action-go" : "action-other";
        button.addEventListener("click", () => {
          if (!active(state) || owner !== state || signature !== key || !card.contains(button) || button.disabled) return;
          click();
        });
        buttons.append(button);
        return button;
      }
      if (!progress && raw) {
        title.textContent = "仅支持 TXT，分析时会一并发送输入框里的补充说明";
        action("原始GDD整理分析",()=>{
          const send = byId("project-chat-send");
          if (send.disabled || send.dataset.action === "stop" || !state.attachment || state.attachmentReading)
            return tell("请先等待当前操作完成。");
          if (state.pins.get(state.mode)?.length || state.referenceChoice) return tell("请先移除其他引用，再单独整理原稿。");
          if (input.value.split("\n")[0] !== "原始GDD整理分析") {
            input.value = "原始GDD整理分析" + (input.value.trim() ? "\n" + input.value : "");
            input.dispatchEvent(new Event("input",{bubbles:true}));
          }
          form.requestSubmit();
        },true,true);
        return;
      }
      if (!progress && source) {
        title.textContent = "游戏简报可优先参考「" + analysis.attachment.filename + "」的整理结果";
        action("用这份分析创建简报",()=>{
          state.useOriginal = {original_gdd:source};
          try { runDesign(state,"创建简报，优先采用这份原稿分析"); }
          finally { delete state.useOriginal; }
        },true,true);
        action("继续讨论",()=>{state.dismissedActions=source; focusMode("chat");});
        return;
      }
      const send = (label,text,primary=true) => action(label,async ()=>{
        const update = message => { choiceNote = {state,key:choiceKey,text:message}; };
        const live = target(state);
        if (state.mainSending || state.request || state.record?.dispatch || !point || mainPoint(state,live)!==point ||
            live?.activity?.task_id!==task.task_id || byId("project-chat-send").dataset.action==="stop" ||
            byId("project-chat-send").disabled) return tell("请先等待当前操作完成。");
        if (state.record?.halted) return tell(state.viewError || "草稿未同步，请保留输入并重新打开工作台。");
        const pending = sendingChoice = {state,key:choiceKey};
        update("正在提交「" + label + "」…");
        draw(state);
        let notice;
        try {
          await childChat.sendMain(state,live,input,message=>{notice=message;},text);
        } catch {
          notice = "暂时无法确认发送结果，请先核对原步骤。";
        } finally {
          if (sendingChoice === pending) {
            sendingChoice = null;
            if (active(state)) {
              const entry = state.childReplies.get(projectChildId(live));
              update(notice || (entry?.submitted ? "回复已发送，正在处理这一步。" : "尚未确认提交，请核对当前步骤。"));
              draw(state);
            }
          }
        }
      },primary,true);
      const start = (label,text,slot,primary=true) => action(label,()=>runDesign(state,text,slot),primary,true);
      const startUx = (label,previous)=>action(label,()=>requestUx(flow,state,previous,
        ()=>active(state)&&owner===state&&key===signature,tell,()=>runDesign(state,"核对视觉与交互","draft")),!previous,true);
      function existingDraft() {
        const next = state.designNext;
        if (next?.id==="direction" && ux?.busy) action("查看视觉与交互任务",()=>visit(state,"direction"),true);
        else if (next?.id==="direction") startUx(next.label);
        else if (next?.id==="narrative") start(next.label,"创建叙事","draft");
        else if (next) action(next.label,()=>visit(state,next.id,next.extract),true);
        else action("查看 GDD 核验",()=>openGuideChecks(document,state,active,focusMode,state.guideSource,byId("project-chat-guide-note")),true);
        if (next?.reviewLater) action("查看待核对机制",()=>visit(state,"mechanics"));
        if (drafts.length) action("查看设计稿",()=>inspect(state,"catalog","draft"));
        if (drafts.length > 1) action("切换设计稿",()=>chooseGuideFile(document,state,active,"draft"));
      }
      const leave = () => {
        state.dismissedActions = state.mode === "chat" ? state.turns.at(-1)?.operation_id : null;
        focusMode("chat");
      };
      if (progress) showCheckpointRecommendation(progress,title,action,send,leave,{state,turn,tell,childChat,session});
      else if (handoff) {
        title.textContent = "交付";
        action(handoff.label,()=>handoff.id === "review" ? flow.openDelivery?.() : flow.openOwner?.(handoff.id,handoff.generation),true);
        if (state.mode === "design" || state.turns.length) action(state.mode === "design" ? "退出流程" : "继续讨论",leave);
      } else if (state.mode === "chat") {
        title.textContent = stageQuestion(state,waiting) ? "深入访谈" : waiting ? publicDesignLabel(waiting.activity.gds.workflow_id) : resume ? "GDD 创作" : "把讨论带入游戏设计";
        action(resume ? "继续上次工作" : "开始GDD创作",()=>resumeCreation(state,focusMode),true);
        action("继续讨论",leave);
      } else if (busy(turn)) {
        title.dataset.working = "true";
        title.textContent = "正在处理，可以继续聊天";
        action("返回普通聊天",leave);
      } else if (merged && session.status !== "offered") {
        childChat.mainGrill.controls(state,session,title,action,leave);
      } else if (point && gds?.pending_reply === undefined) {
        title.textContent = interview ? "深入访谈" : publicDesignLabel(gds.workflow_id);
        if (task.previous_question && !interview) action("上一步",()=>editPreviousQuestion(state,target(state),{document,api,target,active,empty,childChat}),false,true);
        if (!interview) {
          if (gds.mode === "guided" && gds.stage_review) send("采纳简报","采纳简报");
          else if (proposal) send("确认并开始公开搜索","C");
          else if (gds.checkpoint.choices?.length === 1 || !globalThis.bindCheckpointCard) for (const [i,choice] of (gds.checkpoint.choices || []).entries()) {
            const label = friendlyChoice(choice);
            if (label) send(label,choice,i===0);
          }
        }
        if (gds?.workflow_id === routes.draft) action("返回游戏简报",()=>visit(state,"brief"));
        if (ux?.saved && gds?.workflow_id===routes.direction && !interview && gds.source_id===state.guideSource)
          action("沿用已有成果",()=>visit(state,"draft"),true);
        else if ([routes.direction,routes.narrative].includes(gds?.workflow_id)) action("返回设计稿",()=>visit(state,"draft"));
        action("退出流程",leave);
      } else if (pausedResearch(turn)) {
        const done = gds.checkpoint?.completed_steps?.length || 0;
        title.textContent = done ? "公开研究已暂停 · 已保存 " + done + " 步" : "公开研究已暂停";
        if (task.can_repeat_search && !disabled && !state.branch) {
          const request = {workspaceId:state.workspace,projectId:state.project.id,name:state.project.name};
          const currentAttempt = () => active(state) && owner === state && signature === key &&
            !state.request && !state.mainSending && !state.record?.dispatch && api.operation?.role !== "observer" &&
            matchesExecutionAttempt(request,target(state)?.activity,task) && pausedResearch(target(state));
          appendResearchRepeat(document,buttons,state,turn,request,currentAttempt,api,refreshSoon,feedback);
        }
        action("查看暂停步骤",()=>revealPausedResearch(timeline, task.task_id),!task.can_repeat_search);
        action("退出流程",leave);
      } else if (state.mode === "research") {
        title.textContent = point ? "请在子会话核对上次回复" :
          task?.status === "completed" ? "公开研究已完成" : "公开研究";
        if (!point) action("填写研究主题",()=>input.focus(),true);
        action("返回设计流程",()=>focusMode("design"));
        action("退出流程",leave);
      } else if (signed) {
        title.textContent = "已选择交付版本";
        if (state.designNext?.extract) action(state.designNext.label,()=>visit(state,"mechanics",true),true);
        action("查看交付材料",()=>flow.openDelivery?.(),!state.designNext?.extract);
        action("退出流程",leave);
      } else if (point) {
        title.textContent = "请在子会话核对上次回复";
        action("退出流程",leave);
      } else if (stage) {
        title.textContent = publicDesignLabel(routes[stage]);
        if (stage === "brief") {
          if (briefs.length) {
            action("查看简报",()=>inspect(state,"catalog","brief"));
            if (briefs.length > 1) action("切换简报",()=>chooseGuideFile(document,state,active,"brief"));
            action("返回设计稿",()=>visit(state,"draft"),true);
          }
          start(briefs.length ? "另建简报" : "创建游戏简报","创建简报",null,!briefs.length);
        } else if (stage === "draft") {
          if (hasDraft) {
            existingDraft();
            action("返回游戏简报",()=>visit(state,"brief"));
            if (briefs.length) start("另建一版 GDD","生成 GDD","brief",false);
          } else if (!briefs.length) {
            title.textContent = "编写 GDD 之前需要采纳一份游戏简报";
            action("返回游戏简报",()=>visit(state,"brief"),true);
          } else {
            action("返回游戏简报",()=>visit(state,"brief"));
            start("开始编写 GDD","生成 GDD","brief");
          }
        } else {
          action("返回设计稿",()=>visit(state,"draft"));
          if (!ready) title.textContent = "请先完成一份可用的 GDD";
          else if (stage==="narrative") start("开始叙事设计","创建叙事","draft");
          else if (ux?.busy) title.textContent = "已有视觉与交互任务，请回到发起会话继续";
          else if (ux?.saved) { action("查看项目成果",()=>inspect(state,"catalog"),true); startUx("另做一版视觉与交互",ux.saved); }
          else startUx("开始视觉与交互设计");
        }
        action("退出流程",leave);
      } else {
        if (hasDraft) {
          title.textContent = "继续完善设计";
          existingDraft();
          action("返回游戏简报",()=>visit(state,"brief"));
        } else if (!briefs.length) {
          title.textContent = state.needsResearch ? "建议先做公开研究，也可以直接整理简报" : "从游戏简报开始";
          if (state.needsResearch) action("公开研究",()=>focusMode("research"));
          start("创建游戏简报","创建简报");
        } else {
          title.textContent = "简报已就绪";
          start("开始编写 GDD","生成 GDD","brief");
          action("返回游戏简报",()=>visit(state,"brief"));
        }
        if (merged) childChat.mainGrill.controls(state,session,title,action,leave);
        action("继续讨论",leave);
      }
    }
    if (atBottom) timeline.scrollTop = timeline.scrollHeight;
  }
  return draw;
}
function friendlyChoice(choice) {
  if (/^(?:c|continue|继续|continue to organization)$/i.test(choice)) return "继续";
  if (/^express\b/i.test(choice)) return "快速起草";
  if (/^facilitative\b/i.test(choice)) return "逐步引导";
  if (/^exit workflow$/i.test(choice)) return "完成并保存";
  if (/^full document$/i.test(choice)) return "查看完整文档";
  if (/^(yes|y)$/i.test(choice)) return "确认";
  if (/^(no|n)$/i.test(choice)) return "暂不";
  return choice.length <= 36 && /^[\p{L}\p{N} ，。？！·-]+$/u.test(choice) ? choice : "";
}
