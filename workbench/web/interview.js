"use strict";

function bindInterview(document, api, selectedProject, selection) {
  const byId = name => document.getElementById(name);
  const panel = byId("interview-panel");
  const form = byId("interview-start");
  const rebind = byId("interview-rebind");
  const successor = byId("interview-successor");
  const history = bindInterviewHistory(document, api, selectedProject, selection);
  const recovery = bindInterviewRecovery(document, change, () => observed);
  const related = bindRelatedInterviewChoices(document);
  const topics = {
    G1: "文档结构与引用", G2: "数值与单位一致性", G3: "规则分支与场景", G4: "数值叠加与复算",
    "spine-pillar": "SPINE 单条支柱", "spine-coverage": "SPINE 整组覆盖",
    "spine-conflict": "SPINE 支柱冲突", "spine-fit": "SPINE 机制与支柱适配",
  };
  const labels = { active: "进行中", paused: "已暂停", ended: "已结束", completed: "三轮访谈完成" };
  let observed = null;
  let epoch = -1;
  let pending = null;
  let retry = null;
  let reading = false;
  let drawnQuestion = "";
  let citationRequest = 0;
  let previewRequest = 0;
  const scopedChoices = new Map();
  let batchFingerprint = "";
  let selectedQuestion = "";
  let drawnRemaining = "";
  const source = byId("interview-source");
  const topicChoices = byId("interview-topics");
  const pillar = byId("interview-pillar");
  const mechanic = byId("interview-mechanic");
  const status = byId("interview-state");
  const buttons = [...panel.querySelectorAll("[data-interview-action]")];
  const next = byId("interview-next");
  const answer = byId("interview-answer");

  function setOptions(select, values) {
    const available = new Map(values);
    if (select.options.length === available.size + 1
      && [...select.options].slice(1).every(option => available.get(option.value) === option.text)) return;
    const previous = select.value;
    const options = [new Option("请选择", ""), ...values.map(([value, label]) => new Option(label, value))];
    select.replaceChildren(...options);
    if (options.some(option => option.value === previous)) select.value = previous;
  }

  function outstanding() {
    return observed?.interview?.asked.filter(item => item.status === "awaiting_answer") || [];
  }

  function currentQuestion() {
    const batch = outstanding();
    return batch.find(item => item.id === selectedQuestion) || batch[0];
  }

  function drawBatch() {
    const current = currentQuestion();
    const questions = outstanding();
    const list = byId("interview-batch");
    list.hidden = questions.length < 2;
    const fingerprint = current?.id + "/" + questions.map(item => item.id).join();
    if (batchFingerprint === fingerprint) return;
    batchFingerprint = fingerprint;
    list.replaceChildren(...questions.map(question => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = question.decision;
      button.setAttribute("aria-current", String(question.id === current?.id));
      button.addEventListener("click", () => {
        selectedQuestion = question.id;
        draw();
      });
      item.append(button, " · " + question.suggested_answer);
      return item;
    }));
  }

  async function openCitation(citation, fingerprint) {
    const project = selectedProject();
    const requested = epoch;
    const serial = ++citationRequest;
    if (!project) return;
    try {
      const original = await readInterviewCitation(api, project, citation);
      if (requested !== epoch || serial !== citationRequest || drawnQuestion !== fingerprint || original.project_id !== project.id) return;
      const source = byId("interview-original");
      source.textContent = original.context.map(row => row.line + "  " + row.text).join("\n");
      source.hidden = false;
    } catch (error) {
      if (requested === epoch && serial === citationRequest && drawnQuestion === fingerprint) byId("interview-message").textContent = error.message;
    }
  }

  function drawQuestion(question) {
    const fingerprint = question ? JSON.stringify([question.id, question.sources, question.decision,
      question.impact, question.suggested_answer]) : "";
    if (drawnQuestion === fingerprint) return;
    drawnQuestion = fingerprint;
    related.reset();
    citationRequest++;
    answer.value = "";
    byId("interview-original").hidden = true;
    const section = byId("interview-question");
    section.hidden = !question;
    if (!question) return;
    byId("interview-decision").textContent = question.decision;
    byId("interview-impact").textContent = question.impact;
    byId("interview-recommendation").textContent = "建议答案 · " + question.suggested_answer;
    byId("interview-citations").replaceChildren(...question.sources.map(citation => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = citation.name + " 第 " + citation.line + " 行";
      button.addEventListener("click", () => void openCitation(citation, fingerprint));
      item.append(button, " " + citation.excerpt);
      return item;
    }));
  }

  function drawRounds(session) {
    byId("interview-round").hidden = !session;
    const question = currentQuestion();
    drawBatch();
    drawQuestion(question);
    recovery.draw(session, !!pending, observed?.current_source);
    if (!session) return;
    const canContinue = session.status === "active" && observed.current_source;
    const task = session.in_flight;
    const waiting = ["queued", "starting", "session_ready", "running", "paused"].includes(task?.status);
    next.hidden = !canContinue || !!question;
    next.disabled = !!pending || waiting;
    byId("interview-allowance").textContent =
      "第 " + session.round + " 轮 · 本轮剩余 " + session.remaining + " · 三轮已问 " + session.counts.join(" / ");
    const evidenceLabels = { evidence_required: "缺少当前证据", rules_unresolved: "规则尚未确定",
      evidence_failed: "证据读取失败" };
    const gap = Object.entries(session.evidence_status || {}).filter(([, state]) => evidenceLabels[state])
      .map(([kind, state]) => topics[kind] + " · " + evidenceLabels[state]);
    byId("interview-diagnostic").textContent = task?.diagnostic
      || (waiting ? "正在准备有出处的问题…" : gap.join(" / "));
    byId("interview-reply").hidden = !canContinue;
    for (const control of byId("interview-reply").elements) control.disabled = !!pending;
    const remaining = session.unresolved;
    byId("interview-unresolved").hidden = !remaining.length;
    byId("interview-unresolved-count").textContent = "待决定事项 " + remaining.length;
    const fingerprint = JSON.stringify([drawnQuestion, remaining.map(item => [item.id, item.sources.map(ref => ref.sha256)])]);
    if (fingerprint !== drawnRemaining) {
      drawnRemaining = fingerprint;
      byId("interview-unresolved-list").replaceChildren(...remaining.map(entry => related.item(entry, question)));
    }
  }

  function draw() {
    const session = observed?.interview;
    const open = observed?.enabled;
    byId("project-flow")?.observe?.({ interview: observed });
    status.textContent = session
      ? [labels[session.status], ...session.scope.map(topic => [topics[topic.kind], topic.pillar, topic.mechanic]
        .filter(Boolean).join(" / ")), session.source.filename + " v" + session.source.revision,
        observed.current_source || !open ? "" : "GDD 来源已更新，请重新核对原文后继续"].filter(Boolean).join(" · ")
      : "未开启";
    form.hidden = !observed || open;
    rebind.hidden = !open;
    rebind.querySelector("button").disabled = !!pending || !observed?.sources.length;
    drawRounds(session);
    const busy = !!pending;
    for (const control of form.elements) control.disabled = busy;
    byId("interview-begin").disabled = busy || !observed?.sources.length || !selectedTopics().length;
    for (const button of buttons) {
      const action = button.dataset.interviewAction;
      button.hidden = !open || (action === "pause" && session.status !== "active")
        || (action === "resume" && session.status !== "paused");
      button.disabled = busy || (action === "resume" && !observed?.current_source);
    }
  }

  function apply(data) {
    if (data.project_id !== selectedProject()?.id || data.version < (observed?.version ?? 0)
      || data.revision < (observed?.revision ?? 0)) return;
    observed = data;
    const sources = data.sources.map(item => [item.id, item.filename + " v" + item.revision]);
    setOptions(source, sources);
    setOptions(successor, sources);
    drawTopics(data.topics);
    draw();
  }

  async function refresh() {
    const project = selectedProject();
    if (!project || reading) return;
    const requested = epoch;
    reading = true;
    try {
      const data = await api("/api/projects/interview", { name: project.name, project_id: project.id });
      if (requested === epoch) apply(data);
    } catch (error) {
      if (requested === epoch && !observed) byId("interview-message").textContent = error.message;
    } finally {
      if (requested === epoch) reading = false;
    }
  }

  function update() {
    if (epoch !== selection()) {
      epoch = selection();
      observed = pending = retry = null;
      selectedQuestion = "";
      reading = false;
      form.reset();
      scopedChoices.clear();
      previewRequest++;
      byId("interview-relevant").textContent = "";
      rebind.reset();
      history.reset();
      scopeFields();
      byId("interview-message").textContent = "";
    }
    panel.hidden = !selectedProject();
    draw();
    void refresh();
  }

  async function change(action, fields) {
    const project = selectedProject();
    if (!project || !observed || pending) return;
    const requested = epoch;
    const fingerprint = JSON.stringify([action, fields]);
    const body = retry?.fingerprint === fingerprint ? retry.body : {
      name: project.name, project_id: project.id, action, ...fields,
      version: observed.version, revision: observed.revision, operation_id: crypto.randomUUID(),
    };
    pending = body;
    const message = byId("interview-message");
    message.textContent = "";
    draw();
    try {
      const isNext = action === "next";
      const isRecovery = action === "retry_dispatch" || action === "close_attempt";
      const payload = { ...body };
      if (isNext || isRecovery) {
        payload.base_revision = payload.revision;
        delete payload.revision;
      }
      if (isNext) delete payload.action;
      const route = isNext ? "/api/projects/execution/interview-next"
        : isRecovery ? "/api/projects/execution/interview-recovery" : "/api/projects/interview";
      const receipt = await api(route, payload);
      if (requested !== epoch || selectedProject()?.id !== project.id) return;
      if (receipt.operation_id !== body.operation_id || receipt.project_id !== project.id) {
        throw new Error("无法核对访谈回执，请重试同一操作。");
      }
      retry = null;
      if (!isNext && !isRecovery) apply(receipt);
    } catch (error) {
      if (requested !== epoch) return;
      retry = error.status ? null : { fingerprint, body };
      message.textContent = error.message;
    } finally {
      if (requested === epoch && pending === body) {
        pending = null;
        draw();
        void refresh();
      }
    }
  }

  function selectedTopics() {
    return [...topicChoices.querySelectorAll("input:checked")].map(input => input.value);
  }

  function drawTopics(kinds) {
    const previous = [...topicChoices.querySelectorAll("input")].map(input => input.value);
    if (previous.join() === kinds.join()) return;
    for (const label of topicChoices.querySelectorAll("label")) label.remove();
    for (const kind of kinds) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "checkbox";
      input.value = kind;
      label.append(input, " " + topics[kind]);
      topicChoices.append(label);
    }
  }

  function pillarTopic(kind) {
    return kind === "spine-pillar" || kind === "spine-fit";
  }

  function scopeFields() {
    const selected = selectedTopics();
    const usesPillar = selected.some(pillarTopic);
    pillar.closest("label").hidden = !usesPillar;
    pillar.required = selected.includes("spine-pillar");
    if (!usesPillar) pillar.value = "";
  }

  function chooseTopics(kinds) {
    for (const input of topicChoices.querySelectorAll("input")) input.checked = kinds.includes(input.value);
    scopeFields();
    draw();
  }

  source.addEventListener("change", async () => {
    const project = selectedProject();
    const sourceId = source.value;
    const opened = epoch;
    const serial = ++previewRequest;
    const hint = byId("interview-relevant");
    const names = byId("interview-pillar-names");
    hint.textContent = "";
    names.replaceChildren();
    pillar.value = "";
    chooseTopics(scopedChoices.get(sourceId) || []);
    if (!project || !sourceId) return;
    try {
      const response = await api("/api/projects/interview", {
        name: project.name, project_id: project.id, preview_source_id: sourceId,
      });
      if (opened !== epoch || serial !== previewRequest || source.value !== sourceId || response.project_id !== project.id) return;
      names.replaceChildren(...response.pillars.map(name => new Option(name, name)));
      if (!scopedChoices.has(sourceId)) {
        scopedChoices.set(sourceId, response.relevant_topics);
        chooseTopics(response.relevant_topics);
      }
      const titles = response.relevant_topics.map(kind => topics[kind]);
      hint.textContent = titles.length ? "已有相关证据 · " + titles.join(" / ") : "当前来源暂无已核对的相关待决事项";
    } catch (error) {
      if (opened === epoch && serial === previewRequest && source.value === sourceId) hint.textContent = error.message;
    }
  });
  topicChoices.addEventListener("change", () => {
    if (source.value) scopedChoices.set(source.value, selectedTopics());
    scopeFields();
    draw();
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    const scope = selectedTopics().map(kind => {
      const selected = { kind };
      if (pillarTopic(kind) && pillar.value.trim()) selected.pillar = pillar.value.trim();
      if (mechanic.value.trim()) selected.mechanic = mechanic.value.trim();
      return selected;
    });
    if (scope.length) void change("start", { source_id: source.value, scope });
  });
  rebind.addEventListener("submit", event => {
    event.preventDefault();
    if (observed?.enabled && successor.value) void change("rebind", {
      interview_id: observed.interview.id, source_id: successor.value,
    });
  });
  next.addEventListener("click", () => void change("next", { interview_id: observed?.interview?.id }));
  byId("interview-reply").addEventListener("submit", event => {
    event.preventDefault();
    const question = currentQuestion();
    if (question && answer.value.trim()) void change("answer", {
      interview_id: observed.interview.id, question_id: question.id, answer: answer.value, related: related.selections(),
    });
  });
  byId("interview-defer").addEventListener("click", () => {
    const question = currentQuestion();
    if (question) void change("defer", { interview_id: observed.interview.id, question_id: question.id });
  });
  for (const button of buttons) {
    button.addEventListener("click", () => void change(button.dataset.interviewAction, {
      interview_id: observed?.interview?.id,
    }));
  }
  // ADR-0035. Leave active interviews responsive while reducing idle gateway traffic.
  const poll = setInterval(() => void refresh(), api.invitedIdleMs || 2000);
  if (api.invitedIdleMs) {
    const fast = setInterval(() => {
      if (["queued","starting","session_ready","running","stopping"].includes(observed?.interview?.in_flight?.status)) void refresh();
    }, 2000);
    api.onClose?.(() => clearInterval(fast));
  }
  api.onClose?.(() => clearInterval(poll));
  return { update };
}
