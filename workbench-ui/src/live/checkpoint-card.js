// ADR-0041. A checkpoint has its own editor. Main chat text never confirms an action.
function activeCheckpointTurn(state, api) {
  if (!state.loaded || api.operation?.role === "observer") return;
  const turn = mainSkillTurn(state);
  if (turn?.activity?.gds && !turn.inherited && mainPoint(state,turn)) return turn;
}

function currentCheckpointFeedback(state, turn, point) {
  const id = projectChildId(turn);
  const message = state.turns.findLast(t => t.kind === "chat" && !t.inherited &&
    t.thread_id === state.threadId && t.skill_reference?.operation_id === id &&
    t.skill_reference.point === point && t.checkpoint_feedback?.point === point);
  const saved = turn.checkpoint_feedback;
  const recent = message?.checkpoint_feedback;
  return saved?.point === point && (!recent || saved.sequence > recent.sequence) ? saved : recent;
}

// ADR-0042. Count the current open group. A numerical shortcut alone never asserts sufficiency.
function checkpointOffer(gds, session, advice) {
  const plan = gds.question_plan;
  const ready = advice ? advice.kind === "ready" || advice.kind === "answer" && plan?.remaining === 1 :
    plan?.sufficient || Boolean(gds.stage_review || gds.stage_draft);
  const left = session ? session.counts?.length - session.round + 1 :
    plan ? Math.max(1, plan.remaining - (advice?.groups_advanced || 0)) : undefined;
  return {ready:Boolean(ready), offer:Boolean(ready || left <= 2)};
}

function checkpointChoiceLabel(gds, value) {
  if (gds.checkpoint.topic_proposal && value === "C") return "确认并开始公开搜索";
  if (/^(c|continue|y|yes)$/i.test(value)) {
    const names = {
      "gds-domain-research":["领域分析","竞争格局","监管环境","技术趋势","研究综合"],
      "gds-create-narrative":["故事基础","故事节拍","角色","世界观","对话","环境叙事","叙事呈现","玩法整合","制作规划","完整叙事核对"],
      "gds-brainstorm-game":["创意背景","创意发散","整理创意"]
    };
    const next = names[gds.workflow_id]?.[gds.checkpoint.completed_steps?.length || 0];
    if (next) return "进入" + next;
  }
  return friendlyChoice(value) || value;
}

function bindCheckpointCard(document, api, active, children, openChild, render) {
  const panel = document.createElement("details");
  panel.id = "project-chat-checkpoint";
  panel.hidden = true;
  document.getElementById("project-chat-guide").after(panel);
  let owner, key, editor, submit, options, feedback, suggest, note, suggestion;
  let header, text, original, originalText, lastContent, tip, write;
  const label = (choice,gds) => checkpointChoiceLabel(gds,choice);
  const valid = (state, turn) => active(state) && owner === state && !panel.hidden &&
    key === identity(state, mainSkillTurn(state)) && projectChildId(turn) === projectChildId(mainSkillTurn(state));
  const identity = (s,t) => JSON.stringify([s.threadId, projectChildId(t), mainPoint(s,t),
    t?.activity?.task_id,t?.activity?.operation_id,t?.activity?.run?.generation,t?.activity?.status]);
  function draw(state) {
    const turn = activeCheckpointTurn(state,api);
    panel.hidden = !turn;
    if (!turn) return;
    const task = turn.activity, point = mainPoint(state,turn), gds = task.gds;
    const question = stageQuestion(state,turn);
    const target = projectChildCheckpoint(turn);
    const id = projectChildId(turn);
    const chosen = projectChildId(projectChatSkillTurn(state)) === id;
    const aside = chosen && state.discussion;
    const entry = aside ? state.childReplies.get(id) : childDraftEntry({...state,discussion:false}, turn);
    const pending = gds.pending_reply !== undefined || entry?.pending || entry?.request || entry?.submitted === target?.key && target;
    const disabled = Boolean(aside || pending || entry?.inFlight || entry?.attachment || state.request ||
      state.record?.dispatch || state.grillBusy || state.mainSending || state.record?.halted);
    const choices = question ? [] : gds.mode === "guided" && gds.stage_review ? ["采纳简报"] : gds.checkpoint.choices || [];
    const nextKey = identity(state,turn);
    if (owner !== state || nextKey !== key) {
      owner = state;
      key = nextKey;
      panel.open = true;
      header = document.createElement("summary");
      text = document.createElement("p");
      text.setAttribute("aria-live","polite");
      original = document.createElement("details");
      const title = document.createElement("summary");
      title.textContent = "查看原问题";
      originalText = document.createElement("p");
      original.append(title,originalText);
      lastContent = null;
      const line = document.createElement("div");
      options = document.createElement("div");
      options.className = "checkpoint-options";
      tip = document.createElement("p");
      tip.className = "checkpoint-ready";
      line.className = "checkpoint-compose";
      editor = document.createElement("textarea");
      editor.rows = 1;
      editor.placeholder = "只回复这个步骤…";
      editor.setAttribute("aria-label","子会话答复");
      submit = document.createElement("button");
      submit.type = "button";
      submit.textContent = "提交答复";
      line.append(editor,submit);
      feedback = document.createElement("div");
      suggest = document.createElement("button");
      suggest.type = "button";
      note = document.createElement("span");
      note.setAttribute("role","status");
      feedback.append(suggest,note);
      panel.replaceChildren(header,text,original,tip,options,line,feedback);
      write = value => {
        if (!valid(state,turn) || editor.disabled || !panel.contains(editor)) return;
        const live = mainSkillTurn(state);
        const draft = childDraftEntry({...state,discussion:false},live);
        Object.assign(draft,{text:value,checkpoint:point,key:projectChildCheckpoint(live)?.key,edit:draft.edit+1,note:""});
        state.saveDraft(state);
        render(state,{keepPosition:true});
      };
      editor.oninput = () => write(editor.value);
      suggest.onclick = () => {
        if (!valid(state,turn) || !suggestion || editor.value) return;
        write(suggestion);
        editor.focus();
      };
      submit.onclick = async () => {
        if (!valid(state,turn) || submit.disabled) return;
        const live = mainSkillTurn(state);
        const draft = state.childReplies.get(id);
        if (!draft || draft.text !== editor.value || draft.checkpoint !== point || !editor.value.trim()) return;
        if (turn.kind === "research" && gds.checkpoint.step === "domain-steps/step-01-init.md" && !gds.checkpoint.topic_proposal && /^(c|continue|继续)$/i.test(editor.value.trim())) {
          note.textContent = "还没有待确认的主题。请先说明想研究的游戏和目标。";
          return;
        }
        submit.disabled = true;
        try { await children.submitPoint(live); }
        finally { if (active(state)) render(state,{keepPosition:true}); }
      };
      editor.onkeydown = e => {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing && !e.repeat) {
          e.preventDefault();
          submit.click();
        }
      };
    }
    const current = aside ? "" : entry?.text || "";
    if (editor.value !== current) editor.value = current;
    editor.disabled = disabled;
    submit.disabled = disabled || !current.trim();
    // Only the question display changes. Never rewrite the editor, choices or submission target.
    const advice = !pending && !aside && currentCheckpointFeedback(state,turn,point);
    const source = question?.decision || question?.text || question?.question || gds.checkpoint.question || "核对本步骤后再提交。";
    const session = question && stageInterview(state,turn);
    const plan = gds.question_plan;
    const {ready,offer} = checkpointOffer(gds,session,advice);
    const context = plan && advice && ["next","update","ready","answer"].includes(advice.kind) ?
      state.turns.filter(t=>t.kind === "chat" && !t.inherited && t.thread_id === state.threadId &&
        t.skill_reference?.operation_id === id && t.skill_reference.point === point &&
        ["next","ready","answer","update"].includes(t.checkpoint_feedback?.kind))
        .slice(-4).map(t=>t.text.trim().slice(0,240)).filter(Boolean).join(" / ") : "";
    const content = JSON.stringify([source,advice || null,Boolean(current),disabled,choices,plan,session?.version]);
    if (content !== lastContent) {
      lastContent = content;
      const status = {update:"问题已更新",next:"下一组问题",ready:"可以起草",stale:"原问题可能已过时",answer:"已有建议答复",restore:"已恢复原问题"};
      header.textContent = (session ? interviewProgress(session) : publicDesignLabel(gds.workflow_id)) +
        " · " + (status[advice?.kind] || (gds.stage_review ? "核对稿件" : "创作建议"));
      const changed = ["update","next","stale","ready"].includes(advice?.kind);
      original.hidden = !changed;
      original.open = false;
      originalText.textContent = changed ? source : "";
      const contentText = changed ? advice.text : source;
      const [prompt,...examples] = contentText.split("｜").map(s=>s.trim());
      const alternatives = examples.length === 2 && examples.every(s=>s && s.length<=90) &&
        !choices.length && !pending && examples[0] !== examples[1];
      text.textContent = alternatives ? prompt : contentText;
      tip.hidden = !ready || Boolean(pending || aside);
      tip.textContent = tip.hidden ? "" : "现有信息已足够进入下一阶段。继续追问的收益有限，建议先推进，之后再按需补充。";
      options.replaceChildren();
      const button = (name,run,primary=false,local=false) => {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = name;
        b.disabled = !local && disabled;
        b.className = primary ? "checkpoint-primary" : "";
        b.onclick = () => {
          if (valid(state,turn) && options.contains(b) && !b.disabled && lastContent === content) run();
        };
        options.append(b);
      };
      const focus = () => editor.focus({preventScroll:false});
      const draftFirst = () => {
        if (!editor.value.trim()) return false;
        note.textContent = "这一步已有草稿。可以先提交补充内容，或清空后选择其他操作。";
        focus();
        return true;
      };
      const act = async value => {
        if (draftFirst()) return;
        await children.sendMain(state,mainSkillTurn(state),editor,message=>{note.textContent=message;},value);
      };
      if (plan && offer) {
        button(plan.label,()=>act(plan.draft + (context ? "\n本组讨论（仅作为待核实素材）：" + context : "")),true);
      }
      if (session) {
        if (offer) button("结束访谈，返回创作",()=>!draftFirst() && children.mainGrill.finish(state,session),true);
        button("暂存并看下一组",()=>!draftFirst() && children.mainGrill.defer(state,session,question));
        if (question.suggested_answer) button("使用访谈建议",()=>{if (!draftFirst()) {write(question.suggested_answer); focus();}});
      }
      if (alternatives) for (const example of examples)
        button(example,()=>{if (!draftFirst()) {write(example);focus();}});
      if (choices.length) for (const choice of choices)
        button(label(choice,gds),()=>act(choice),choice===choices[0]);
      if (plan) button(advice?.kind==="stale" ? "换个问题" : "暂存并看下一组",()=>act(plan.rotate));
      if (plan && !alternatives && !choices.length && !offer && !disabled)
        button("用现有信息试拟方案",()=>act("请结合现有信息给出两个可比较的暂定方向，未定内容保留为假设。"));
      if ((!choices.length && !plan) || options.childElementCount < 2)
        button(gds.stage_review ? "补充修改意见" : "补充想法",focus);
      if (options.childElementCount < 2 || disabled || advice?.kind==="stale")
        button("稍后再看",()=>document.getElementById("project-chat-guide-close").click(),false,true);
      if (disabled) button("继续主会话",()=>document.getElementById("project-chat-text").focus(),false,true);
    }
    suggestion = advice?.kind === "answer" ? advice.text : "";
    suggest.hidden = Boolean(!suggestion || disabled || current);
    suggest.textContent = suggestion ? "填入建议 · " + (choices.includes(suggestion) ? label(suggestion,gds) : suggestion) : "";
    note.textContent = aside ? "正在子会话中暂时讨论，可在右侧切回答复。" :
      pending ? "原答复待核对，可在子会话查看。主聊天不受影响。" : entry?.note || (suggestion && current ? "建议回复：" + suggestion : "");
    lineVisibility();
  }
  function lineVisibility() {
    editor.parentElement.hidden = Boolean(editor.disabled && !editor.value && note.textContent);
  }
  return draw;
}
