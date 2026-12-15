"use strict";

function bindExecutionHistory(document, api, statuses, diagnostics, isCurrent, showStatus, focusCheckpoint,
  reviewMechanics, canResumeWorkflow, supportsOpenCodeResearch = () => false) {
  const list = document.getElementById("execution-tasks");
  const older = document.getElementById("execution-older");
  const lookup = document.getElementById("execution-lookup");
  const receipt = document.getElementById("execution-receipt");
  const pageSize = 50;
  let request, visibleCount, cards, revealedTaskId;

  const agent = bindMechanismHistory(list,api,()=>request,isCurrent,makeCard);
  function reset(current) {
    request = current;
    visibleCount = pageSize;
    cards = new Map();
    agent.reset();
    revealedTaskId = null;
    list.hidden = !request;
    list.replaceChildren();
    older.hidden = true;
    older.disabled = false;
    lookup.hidden = !request;
    lookup.reset();
    receipt.hidden = true;
    receipt.textContent = "";
  }

  function render(current) {
    if (!current || current !== request || !isCurrent(current)) return;
    agent.update(current);
    const tasks = [...current.tasks.values()].reverse();
    tasks.sort((left, right) => right.updated_utc.localeCompare(left.updated_utc));
    const rows = tasks.flatMap((task, index) => {
      let card = cards.get(task.task_id);
      if (index >= visibleCount && task.task_id !== revealedTaskId && !card?.needsPreservation()) return [];
      if (!card) {
        card = makeCard(current, task);
        cards.set(task.task_id, card);
      }
      const answer = current.answers?.get(executionAnswerKey(task.task_id, task.operation_id, task.run?.generation));
      card.update(task, answer);
      return [card.row];
    });
    const wanted = new Set(rows);
    for (const row of [...list.children]) {
      if (!wanted.has(row)) row.remove();
    }
    rows.forEach((row, index) => {
      const at = list.children[index];
      if (at !== row) list.insertBefore(row, at ?? null);
    });
    older.hidden = tasks.length <= visibleCount && current.before === null;
  }

  function makeCard(current, initialTask, child = false) {
    const row = document.createElement(child ? "article" : "li");
    row.dataset.taskId = initialTask.task_id;
    row.id = (child ? "mechanics-agent-" : "execution-task-") + initialTask.task_id;
    row.tabIndex = -1;
    const title = document.createElement("strong");
    const id = document.createElement("small");
    const operation = document.createElement("small");
    const workflow = document.createElement("p");
    const sessionHistory = makeExecutionSessionHistory(document, api, current, isCurrent);
    const diagnostic = document.createElement("p");
    const loginFeedback = document.createElement("p");
    loginFeedback.setAttribute("role", "status");
    const login = bindOpenCodeResearchLogin(document, api, () => isCurrent(current), () => executionScope(current),
      message => { loginFeedback.textContent = message; });
    const slot = document.createElement("div");
    const continueInChat = document.createElement("button");
    continueInChat.type = "button";
    continueInChat.textContent = "在聊天中继续";
    continueInChat.addEventListener("click", () => {
      if (isCurrent(current) && !continueInChat.hidden && !focusCheckpoint(latest)) {
        showStatus("请先核对聊天里的待发送内容，再继续该步骤。");
      }
    });
    const reply = makeExecutionAnswer(document);
    const result = makeResult(current, initialTask);
    const stop = bindExecutionStop(document, api, current, isCurrent, statuses, () => render(current));
    const recovery = bindExecutionResultRecovery(document, api, current, isCurrent, () => render(current));
    appendTaskHeading(document,row,child,title,id,operation);
    row.append(workflow,
      diagnostic, login.button, loginFeedback, sessionHistory.panel, stop.panel, recovery.panel, slot, continueInChat, reply.details, result.details);
    if (child && initialTask.mechanics) {
      const trigger = Object.assign(document.createElement("button"),{
        type:"button",className:"quiet ls-inspect",textContent:"查看机制与出处",
      });
      trigger.setAttribute("aria-haspopup","dialog");
      const dialog = document.createElement("dialog");
      dialog.className = "ls-inspection";
      dialog.setAttribute("aria-label","机制与出处");
      const header = document.createElement("header");
      const heading = Object.assign(document.createElement("strong"),{textContent:"机制与出处"});
      const close = Object.assign(document.createElement("button"),{type:"button",textContent:"×"});
      close.setAttribute("aria-label","关闭");
      header.append(heading,close);
      result.details.className = "ls-inspection-body";
      result.details.querySelector("summary").hidden = true;
      dialog.append(header,result.details);
      row.append(trigger,dialog);
      trigger.addEventListener("click",()=>{
        if (!isCurrent(current) || !row.isConnected) return;
        dialog.showModal();
        result.details.open = true;
        result.details.scrollTop = 0;
      });
      close.addEventListener("click",()=>dialog.close());
      dialog.addEventListener("close",()=>{ result.details.open=false; });
    }
    let latest, actionable, wasResearchUnsupported;
    let checkpointKey = null;

    function update(task, answer) {
      reply.update(answer);
      const researchUnsupported = task.executor === "opencode" && task.diagnostic === "gds_research_search_unavailable"
        && !supportsOpenCodeResearch();
      const canResume = canResumeWorkflow(task);
      if (task === latest && actionable === canResume && wasResearchUnsupported === researchUnsupported) return;
      actionable = canResume;
      wasResearchUnsupported = researchUnsupported;
      const changed = latest?.updated_utc !== task.updated_utc;
      latest = task;
      row.dataset.status = task.status;
      id.textContent = "任务 " + task.task_id;
      operation.textContent = "操作 " + task.operation_id;
      if (task.choice_window) row.dataset.optionCurrent = String(actionable);
      const executor = task.executor === "codex" ? "Codex" : "OpenCode";
      const role = task.role === "local01-design-flow" ? "设计助理 · " : task.mechanics ? "机制提取 · " : task.pillars ? "支柱评审 · " : "";
      const ownership = task.choice_window && !actionable ? " · 早期选择或修订" : "";
      const closed = closedResearchReason(task);
      const status = closed ? "本次研究已关闭" : researchUnsupported ? "公开领域研究未运行" : statuses[task.status] || task.status;
      title.textContent = role + executor + " · v" + task.base_revision + " · " + status + ownership;
      workflow.hidden = !task.gds;
      if (task.gds) {
        workflow.textContent = task.gds.workflow_id + " · " + task.gds.mode + " · " + gdsCheckpointLabel(task.gds.checkpoint);
      }
      diagnostic.hidden = !task.diagnostic;
      diagnostic.textContent = closed || (researchUnsupported ? OPENCODE_RESEARCH_NOTICE : diagnostics[task.diagnostic] || task.diagnostic || "");
      if (child && task.status==="paused" && task.diagnostic==="outcome_unknown")
        diagnostic.textContent = "上次提取已暂停，暂时无法确认是否完成。「核对原结果」只查找原回执，不会重新提取。";
      if (changed) loginFeedback.textContent = "";
      login.update(task);
      sessionHistory.update(task);
      const checkpoint = task.gds?.checkpoint;
      const key = checkpoint && JSON.stringify([task.gds, task.status, task.session_id, actionable, researchUnsupported]);
      if (key !== checkpointKey) {
        checkpointKey = key;
        continueInChat.hidden = !actionable || researchUnsupported || !canAnswerGDSCheckpoint(task);
        const details = !continueInChat.hidden ? gdsCheckpointInfo(document, task) : [];
        slot.replaceChildren(...details);
        slot.hidden = !details.length;
      }
      stop.update(task);
      recovery.update(task);
      if (changed) result.refresh(task);
    }

    return { row, update, openDetails() { result.details.open = true; },
      refreshSources: result.refreshSources, retryPillars: result.retryPillars,
      needsPreservation: () => stop.engaged() || recovery.engaged() || result.details.open || reply.engaged() ||
        row.contains(document.activeElement) };
  }

  function makeResult(current, task) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = task.role === "local01-design-flow" ? "查看派工" :
      task.gds ? "查看执行记录与候选材料" : task.mechanics ? "查看机制与出处" :
        task.pillars ? "查看支柱评审与出处" : "查看执行记录";
    const output = document.createElement("ul");
    const audit = document.createElement("ol");
    audit.setAttribute("aria-label", "任务审计");
    const more = document.createElement("button");
    more.type = "button";
    more.className = "quiet";
    more.dataset.loadAudit = "";
    more.textContent = "加载更多审计记录";
    more.hidden = true;
    const picker = task.mechanics ? mechanicsHistoryPicker(document, () => readResult()) : null;
    details.append(summary, ...(picker ? [picker.field] : []), output, audit, more);
    const owner = { name: current.name, project_id: current.projectId, task_id: task.task_id };
    let cursor = 0, hasMore = false, paging = false, retryPage = false;
    let resultRead = 0, resultVersion, readInFlight = 0;
    let dispositionCount = 0, displayedPillar, verificationPending = false;

    function item(text) {
      const row = document.createElement("li");
      row.textContent = text;
      return row;
    }

    function valid(result) {
      return isCurrent(current) && result.project_id === owner.project_id;
    }

    function containsDisposition(result, expected) {
      return result?.result_id === expected.result_id && result.dispositions.some(entry =>
        entry.receipt_id === expected.receipt_id && entry.operation_id === expected.operation_id &&
        entry.finding_id === expected.finding_id && entry.source_sha256 === expected.source_sha256);
    }

    function renderPillarView() {
      if (!displayedPillar) return;
      const snapshot = displayedPillar;
      const canSave = () => isCurrent(current) && !verificationPending && displayedPillar === snapshot && snapshot.can_dispose;
      output.replaceChildren(...renderPillarResult(document, snapshot,
        (finding, fields) => submitPillarDisposition(api, current, task, snapshot, finding, fields,
          { canSave, isCurrent, refresh: readResult }),
        { pending: verificationPending, retry: () => readResult() }));
    }

    async function readResult(expected = null) {
      const acknowledged = () => Boolean(expected && isCurrent(current) && details.open &&
        containsDisposition(displayedPillar, expected));
      if (acknowledged()) return true;
      const version = ++resultRead;
      readInFlight = version;
      try {
        const selected = picker?.selection() ?? {};
        const result = await api("/api/projects/execution/parent-result", { ...owner, ...selected });
        if (!valid(result) || result.task_id !== owner.task_id || version !== resultRead) return acknowledged();
        const last = result.history.at(-1);
        if (last?.mechanisms) {
          if (selected.source_id && (last.source.source_id !== selected.source_id ||
              last.source.revision !== selected.source_revision)) return;
          picker?.update(last);
          output.replaceChildren(...renderMechanicsResult(document, last, (fact, reason) => discard(last, fact, reason),
            result => reviewMechanics(current, result, owner.task_id)));
          return;
        }
        if (last?.pillar_review) {
          if (expected && (!details.open || !containsDisposition(last, expected))) return false;
          const wasPending = verificationPending;
          verificationPending = false;
          if (wasPending || last.result_id !== displayedPillar?.result_id ||
              last.current_revision !== displayedPillar.current_revision || last.can_dispose !== displayedPillar.can_dispose ||
              last.dispositions.length !== displayedPillar.dispositions.length) {
            displayedPillar = last;
            renderPillarView();
          }
          if (expected || wasPending) showStatus();
          return acknowledged();
        }
        output.replaceChildren(...executionResultRows(document, result, { ...owner, workspace_id: task.workspace_id }));
      } catch (error) {
        if (isCurrent(current) && version === resultRead) showStatus(error.message);
        return acknowledged();
      } finally {
        if (readInFlight === version) readInFlight = 0;
      }
    }

    async function discard(result, fact_id, reason) {
      if (!isCurrent(current)) return;
      const input = { result_id: result.result_id, source_id: result.source.source_id, fact_id, reason };
      const key = "local01.discardMechanics." + JSON.stringify([owner.project_id, input]) + (api.cacheScope || "");
      try {
        const operation_id = sessionStorage.getItem(key) || crypto.randomUUID();
        sessionStorage.setItem(key, operation_id);
        const receipt = await api("/api/projects/execution/discard-mechanic-fact", { ...owner, ...input, operation_id });
        if (receipt.project_id !== owner.project_id || receipt.task_id !== owner.task_id ||
            receipt.result_id !== input.result_id || receipt.fact_id !== fact_id) {
          throw new Error("舍弃回执与所选机制不匹配。");
        }
        sessionStorage.removeItem(key);
        if (isCurrent(current)) readResult();
      } catch (error) {
        if (error.status >= 400 && error.status < 500) sessionStorage.removeItem(key);
        if (isCurrent(current)) showStatus(error.message);
      }
    }

    async function readAudit() {
      if (!isCurrent(current)) return;
      if (paging) {
        retryPage = true;
        return;
      }
      paging = true;
      more.disabled = true;
      try {
        const next = await api(executionEventsRoute, { ...owner, cursor });
        if (!valid(next)) return;
        checkedExecutionEntries(current, next, next.events, cursor);
        if (next.task?.task_id !== owner.task_id || next.workspace_id !== task.workspace_id ||
            next.events.some(entry => entry.task.task_id !== owner.task_id)) {
          throw new Error("审计记录与当前任务不匹配。");
        }
        for (const event of next.events) {
          const count = event.task.mechanics?.disposition_count ?? event.task.pillars?.disposition_count ?? 0;
          const label = count > dispositionCount ? "创作者决定已更新" : statuses[event.task.status] || event.task.status;
          dispositionCount = count;
          const entry = item("v" + event.task.base_revision + " · " + label);
          entry.dataset.auditCursor = event.cursor;
          const checkpoint = event.task.gds?.checkpoint;
          if (event.task.choice_window && event.task.status === "awaiting_answer" && checkpoint?.question) {
            const question = document.createElement("p");
            question.dataset.historyQuestion = "";
            question.textContent = checkpoint.question;
            entry.append(question);
            const choices = document.createElement("ul");
            choices.append(...checkpoint.choices.map(item));
            if (checkpoint.choices.length) entry.append(choices);
          }
          audit.append(entry);
        }
        cursor = next.cursor;
        hasMore = next.has_more;
        more.hidden = !hasMore;
      } catch (error) {
        if (isCurrent(current)) showStatus(error.message);
      } finally {
        paging = false;
        more.disabled = false;
        const reread = retryPage;
        retryPage = false;
        if (reread && !hasMore && details.open) readAudit();
      }
    }

    more.addEventListener("click", readAudit);
    details.addEventListener("toggle", () => {
      if (!details.open) return;
      readResult();
      if (!hasMore) readAudit();
    });
    return {
      details,
      refreshSources(onlyPillars) {
        if (task.pillars) {
          resultRead += 1;
          if (!verificationPending) {
            verificationPending = true;
            renderPillarView();
          }
          if (details.open) readResult();
        } else if (!onlyPillars && task.mechanics && details.open) {
          readResult();
        }
      },
      retryPillars() {
        if (verificationPending && details.open && !readInFlight) readResult();
      },
      refresh(latest) {
        const version = JSON.stringify([latest.status, latest.operation_id, latest.mechanics?.disposition_count ?? 0,
          latest.mechanics?.successor_task_id, latest.pillars?.disposition_count ?? 0]);
        if (!details.open || resultVersion === version) return;
        resultVersion = version;
        readResult();
        if (!hasMore) readAudit();
      },
    };
  }

  older.addEventListener("click", async () => {
    const current = request;
    if (!current || !isCurrent(current)) return;
    older.disabled = true;
    try {
      if (current.tasks.size <= visibleCount && current.before !== null) {
        await loadExecutionSnapshot(api, current, isCurrent, true);
      }
      if (!isCurrent(current)) return;
      visibleCount += pageSize;
      render(current);
    } catch (error) {
      if (isCurrent(current)) showStatus(error.message);
    } finally {
      if (isCurrent(current)) older.disabled = false;
    }
  });

  lookup.addEventListener("submit", async event => {
    event.preventDefault();
    const current = request;
    if (!current?.workspaceId || !isCurrent(current)) return;
    const operation_id = lookup.elements.operation.value.trim();
    const submit = lookup.querySelector("button");
    submit.disabled = true;
    receipt.hidden = true;
    try {
      const response = await api(executionEventsRoute, { ...executionScope(current), operation_id });
      if (!isCurrent(current)) return;
      checkedExecutionScope(current, response);
      const task = response.task;
      if (task?.project_id !== current.projectId || task.workspace_id !== current.workspaceId ||
          task.operation_id !== operation_id) throw new Error("任务回执与所查操作不匹配。");
      receipt.textContent = ["操作 " + operation_id, "任务 " + task.task_id, "v" + task.base_revision,
        statuses[task.status] || task.status, diagnostics[task.diagnostic] || task.diagnostic,
        formatExecutionStopCheckpoint(task, statuses)].filter(Boolean).join(" · ");
      receipt.hidden = false;
    } catch (error) {
      if (isCurrent(current)) {
        receipt.textContent = error.code === "unknown_execution_operation" ? "本项目没有此操作。" : error.message;
        receipt.hidden = false;
      }
    } finally {
      submit.disabled = false;
    }
  });
  return {
    reset, render,
    async openTask(workspaceId, taskId, workflowId, replyInChat = false) {
      const current = request;
      if (!current || !isCurrent(current) || !/^[a-f0-9]{32}$/.test(taskId)) return;
      const result = await api(executionEventsRoute, { ...executionScope(current), task_id: taskId, cursor: 0 });
      if (!isCurrent(current)) return;
      const task = verifyDelegatedTask(current, result, workspaceId, taskId, workflowId);
      const saved = current.tasks.get(taskId);
      if (!saved || saved.updated_utc <= task.updated_utc) current.tasks.set(taskId, task);
      revealedTaskId = taskId;
      render(current);
      if (replyInChat && canResumeWorkflow(task) && canAnswerGDSCheckpoint(task) && focusCheckpoint(task)) return;
      const card = cards.get(taskId);
      card.openDetails();
      card.row.focus();
      card.row.scrollIntoView();
    },
    refreshSources(current, onlyPillars) {
      if (!current || current !== request || !isCurrent(current)) return;
      agent.refresh(onlyPillars);
      for (const card of cards.values()) card.refreshSources(onlyPillars);
    },
    retryPillars(current) {
      if (!current || current !== request || !isCurrent(current)) return;
      for (const card of cards.values()) card.retryPillars();
    },
  };
}
