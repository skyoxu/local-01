"""Check a saved draft and its branch group at dispatch and publication (AD-6/8/9, ADR-0031)."""

import json
import re

from . import artifact_lineage
from .markdown_blocks import narrative_lines
from .paths import ProjectError


BRANCHES = {"gds-create-narrative": ("narrative-design.md",), "gds-ux": ("DESIGN.md", "EXPERIENCE.md")}
_FIELDS = {
    "loop": r"(?:核心|主要)(?:玩法|游戏)?循环|core (?:gameplay |game )?loop",
    "mechanics": r"(?:主要|核心|游戏|基本)?(?:玩法)?机制|(?:(?:primary|main|game|core|gameplay) )?mechanics?",
    "experience": r"(?:目标|预期|核心)(?:玩家|游戏)?体验|(?:desired|target|intended|core) (?:player |game )?experience",
}
_LABEL = re.compile("|".join(f"(?P<{key}>{pattern})" for key, pattern in _FIELDS.items()), re.I)
_EMPTY = re.compile(r"(?:待定|暂无|未知|尚未|待补|占位|示例|待确认|未定|无$|\{\{|<[^>]+>|"
                    r"(?:tbd|todo|unknown|none|n/a|pending|placeholder|example|not yet|open decision)\b)", re.I)


def _decision(value):
    # A separate caveat about test values does not cancel a concrete decision earlier in the paragraph.
    # Never promote filler following an unresolved label, nor use a question as the decision.
    first = re.split(r"(?<=[。！？])|(?<=[.!?])\s+", value, maxsplit=1)[0].strip()
    return re.search(r"[^\W\d_]", first) and not _EMPTY.search(first) and not first.endswith(("?", "？"))


def _table_row(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


_RULE_COLUMN = re.compile(r"(?:(?:已知|核心|具体|机制|玩法)?规则|(?:known |gameplay )?rules?)", re.I)


def evidence(text):
    """Read labelled body lines, excluding headings without content, examples, comments and code."""
    result, section, excluded = {}, None, None
    table_end, rules, width = 0, (), 0
    lines = text.splitlines()
    start = 0
    if lines and lines[0].strip() == "---":
        start = next((i+1 for i, s in enumerate(lines[1:], 1) if s.strip() in ("---", "...")), len(lines))
    for number, line in narrative_lines(lines[start:], start=start+1):
        if not line.strip() or line.lstrip().startswith(">"):
            continue
        header = re.match(r"^\s*(#{1,6})\s+", line)
        if header:
            section = None
            if excluded and len(header[1]) <= excluded:
                excluded = None
            if _EMPTY.search(line):
                excluded = len(header[1])
        if excluded:
            continue
        value = re.sub(r"^[#\s*+\-\d.、)）]+", "", line).replace("**", "").strip()
        if "|" in value:
            cells = _table_row(value)
            if len(cells) < 2:
                continue
            # ADR-0031. A header names the columns. Only a contiguous data row
            # in a mechanics section can supply a decision from a rule column.
            separator = _table_row(lines[number]) if number < len(lines) else []
            if len(separator) == len(cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in separator):
                table_end, width = number + 1, len(cells)
                rules = tuple(i for i, c in enumerate(cells) if _RULE_COLUMN.fullmatch(c))
                continue
            if section == "mechanics" and rules and number == table_end + 1 and len(cells) == width:
                table_end = number
                if any(_decision(cells[i]) and not re.search(r"假设|草案|待采纳|\bassumption\b", cells[i], re.I)
                       for i in rules):
                    result.setdefault(section, number)
                continue
            if not _LABEL.fullmatch(cells[0]):
                continue
            value = cells[0] + ": " + cells[1]
        match = _LABEL.match(value)
        field = section
        if header and match:
            # Bilingual headings may repeat the same field in either kind of parentheses.
            alias = re.fullmatch(r"\s*(?:（([^（）]+)）|\(([^()]+)\))", value[match.end():])
            translated = alias and _LABEL.fullmatch((alias[1] or alias[2]).strip())
            if translated and translated.lastgroup == match.lastgroup:
                section = match.lastgroup
                continue
        if match and (not value[match.end():] or value[match.end()] in " \t:：—-"):
            field = match.lastgroup
            suffix = value[match.end():].strip()
            value = suffix.lstrip(" \t:：—-")
            section = field if header or not value else None
            if header and not suffix.startswith((":", "：", "—", "-")):
                continue
        elif header:
            continue
        if field and _decision(value):
            result.setdefault(field, number)
    return result


def brief_lineage(db, scope, items, item, *, relation_id=None, version_id=None, current_pair=False):
    """Use only a verified publication or an exact creator-confirmed reuse on this draft chain."""
    from . import gds_execution_state, gds_sources

    root = item
    while item:
        if (relation_id is None and item.get("copy_brief")
                and version_id in (None, item["copy_brief"])):
            return gds_sources.brief_reference(items[item["copy_brief"]])
        if relation_id is None and item["publication"] == "current" and item.get("design_id"):
            # The catalog replays the original dispatch, pinned brief and group manifest.
            state = gds_execution_state.read(db, scope, item["task_id"])
            pinned = json.loads(state["checkpoint"]).get("gdd_brief")
            if pinned and (version_id is None or pinned["version_id"] == version_id):
                return pinned
        # Only an already dispatched task may replay a historical ancestor reuse.
        allow_reuse = relation_id is not None or ((version_id is None or current_pair) and item is root)
        if allow_reuse and gds_sources._present(db, "artifact_reuse"):
            for row in db.execute("SELECT * FROM artifact_reuse WHERE workspace_id=? AND project_id=? "
                                  "AND target_id=? ORDER BY rowid", (*scope, item["version_id"])):
                if current_pair and row["source_id"] != version_id:
                    continue
                source = items.get(row["source_id"])
                if source and source["native_name"] == "brief.md":
                    try:
                        link = artifact_lineage._check_link(scope, items, row)
                    except ProjectError:
                        continue
                    if relation_id is not None and link["relation_id"] != relation_id:
                        continue
                    return {**gds_sources.brief_reference(source), "relation_id": link["relation_id"]}
        item = items.get((item.get("parent") or {}).get("version_id"))


def binding(db, scope, revision, source, workflow, documents, *, dispatched=None):
    if not source or not documents:
        raise ProjectError("design_draft_required", "Choose a saved GDD draft before starting a design branch.")
    lines = evidence(documents[0].text)
    if not _FIELDS.keys() <= lines.keys():
        raise ProjectError("design_draft_incomplete", "Save the core loop, primary mechanics and target experience first.")
    from .gds_sources import _fixed_input

    kind = "fixed" if _fixed_input(db, scope[1], revision, source) else "generated"
    parent = json.loads(artifact_lineage.edit_manifest(db, scope, {"id": source, "revision": revision, "kind": kind}))
    from .artifact_revisions import history
    project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
    items, _ = history(db, scope, project)
    root_id = parent["members"][0]["version_id"]
    root = items.get(root_id)
    if root and root.get("thread_id"):
        from .working_versions import heads
        active = heads(items, root["thread_id"])
        if active["gdd"] != root_id:
            raise ProjectError("design_draft_changed", "The current GDD changed before dispatch.")
        brief = brief_lineage(db, scope, items, root, version_id=active["brief"], current_pair=True)
        if not brief or brief["version_id"] != active["brief"]:
            raise ProjectError("gdd_brief_changed", "Open the brief belonging to this GDD.")
    elif dispatched is not None:
        brief = brief_lineage(db, scope, items, root, relation_id=dispatched.get("relation_id"),
                              version_id=dispatched["version_id"])
    else:
        from . import delivery_selection, delivery_tree
        active = delivery_selection.active(db, scope)
        if root and active["root_id"] == root_id:
            options = delivery_tree.brief_choices(db, scope, items, root)
            selected = active["pins"].get("brief")
            if selected and options.get(selected["id"]) != selected:
                raise ProjectError("gdd_brief_changed", "Recheck the selected delivery brief.")
            if not selected and len(options) > 1:
                raise ProjectError("gdd_brief_ambiguous", "Choose a delivery brief for this draft first.")
            selected = selected or next(iter(options.values()), {})
            brief = brief_lineage(db, scope, items, root, relation_id=selected.get("relation_id"),
                                  version_id=selected.get("id")) if selected else None
        else:
            brief = brief_lineage(db, scope, items, root)
    if not brief:
        raise ProjectError("gdd_brief_required", "Verify a brief for the selected GDD before creating a branch.")
    return {"revision": revision, "source_id": source, "members": parent["members"], "brief": brief,
            "evidence_lines": lines, "outputs": list(BRANCHES[workflow])}


def verify(db, scope, task, sources, evidence_files, members, staging, originals):
    from . import gds_execution_state
    from .design_projection import _object

    state = gds_execution_state.read(db, scope, task["task_id"])
    point = json.loads(state["checkpoint"], object_pairs_hook=_object)
    saved = point.get("branch_input")
    if task["mode"] == "guided-ux":
        from .ux_progress import STEPS
        decisions = point.get("ux_decisions") or {}
        published = json.loads(task["payload"], object_pairs_hook=_object)
        if set(decisions) != set(STEPS) or decisions != published.get("ux_decisions"):
            raise ValueError("The UX decision receipt changed.")
    gds_execution_state.verify_dispatch(db, scope, state, point, historical=not staging)
    if not saved and not staging:
        return
    actual = [{k: v for k, v in source.items() if k != "source_id"} for source in sources]
    if (not saved or not actual or saved["members"] != actual or saved["source_id"] != task["source_id"]
            or saved["revision"] != task["base_revision"] or saved["evidence_lines"] != evidence(evidence_files[0]["text"])
            or sorted(saved["outputs"]) != sorted(m["native_name"] for m in members)
            or any(m["group_id"] != task["result_id"] for m in members)):
        raise ValueError("The design branch no longer matches its original input or companion group.")
    brief = saved.get("brief") or {}
    if "relation_id" in brief:
        # Replay only earlier verified publications and revisions. Catalog history would recurse here.
        from .artifact_revisions import extend
        items, _ = extend(db, scope, dict(originals), 0)
        target = actual[0]["version_id"]
        if target not in items:
            project = db.execute("SELECT * FROM project WHERE singleton=1").fetchone()
            fixed, _, _ = artifact_lineage.fixed_originals(db, scope, project, None, set())
            items.update(fixed)
        if brief_lineage(db, scope, items, items.get(target), relation_id=brief["relation_id"]) != brief:
            raise ValueError("The design branch's confirmed brief or reuse receipt changed.")
