"use strict";

// ADR-0031 / ADR-0035. Commands come from trusted UI state or the current checkpoint.
// Model prose, quoted material and old timeline messages never become executable controls.
function bindChatActions({document, api, current, active, form, input, timeline, focusMode, setNote, render}) {
  const byId = id => document.getElementById(id);
  const card = document.createElement("section");
  card.className = "chat-actions";
  card.setAttribute("aria-label", "创作操作");
  const flow = byId("project-flow");
  let signature, owner;
  const busy = turn => ["queued","starting","session_ready","running","stopping"].includes(
    (turn?.activity || turn?.task)?.status);
  const target = state => mainSkillTurn(state);
  const pending = state => state.turns.findLast(t => !t.inherited && t.activity?.option_current !== false &&
    (mainPoint(state,t) || busy(t)) && ["research","design"].includes(t.kind));
  const empty = state => !input.value && !state.attachment && !state.attachmentReading &&
    !state.pins.get(state.mode)?.length && !state.referenceChoice;
  function tell(message) {
    const feedback = card.querySelector("[role=status]");
    if (feedback) { feedback.textContent = message; feedback.hidden = false; }
    else setNote(message);
    input.focus();
  }
  function reveal(slot) {
    if (byId("project-chat-guide").hidden) byId("project-chat-guide-show").click();
    const select = byId("guide-" + slot);
    select.focus();
    select.scrollIntoView({block:"nearest"});
  }
  function deliver(state, text, slot) {
    if (!empty(state)) return tell("保留了输入框里的草稿或引用。请先处理，再点击操作。");
    if (slot && !byId("guide-"+slot).value) {
      reveal(slot);
      return setNote(slot === "brief" ? "请先选择一份简报，再开始编写 GDD。" : "请先选择一份 GDD。");
    }
    if (byId("project-chat-send").disabled || state.request || state.mainSending || state.record?.dispatch)
      return tell("请先等待当前操作完成。");
    input.value = text;
    input.dispatchEvent(new Event("input",{bubbles:true}));
    form.requestSubmit();
  }
  function runDesign(state, text, slot) {
    if (!empty(state)) return tell("草稿或引用已保留。请先处理后再开始新任务。");
    if (state.mode !== "design") focusMode("design");
    if (active(state)) deliver(state,text,slot);
  }
  function draw(state) {
    const turn = target(state), task = turn?.activity, gds = task?.gds;
    const point = mainPoint(state,turn), interview = stageQuestion(state,turn);
    const proposal = gds?.checkpoint?.topic_proposal;
    const guides = state.guideInputs || {};
    const waiting = pending(state);
    const signed = flow?.delivery?.project_id === state.project.id && flow.delivery.root_id;
    const disabled = Boolean(state.request || state.mainSending || state.record?.dispatch ||
      state.forking || state.grillBusy || state.replacing);
    const key = JSON.stringify([state.threadId, state.mode, state.turns.at(-1)?.operation_id,
      mainTargetKey(state,turn), waiting?.operation_id, task?.status, busy(turn), disabled,
      gds?.pending_reply !== undefined, state.needsResearch, state.dismissedActions,
      guides.briefs?.map(x=>x.version_id), guides.drafts?.map(x=>[x.version_id,x.ready]), signed]);
    if (!state.loaded || api.operation?.role === "observer" || state.threadId === null && state.mode === "chat" ||
        state.mode === "chat" && (!state.turns.length || state.dismissedActions === state.turns.at(-1)?.operation_id)) {
      card.remove();
      byId("project-chat-guide").classList.remove("has-design-actions");
      signature = null;
      return;
    }
    const atBottom = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 90;
    if (owner !== state || signature !== key) {
      signature = key;
      owner = state;
      const title = document.createElement("strong"), buttons = document.createElement("div");
      const feedback = document.createElement("span");
      feedback.setAttribute("role","status");
      feedback.hidden = true;
      card.replaceChildren(title,buttons,feedback);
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
      }
      const send = (label,text,primary=true) => action(label,()=>deliver(state,text),primary,true);
      const start = (label,text,slot,primary=true) => action(label,()=>runDesign(state,text,slot),primary,true);
      const leave = () => {
        state.dismissedActions = state.turns.at(-1)?.operation_id;
        focusMode("chat");
      };
      if (state.mode === "chat") {
        title.textContent = waiting ? "还有一项创作任务" : "把讨论带入游戏设计";
        if (waiting) action("继续上次工作",()=>focusMainTurn(state,waiting,focusMode),true);
        if (waiting?.kind !== "design") action("开始GDD创作",()=>focusMode("design"),!waiting);
        action("继续讨论",leave);
      } else if (busy(turn)) {
        title.textContent = "正在处理，可以继续聊天";
        action("返回普通聊天",leave);
      } else if (point && gds?.pending_reply === undefined) {
        title.textContent = interview ? "深入访谈" : publicDesignLabel(gds.workflow_id);
        if (!interview) {
          if (gds.mode === "guided" && gds.stage_review) send("采纳简报","采纳简报");
          else if (proposal) send("确认并开始公开搜索","C");
          else for (const [i,choice] of (gds.checkpoint.choices || []).entries()) {
            const label = friendlyChoice(choice);
            if (label) send(label,choice,i===0);
          }
        }
        action(interview || !buttons.children.length ? "回答问题" : "修改建议",()=>input.focus());
        action("退出流程",leave);
      } else if (state.mode === "research") {
        title.textContent = point ? "请在子会话核对上次回复" : "公开研究";
        if (!point) action("填写研究主题",()=>input.focus(),true);
        action("返回设计流程",()=>focusMode("design"));
        action("退出流程",leave);
      } else if (signed) {
        title.textContent = "已选择交付版本";
        action("查看交付材料",()=>globalThis.studioNavigation?.().setRight(true),true);
        action("退出流程",leave);
      } else if (point) {
        title.textContent = "请在子会话核对上次回复";
        action("退出流程",leave);
      } else {
        const briefs = guides.briefs || [], drafts = guides.drafts || [];
        if (!briefs.length) {
          title.textContent = state.needsResearch ? "建议先做公开研究，也可以直接整理简报" : "从游戏简报开始";
          if (state.needsResearch) action("公开研究",()=>focusMode("research"));
          start("创建游戏简报","创建简报");
        } else {
          title.textContent = drafts.length ? "继续完善设计" : "简报已就绪";
          start("开始编写 GDD","生成 GDD","brief");
          if (drafts.some(item=>item.ready)) start("核对视觉与交互","核对视觉与交互","draft",false);
          start("另建简报","创建简报",null,false);
        }
        action("继续讨论",leave);
      }
    }
    if (card.parentNode !== form.parentNode) form.before(card);
    byId("project-chat-guide").classList.toggle("has-design-actions",state.mode==="design" && !signed);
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
