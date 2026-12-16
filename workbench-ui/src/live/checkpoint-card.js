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

function bindCheckpointCard(document, api, active, children, openChild, render) {
  const panel = document.createElement("details");
  panel.id = "project-chat-checkpoint";
  panel.hidden = true;
  document.getElementById("project-chat-guide").after(panel);
  let owner, key, editor, submit, select, feedback, suggest, note, suggestion;
  let header, text, original, originalText, lastContent;
  const label = (choice, gds) => gds.checkpoint.topic_proposal && choice === "C" ? "确认并开始公开搜索" :
    friendlyChoice(choice) || choice;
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
      select = document.createElement("select");
      select.setAttribute("aria-label","本步骤选项");
      select.add(new Option("选择答复…",""));
      for (const choice of choices) select.add(new Option(label(choice,gds),choice));
      select.hidden = !choices.length;
      editor = document.createElement("textarea");
      editor.rows = 1;
      editor.placeholder = "只回复这个步骤…";
      editor.setAttribute("aria-label","子会话答复");
      submit = document.createElement("button");
      submit.type = "button";
      submit.textContent = "提交答复";
      line.append(select,editor,submit);
      feedback = document.createElement("div");
      suggest = document.createElement("button");
      suggest.type = "button";
      note = document.createElement("span");
      note.setAttribute("role","status");
      const inspect = document.createElement("button");
      inspect.type = "button";
      inspect.textContent = "查看子会话";
      inspect.onclick = () => { if (valid(state,turn)) openChild(state,mainSkillTurn(state)); };
      feedback.append(suggest,note,inspect);
      panel.replaceChildren(header,text,original,line,feedback);
      const write = value => {
        if (!valid(state,turn) || editor.disabled || !panel.contains(editor)) return;
        const live = mainSkillTurn(state);
        const draft = childDraftEntry({...state,discussion:false},live);
        Object.assign(draft,{text:value,checkpoint:point,key:projectChildCheckpoint(live)?.key,edit:draft.edit+1,note:""});
        state.saveDraft(state);
        render(state,{keepPosition:true});
      };
      editor.oninput = () => write(editor.value);
      select.onchange = () => { if (select.value) write(select.value); };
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
    select.value = choices.includes(current) ? current : "";
    editor.disabled = select.disabled = disabled;
    submit.disabled = disabled || !current.trim();
    // Only the question display changes. Never rewrite the editor, choices or submission target.
    const advice = !pending && !aside && currentCheckpointFeedback(state,turn,point);
    const source = question?.decision || question?.text || question?.question || gds.checkpoint.question || "核对本步骤后再提交。";
    const content = JSON.stringify([source,advice || null,Boolean(current)]);
    if (content !== lastContent) {
      lastContent = content;
      const status = {update:"问题已更新",stale:"原问题可能已过时",answer:"已有建议答复",restore:"已恢复原问题"};
      header.textContent = (question ? "深入访谈" : publicDesignLabel(gds.workflow_id)) + " · " + (status[advice?.kind] || "待核对");
      const changed = advice?.kind === "update" || advice?.kind === "stale";
      original.hidden = !changed;
      original.open = false;
      originalText.textContent = changed ? source : "";
      text.textContent = changed ? advice.text : advice?.kind === "answer" && current ?
        source + "\n建议回复：" + advice.text : source;
    }
    suggestion = advice?.kind === "answer" ? advice.text : "";
    suggest.hidden = Boolean(!suggestion || disabled || current);
    suggest.textContent = suggestion ? "填入建议 · " + (choices.includes(suggestion) ? label(suggestion,gds) : suggestion) : "";
    note.textContent = aside ? "正在子会话中暂时讨论，可在右侧切回答复。" :
      pending ? "原答复待核对，可在子会话查看。主聊天不受影响。" : entry?.note || "";
    lineVisibility();
  }
  function lineVisibility() {
    editor.parentElement.hidden = Boolean(editor.disabled && !editor.value && note.textContent);
  }
  return draw;
}
