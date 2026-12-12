"use strict";

function bindRelatedInterviewChoices(document) {
  const chosen = new Map();

  function item(entry, current) {
    const row = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = entry.decision;
    row.append(label);
    if (!current || !entry.prerequisites?.includes(current.candidate_id) || !entry.choices?.length) return row;
    const details = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = "同时决定这一项";
    details.append(title);
    const scope = document.createElement("p");
    scope.textContent = entry.topic + " · " + entry.subject;
    details.append(scope);
    for (const reference of entry.sources) {
      const excerpt = document.createElement("blockquote");
      excerpt.textContent = reference.excerpt;
      details.append(excerpt);
    }
    const actions = document.createElement("div");
    actions.className = "button-row";
    for (const option of entry.choices) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = option;
      button.setAttribute("aria-pressed", String(chosen.get(entry.id)?.choice === option));
      button.addEventListener("click", () => {
        if (chosen.get(entry.id)?.choice === option) chosen.delete(entry.id);
        else chosen.set(entry.id, { candidate_id: entry.id, scope: entry.topic, entity: entry.subject,
          conditions: entry.sources.map(ref => ref.excerpt), choice: option });
        for (const sibling of actions.querySelectorAll("button")) {
          sibling.setAttribute("aria-pressed", String(chosen.get(entry.id)?.choice === sibling.textContent));
        }
      });
      actions.append(button);
    }
    details.append(actions);
    row.append(details);
    return row;
  }

  return { item, reset: () => chosen.clear(), selections: () => [...chosen.values()] };
}
