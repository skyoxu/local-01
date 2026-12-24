"use strict";

// The service keeps one counter per possible round, not one per question.
function interviewProgress(session) {
  const round = session.round || session.asked?.at(-1)?.round;
  const total = session.counts?.length;
  return round ? "访谈第 " + round + (total ? " / " + total : "") + " 轮" : "深入访谈";
}

// AD-6/8/9, ADR-0031/35. Reading or rendering an interview never dispatches a question.
function bindStageInterview(document, api, active, scope, render, refresh, redraw, main = false) {
  const route = "/api/projects/interview";
  const selected = state => stageInterview(state, main ? mainSkillTurn(state) : projectChatSkillTurn(state));
  const isCurrent = (state, session) => active(state) && selected(state)?.id === session.id &&
    selected(state).version === session.version;

  async function change(state, session, action, fields={}, entry, input) {
    if (!isCurrent(state, session) || state.grillBusy || api.operation?.role === "observer") return;
    const task = session.offer.task_id;
    const owner = {...scope(state), thread_id:state.threadId ?? null};
    const request = {...owner, stage_task:task, interview_id:session.id, revision:session.project_revision,
      operation_id:crypto.randomUUID(), version:session.version, action, ...fields};
    state.grillBusy = session.id;
    state.grillNote = null;
    const edit = entry?.edit;
    const flight = {request:{...request, text:request.answer}, interviewEntry:entry, edit};
    function accepted(revision) {
      if (state.record) finishChildDispatch(state, flight, revision);
      if (request.view_guard?.button_answer) return;
      if (entry.edit === edit && entry.text === request.answer) {
        entry.text = "";
        entry.versions = [];
        if (active(state) && state.childReplies.get(projectChildId(projectChatSkillTurn(state))) === entry)
          input.value = "";
      } else {
        const child = request.view_guard?.child ?? projectChildId(projectChatSkillTurn(state));
        entry.checkpoint = interviewEditPoint(state.earlierDrafts, child, request.operation_id);
        entry.key = undefined;
      }
    }
    if (entry) {
      entry.inFlight = true;
      if (state.record) state.record.dispatch = flight;
    }
    render(state);
    try {
      if (action === "close_attempt" || action === "retry_dispatch") {
        const flight = session.in_flight;
        const receipt = await api("/api/projects/execution/interview-recovery", {
          ...owner, ...fields, operation_id:request.operation_id, base_revision:session.project_revision,
          version:session.version, generation:flight.generation, action,
        });
        const retry = action === "retry_dispatch";
        if (receipt.operation_id !== request.operation_id || receipt.project_id !== state.project.id ||
            receipt.interview_id !== session.id || receipt.task_id !== flight.task_id ||
            receipt.generation !== flight.generation + Number(retry) ||
            receipt.status !== (retry ? "queued" : "attempt_closed")) throw new Error("请重新核对原派工回执。");
        state.grillNote = {id:session.id, text:retry ? "原任务已重新排队。" : "原尝试已结束。未自动重新派工。"};
        return;
      }
      if (action !== "next") {
        const saved = await api(route, request);
        if (saved.project_id !== state.project.id || saved.id !== session.id || saved.offer.task_id !== task ||
            saved.operation_id !== request.operation_id || saved.version !== session.version + 1)
          throw new Error("请核对原访谈回执。");
        if (entry) accepted(saved.view_revision);
        if (state.guideInputs.interviews[task]?.version <= saved.version) state.guideInputs.interviews[task] = saved;
        if (!isCurrent(state, saved)) return;
        if (!main) state.discussion = false;
        session = saved;
      }
      if (action === "next" || action === "accept" || ((action === "defer" || (action === "answer" && session.dialogue)) && session.status === "active" &&
          !session.in_flight && !session.asked.some(q=>q.status === "awaiting_answer") && session.frontier?.length)) {
        const receipt = await api("/api/projects/execution/interview-next", {...owner, operation_id:crypto.randomUUID(),
          interview_id:session.id, base_revision:session.project_revision, version:session.version});
        if (receipt.interview_id !== session.id || receipt.project_id !== state.project.id)
          throw new Error("请核对原追问任务。");
      }
    } catch (error) {
      if (entry && state.record) {
        // A navigation may abort fetch after the service consumed the answer. Keep
        // the guarded tab copy until an exact receipt or a new view read settles it.
        if (state.record.dispatch === flight && !(error.status >= 400 && error.status < 500)) {
          flight.confirmInterview = () => {
            const current = state.guideInputs?.interviews?.[task];
            const answer = current?.asked?.find(q => q.id === request.question_id);
            if (current?.id !== session.id || current.offer.task_id !== task || answer?.status !== "answered" ||
                answer.answer_operation_id !== request.operation_id || answer.answer !== request.answer) return;
            accepted(request.view_guard.revision + Number(!request.view_guard.button_answer));
            entry.inFlight = false;
            state.grillNote = null;
          };
          state.grillNote = {id:session.id, text:"访谈回执待核对。可继续编辑，请刷新核对原回答。"};
          return;
        }
        if (state.record.dispatch === flight) delete state.record.dispatch;
        if (error.code === "operation_conflict") childConflict(state);
      }
      state.grillNote = {id:session.id, text:error.message};
    } finally {
      if (entry && !flight.confirmInterview) entry.inFlight = false;
      state.grillBusy = null;
      if (active(state)) {
        redraw(state);
        refresh(state);
      }
    }
  }

  function answer(state, turn, entry, input, button = false, questionView) {
    const session = stageInterview(state, turn);
    const question = stageQuestion(state, turn);
    if (!question || entry.checkpoint !== question.id || entry.attachment || (!button && entry.text !== input.value) ||
        entry.pending || entry.request || !input.value.trim()) return;
    if (/^(c|continue|继续)$/i.test(input.value.trim())) {
      entry.note = "请写下具体决定，或暂停访谈。";
      render(state);
      return;
    }
    entry.note = "";
    return change(state, session, "answer", {question_id:question.id, answer:input.value,
      ...(questionView ? {question_view:questionView} : {}),
      view_guard:childGuard(state, turn, entry, question.id, button)}, entry, input);
  }

  // AD-6/9. Prepare an explicit new branch input. Never select a delivery member or dispatch here.
  function narrativeRevision(state, session, card) {
    const revision = session.adoption.revision;
    const draft = state.guideInputs.drafts.find(item => item.source_id === session.offer.input_id);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "quiet";
    button.textContent = "准备重新生成叙事";
    const hint = document.createElement("p");
    card.append(button, hint);
    const input = document.getElementById("project-chat-text");
    const picker = document.getElementById("guide-draft");
    const tree = () => document.getElementById("project-flow")?.delivery;
    const ready = () => isCurrent(state, session) && !state.request && !state.grillBusy &&
      api.operation?.role === "operator" && state.mode === "design" && state.record && !input.disabled &&
      !input.value && !state.pins.get("design")?.length && !state.attachment && !state.referenceChoice &&
      !tree()?.root_id && !picker.disabled && draft?.ready && picker.value === draft.version_id;
    const guide = draft ? "请在项目目录下进入设计流程，选择原 GDD「" + draft.filename + "」" +
      draft.version_id.slice(0,10) + "，并保留空白主输入框。" : "原 GDD 已不可用，请核对项目版本。";
    hint.textContent = guide;
    button.disabled = !!session.stale_reason || !draft?.ready || api.operation?.role !== "operator";
    button.addEventListener("click", async () => {
      if (!ready()) { hint.textContent = "没有更改草稿。" + guide; return; }
      const text = "重新生成叙事设计。请以引用稿中的访谈决定为依据，保留其他内容，另存为新版本。";
      const record = state.record, generation = tree()?.generation;
      button.disabled = true;
      try {
        const reply = await api("/api/projects/artifacts/mentions", {...scope(state),
          thread_id:record.address.thread_id, slot:"design", child:null, checkpoint:null, text,
          pins:{draft:draft.version_id}, ...(generation != null && {delivery_generation:generation})});
        const item = reply.artifacts.find(i => i.version_id === revision.version_id && i.sha256 === revision.sha256);
        if (!ready() || record !== state.record || generation !== tree()?.generation || !item ||
            reply.project_id !== state.project.id || reply.workspace_id !== state.workspace) throw new Error();
        state.versions.set(item.version_id, item);
        state.pins.set("design", [item.version_id]);
        input.value = text;
        input.dispatchEvent(new Event("input", {bubbles:true}));
        redraw(state);
        input.focus();
        hint.textContent = "已引用本次修订。请核对主输入框后发送。";
      } catch {
        hint.textContent = "未能核对原稿或修订。请刷新并确认选中的 GDD。";
      } finally { button.disabled = false; }
    });
  }
  // Main conversation has one action row. Keep question text, citations and decisions in the transcript.
  function compact(state, session) {
    return main && globalThis.bindChatActions && api.operation?.role !== "observer" && !session?.stale_reason &&
      ["offered","active","paused","completed"].includes(session?.status) && (session.status !== "offered" || !state.stageScreen);
  }
  function purpose(offer, short = false) {
    const focus = {
      "gds-create-game-brief":["明确简报中的设计取舍","先服务哪类玩家、第一版保留哪些玩法"],
      "gds-gdd":["补全设计稿中的玩法规则","一轮何时结束、受限操作怎么处理"],
      "gds-create-narrative":["理清玩家选择与剧情的关系","哪个决定会改变剧情、何时让玩家看到后果"],
      "gds-ux":["明确界面与操作反馈","先显示什么、操作失败后怎样重试"],
    }[offer.stage] || ["明确稿件里的设计取舍","哪些内容需要优先验证"];
    return short ? "这轮帮你" + focus[0] + "。" :
      "访谈能帮你" + focus[0] + "，比如" + focus[1] + "。可跳过，不影响后续创作。";
  }

  function guidance(state, session, waiting, answering) {
    if (state.mode === "chat" && waiting) {
      const saved = stageInterview(state,waiting);
      if (saved?.status === "paused") return "访谈已暂停。选「继续上次工作」可回到访谈，再决定是否继续。";
      if (stageQuestion(state,waiting)) return "原问题已保留。选「继续上次工作」回到访谈，或留在这里自由讨论。";
      if (mainPoint(state,waiting)) return "选「继续上次工作」回到原问题。普通聊天不会提交回答。";
    }
    if (session?.status === "offered") return purpose(session.offer);
    if (session?.status === "completed") return session.asked.some(q=>q.status==="answered") ? "采纳会将所选回答另存为新修订。不采纳会保留原稿和访谈记录。" : "没有已回答的问题，可结束访谈返回创作。";
    if (session?.status === "paused") return "问题和回答已保留。选「继续访谈」接着上次的进度，或退出流程去聊天。";
    if (session?.status === "active") {
      if (session.asked?.some(q => q.status === "awaiting_answer"))
        return purpose(session.offer,true) + "在步骤卡中回答，采纳后才会修订稿件。退出后可点「继续上次工作」回来。";
      if (session.in_flight?.status === "paused") return "请先核对原追问的结果，避免重复提交。";
      if (session.in_flight && !["failed","invalid_result","unavailable"].includes(session.in_flight.status))
        return "可以先退出流程去聊天，稍后用「继续上次工作」查看进度。";
      return "可采纳一条回答并另存为新修订，也可以继续追问。暂停会保留问题和回答。";
    }
    if (answering) return "在步骤卡中回答或提出修改。退出流程后，可用「继续上次工作」回到这里。";
    return "";
  }

  function controls(state, session, title, action, leave) {
    const {status, offer, asked=[], in_flight:flight} = session;
    function command(label, name, fields, primary=false) {
      return action(label,()=>change(state,session,name,typeof fields==="function"?fields():fields),primary,true);
    }
    if (status === "offered") {
      for (const file of offer.materials) {
        const button = command(interviewInvitation(file), "accept", {version_id:file.version_id});
        button.title = "围绕「" + file.filename + "」继续追问";
      }
      command("跳过访谈","decline");
      return;
    }
    const paused = status === "paused";
    title.textContent = paused ? "访谈已暂停" : "深入访谈";
    const choosing = (!flight || ["failed","invalid_result","unavailable"].includes(flight.status)) &&
      interviewDecision(state,session,title,command);
    if (status === "completed") {
      title.textContent = choosing ? "访谈已结束 · 是否采纳回答？" : "访谈已结束";
      if (!choosing) command("返回创作","end",{},true);
    } else if (paused) command("继续访谈","resume",{},!choosing);
    else if (!asked.some(q=>q.status === "awaiting_answer")) {
      if (!flight || ["failed","invalid_result","unavailable"].includes(flight.status))
        command("下一轮追问","next",{},!choosing);
      else if (flight.status === "paused") title.textContent = "追问已暂停，请在子会话核对";
      else { title.textContent = "正在准备追问"; title.dataset.working = "true"; }
    }
    if (status === "active") command("暂停并返回原步骤","pause");
    if (!choosing && status !== "completed") command("不采纳","end");
    action("退出流程",leave);
  }

  function append(state, session, rows) {
    const {status, source, offer, asked=[], in_flight:flight} = session;
    const merged = compact(state,session);
    const action = (row, label, command, fields) => {
      if (session.stale_reason) return;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "quiet";
      button.textContent = label;
      button.disabled = Boolean(state.grillBusy || api.operation?.role === "observer");
      button.addEventListener("click", typeof command==="function" ? command : () => change(state, session, command, fields));
      row.append(button);
      return button;
    };
    const row = (label, text, role="status") => {
      const card = projectChatMessage(document, label, text, role);
      rows.push(card);
      return card;
    };
    const name = file => file.filename + " · " + file.version_id.slice(0, 10);
    if (status === "offered" || status === "declined") {
      const fresh = status === "offered";
      if (merged) {
        if (state.grillNote?.id === session.id) row("请核对访谈",state.grillNote.text);
        return;
      }
      const prompt = row("深入访谈", fresh ? purpose(offer) : "已跳过访谈。");
      for (const file of offer.materials) {
        const button = action(prompt, interviewInvitation(file,fresh), "accept", {version_id:file.version_id});
        if (button) button.title = "围绕「" + file.filename + "」继续追问";
      }
      if (fresh) action(prompt, "跳过访谈", "decline");
    } else if (status === "adopted" || status === "ended") {
      row("已回到原步骤", session.adoption ? "已保存新修订 · " + name(session.adoption.revision) : "未采纳，原文件不变。");
      if (session.adoption && offer.stage === "gds-create-narrative") {
        narrativeRevision(state, session, row("叙事修订草稿",
          "尚未进入交付包。准备后，请核对引用并发送。完成新叙事并核验后，在原 GDD 的交付树选入新版本，再预审。"));
      }
    } else {
      if (!merged) row("深入访谈", name(source) + " · " + interviewProgress(session) + "，每轮至多六问");
      for (const q of asked) {
        const citation = q.sources[0];
        row("第 " + q.round + " 轮 · " + name(source) + " · 第 " + citation.line + " 行",
          q.decision + "\n影响 · " + q.impact + (q.suggested_answer ? "\n建议 · " + q.suggested_answer : ""), "assistant");
        if (q.status === "answered") row("你的回答", q.answer_preview ?? q.answer, "creator");
      }
      if (session.stale_reason) {
        const reason = session.stale_reason === "project_revision_changed" ? "项目修订已变化" : "原材料已失效";
        row("历史访谈", reason + "，仅可查看原问题和回答。请在新的成稿上开始访谈。");
        return;
      }
      if (merged) {
        if (state.grillNote?.id === session.id) row("请核对访谈",state.grillNote.text);
        return;
      }
      const card = row("访谈操作", status === "paused" ? "已暂停，答案和问题已保留。" :
        status === "completed" ? (session.stop_reason || "本次访谈已结束。") + (asked.some(q=>q.status==="answered")?"可选择一条回答修订原稿。":"原文不变。") :
        main && flight ? "追问正在处理，请在子会话查看进展。" :
        flight ? "追问任务 · " + (projectChatStatuses[flight.status] || flight.status) +
          (flight.diagnostic ? " · " + flight.diagnostic : "") : "回答不会自动修改文件。");
      if (status !== "paused" && status !== "completed") markChatWork(card, flight);
      if (!main && flight?.status === "paused") {
        // Use the same recovery rules without sharing controls with the legacy interview.
        const panel = document.getElementById("interview-recovery").cloneNode(true);
        const controls = new Map();
        for (const element of [panel, ...panel.querySelectorAll("[id]")]) {
          controls.set(element.id, element);
          element.id = "stage-" + element.id;
        }
        panel.querySelector("label").htmlFor = "stage-interview-attempt-reason";
        const submit = (command, fields) => change(state, session, command, fields);
        const snapshot = () => ({interview:selected(state), current_source:isCurrent(state, session)});
        bindInterviewRecovery({getElementById:id => controls.get(id)}, submit, snapshot)
          .draw(session, Boolean(state.grillBusy || api.operation?.role === "observer"), true);
        card.append(panel);
      }
      if (status === "paused") action(card, "继续访谈", "resume");
      if (status === "active") {
        if (!asked.some(q => q.status === "awaiting_answer") && (!flight ||
            ["failed", "invalid_result", "unavailable"].includes(flight.status))) action(card, "下一轮追问", "next");
        action(card, "暂停并返回原步骤", "pause");
      }
      const turn = projectChatSkillTurn(state);
      if (asked.some(q=>q.status==="answered") && stageInterview(state,mainSkillTurn(state))?.id!==session.id &&
          stageInterview(state,turn)?.id===session.id && state.reviewInterview)
        action(card,"在建议栏选择",()=>state.reviewInterview(turn));
    }
    if (state.grillNote?.id === session.id) row("请核对访谈", main ? "请在子会话核对原操作，未自动重发。" : state.grillNote.text);
  }
  return {append, answer, compact, controls, guidance,
    defer:(state,session,q)=>change(state,session,"defer",{question_id:q.id}),
    finish:(state,session)=>change(state,session,session.asked.some(q=>q.status==="answered")?"pause":"end")};
}

// ADR-0035. Reopen a previous question only against its current, verified checkpoint.
function editPreviousQuestion(state, turn, {document, api, target, active, empty, childChat}) {
  const old = turn.activity.previous_question;
  const identity = mainTargetKey(state,turn);
  const dialog = document.createElement("dialog");
  dialog.className = "chat-previous";
  dialog.setAttribute("aria-label","修改上一步");
  const node = (tag, text) => {
    const el = document.createElement(tag);
    el.textContent = text;
    dialog.append(el);
    return el;
  };
  node("h3","修改上一步");
  node("p",old.question);
  const editor = node(old.choices.length ? "select" : "textarea","");
  editor.setAttribute("aria-label","上一步的回答");
  for (const value of old.choices) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = friendlyChoice(value) || value;
    editor.append(option);
  }
  const key = "local01.previous." + JSON.stringify([api.cacheScope,state.workspace,state.project.id,state.threadId,old.id,identity]);
  editor.value = old.answer;
  try { editor.value = sessionStorage.getItem(key) ?? old.answer; } catch { /* Original answer is still readable. */ }
  const status = node("p","提交后重新生成后续问题。原回答和已保存的文件都会保留。");
  editor.addEventListener("input",()=>{
    try { sessionStorage.setItem(key,editor.value); }
    catch { status.textContent = "浏览器无法保存修改草稿，请勿刷新。"; }
  });
  const cancel = node("button","返回当前问题");
  const send = node("button","提交修改");
  cancel.type = send.type = "button";
  cancel.addEventListener("click",()=>dialog.close());
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  send.addEventListener("click",async()=>{
    const selected = target(state);
    if (!active(state) || mainTargetKey(state,selected)!==identity ||
        selected?.activity?.previous_question?.id!==old.id || !mainPoint(state,selected) ||
        state.request || state.mainSending || state.record?.dispatch || !empty(state) || api.operation?.role==="observer") {
      status.textContent = "当前问题或草稿已变化。请返回并核对后再试。";
      return;
    }
    if (!editor.value.trim() || editor.value.trim()===old.answer.trim() ||
        new TextEncoder().encode(editor.value).byteLength>8192) {
      status.textContent = "请先修改回答，内容需在 8 KiB 以内。";
      return;
    }
    send.disabled = true;
    state.previousEdit = old.id;
    try {
      await childChat.sendMain(state,selected,editor,message=>{ status.textContent = message; });
      if (!editor.value) {
        try { sessionStorage.removeItem(key); } catch { /* Optional tab copy. */ }
        dialog.close();
      }
    } finally {
      delete state.previousEdit;
      send.disabled = false;
    }
  });
  document.body.append(dialog);
  dialog.showModal();
  editor.focus();
}
