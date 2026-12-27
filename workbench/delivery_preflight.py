"""Current-tree local preflight and bounded semantic inputs (AD-10/11, ADR-0031/32/35)."""

from base64 import b64decode
from hashlib import sha256
from itertools import combinations
import re

from .rule_check_documents import document_lines
from .delivery_portability import local_path, selected_links

from . import artifact_revisions, delivery_selection, delivery_tree, mechanics, save_evidence


RULE = "cross-file-9"
ROLE = "delivery-preflight"
ROUTE = "/api/projects/delivery/preflight"


def _issue(ref, location, actual, action="review_evidence"):
    return dict(filename=ref.get("filename"), native_name=ref.get("native_name"), version_id=ref.get("version_id"), location=location,
                actual=actual, action=action)


def locations(view):
    """Retain lost members' original names, even when they are no longer candidates."""
    issues = []
    for gap in view["gaps"]:
        kind = gap["location"]
        pin = view["pins"].get(kind, {})
        files = pin.get("files", [])
        if gap.get("files"):
            files = [i for i in files if i["native_name"] in gap["files"]]
        if kind == "source":
            files = [dict(version_id=gap["expected"])]
        findings = gap.get("findings", ())
        for detail in findings:
            for passage in detail.get("sources", ()):
                source = view["source"]
                name, digest = passage["name"], passage["sha256"]
                document = sha256(f"{source['id']}/{name}/{digest}".encode()).hexdigest()
                primary = (name == source["filename"] and digest == source["sha256"]
                           and passage["source_id"] == document)
                issues.append(dict(filename=name, source_id=passage["source_id"], sha256=digest,
                                   version_id=view["root_id"] if primary else passage["source_id"], line=passage["line"],
                                   location=f'{kind}/{passage["line"]}', actual=detail["code"],
                                   excerpt=passage["excerpt"], action=gap["action"]))
        if findings and all(f.get("sources") for f in findings):
            continue
        for ref in files or [view.get("root", {"version_id": view["root_id"]})]:
            issues.append({**gap, **_issue(ref, kind, gap["actual"], gap["action"])})
    return issues


def _check_facts(root, report, issues):
    result = report["combination"]["mechanics"]
    parameters = {}
    for item in result["quantities"]:
        key = item["id"]
        if key in parameters or not isinstance(item["label"], str) or not item["label"].strip():
            issues.append(_issue(root, "quantity/" + key, "invalid_parameter"))
        parameters[key] = item["label"]
    facts, owners = {}, set()
    for group in result["mechanisms"]:
        key = group["id"]
        if key in owners:
            issues.append(_issue(root, key, "duplicate_mechanism"))
        owners.add(key)
        for fact in group["facts"]:
            name = fact["id"]
            if name in facts:
                issues.append(_issue(root, name, "duplicate_fact"))
            if fact["quantity_id"] is not None and fact["quantity_id"] not in parameters:
                issues.append(_issue(root, key + "/" + name, "unknown_parameter"))
            facts[name] = fact
    for name, fact in facts.items():
        for key in fact["depends_on"]:
            if key not in facts:
                issues.append(_issue(root, name + "/" + key, "unknown_fact"))
    try:
        mechanics._verify_dependencies(facts)
    except KeyError:
        pass  # Reported individually above.
    except ValueError:
        issues.append(_issue(root, "mechanics", "circular_dependency"))
    return facts


def _document(db, scope, project, ref, issues, required, texts):
    version = ref["version_id"]
    items, _ = artifact_revisions.history(db, scope, project, version)
    item = items.get(version)
    if not item or item.get("project_id") != scope[1] or not item.get("markdown", "").strip():
        issues.append(_issue(ref, "file", "missing_original", "replace_or_clear"))
        return
    actual = delivery_tree.member(item)
    for key in actual:
        if ref.get(key) != actual[key]:
            issues.append(_issue(ref, key, "selection_changed", "replace_or_clear"))
    text = item["markdown"]
    raw = b64decode(item["original_base64"], validate=True) if item.get("original_base64") else text.encode()
    if sha256(raw).hexdigest() != ref["sha256"]:
        issues.append(_issue(ref, "sha256", "digest_mismatch", "replace_or_clear"))
    texts[version] = text
    if local_path(text):
        issues.append(_issue(ref, "content", "local_absolute_path", "replace_or_clear"))
    if ref.get("provenance"):
        return {}
    lines = _excerpts(text, ref["native_name"], required, issues=issues, ref=ref)
    # The verified publication, including any citation-checked revision, stays
    # bound to this combination. Only its decision-bearing lines form pairs.
    background = (item["native_name"] == "domain-research.md"
                  and item.get("workflow_id") == "gds-domain-research"
                  and item.get("origin_status") != "unverified")
    if not lines and not background:
        issues.append(_issue(ref, "content", "no_design_excerpt", "complete_stage"))
    return lines


# Keep original coordinates and only decision-bearing lines. Research observations
# alone do not establish a game constraint. They stay in the selected evidence tree.
_DESIGN = re.compile(
    r"\b(players?|co-?op|singleplayer|multiplayer|solo|offline|online|connectivity|network|matching|"
    r"campaign|gameplay|core loop|mechanics?|target experience|pillars?|rules?|controls?|input|"
    r"interaction|feedback|confirm|select|press|tap|show|display|unlock|costs?|turns?|rewards?|"
    r"victory|defeat|quest|story|narrative|dialogue|ending|scenes?|characters?|protagonist|"
    r"visual|palette|platform|progression|difficulty|inventory|abilities|combat)\b|"
    r"玩家|单人|多人|双人|联机|联网|在线|离线|匹配|玩法|循环|机制|体验|支柱|规则|操作|交互|"
    r"反馈|点击|按下|显示|确认|标记|代价|扣款|费用|回合|奖励|胜利|失败|叙事|剧情|结局|角色|"
    r"对白|主角|任务|视觉|界面|平台|难度|战斗|线索|解锁|上限|下限", re.I)
_DECISION = re.compile(
    r"\b(must|shall|cannot|never|only|always|requires?|mandatory|forbidden|decision|constraint|"
    r"recommended?|recommendation|design implication|when|before|after|unless)\b|"
    r"必须|应当|需要|禁止|不得|只能|仅限|不能|允许|始终|决定|约束|建议|设计启示|每次|之前|之后|否则", re.I)


# Preserve explicit requirements in mixed reports even without a design keyword.
_RESEARCH_REQUIREMENT = re.compile(
    r"\b(?:must|shall|mandatory|forbidden|design constraint|design decision)\b|"
    r"必须|应当|禁止|不得|只能|仅限|设计约束|设计决定|设计要求|(?:固定|仅支持)\s*(?:\d+|单|双|多|一|两)\s*人", re.I)


_FIELD = re.compile(
    r"(?:[\u4e00-\u9fff]{0,12}人数|玩家数量|游玩方式|游玩模式|连线|联机方式|联网要求|连接方式|支持平台|"
    r"(?:supported|max(?:imum)?|min(?:imum)?) (?:players?|player count)|"
    r"players?|player count|number of players|network|connectivity|platforms?)", re.I)


# AD-11. Mode constraints can stand alone in headings, prose, lists or table cells.
_MODE = re.compile(
    r"单人|双人|多人|联机|联网|离线|在线|(?:无需|不需|需要|必须有)网络|(?:\d+|[一二三四五六七八九十两]+)\s*人|"
    r"\b(?:single[ -]?player|multi[ -]?player|solo|co-?op|online|offline|\d+[ -]?players?)\b", re.I)


_PREFIX = re.compile(r"^(?:>\s*)*(?:(?:[-+*]|\d+[.)]|#{1,6})\s+)?")
_UNRESOLVED = re.compile(r"(?:TBD|TBC|待定|未知|待确认|待补充|\[link\]|[-—?？]+)?[.。]?", re.I)


def _cells(line):
    if "|" not in line:
        return []
    return [v.strip(" *~_\x60") for v in re.split(r"(?<!\\)\|", line.removeprefix("|").removesuffix("|"))]


def _field_parts(bare):
    parts = re.split("[:：=]", bare, maxsplit=1)
    return parts[0].strip(" *~_`"), parts[1].strip() if len(parts) == 2 else ""


def _fields(rows, excerpts, pending):
    """Keep field/value relationships and their original line numbers (AD-11)."""
    columns, header, heading = [], None, None
    for i, (n, line, clean) in enumerate(rows):
        cells = _cells(clean)
        if columns and (not cells or n != rows[i-1][0] + 1):
            columns = []
        if cells and i + 1 < len(rows) and rows[i+1][0] == n + 1:
            sep = _cells(rows[i+1][2])
            if sep and all(re.fullmatch(r":?-+:?", v) for v in sep):
                columns = [j for j, cell in enumerate(cells) if _FIELD.fullmatch(cell)]
                if columns:
                    header = n
                    pending[n] = line
                heading = None
                continue
        if not clean or re.fullmatch(r"[| :_=-]+", clean):
            continue
        bare = _PREFIX.sub("", clean).strip(" #*~_\x60")
        key, value = _field_parts(bare)
        values = []
        if columns:
            values = [cells[j] if j < len(cells) else "" for j in columns]
            if header in pending:
                excerpts[header] = pending.pop(header)
        elif cells and _FIELD.fullmatch(cells[0]):
            values = [cells[1] if len(cells) > 1 else ""]
        elif _FIELD.fullmatch(key):
            if not value and re.match(r"^#{1,6}\s", clean):
                pending[n], heading = line, n
                continue
            values = [value]
        elif heading is not None and not re.match(r"^#{1,6}\s", clean):
            if not _UNRESOLVED.fullmatch(bare):
                excerpts[heading] = pending.pop(heading)
                excerpts[n] = line
        heading = None
        if values:
            if any(_UNRESOLVED.fullmatch(value.strip(" *~_\x60")) for value in values):
                pending[n] = line
            else:
                excerpts[n] = line


# AD-11. Match visible content, but always cite the unmodified source row.
def _visible(line):
    text = re.sub(r"https?://[^\s)]+", "[link]", line, flags=re.I)
    text = re.sub(r"\[([^\[\]\n]+)\]\([^)\n]*\)", r"\1", text)
    prefix = _PREFIX.match(text).end()
    return text[:prefix] + re.sub(r"[*_\x60~]", "", text[prefix:])


_TARGET = re.compile(r"本作|本游戏|本项目|这款游戏|\b(?:this|our) (?:game|project)\b", re.I)
_SECTION = re.compile(
    r"(?:本作|本游戏|本项目)?(?:设计|玩法|游戏)(?:要求|约束|决定|限制|建议|启示)|"
    r"(?:game|design) (?:requirements?|constraints?|decisions?|implications?)", re.I)


def _passages(rows, pending):
    """Keep a decision heading with its supporting paragraph, table or list."""
    chosen = set()
    section = depth = None
    for n, line, clean in rows:
        heading = re.match(r"^#{1,6}\s", clean)
        bare = _PREFIX.sub("", clean).strip(" #")
        label = bare.rstrip(":：").strip()
        level = len(heading[0].strip()) if heading else 0
        field, value = _field_parts(bare)
        nested = bool(depth and level > depth and _FIELD.fullmatch(field.strip()))
        if not nested and (heading or (bare.endswith((":", "：")) and not _FIELD.fullmatch(label))):
            section = depth = None
        if nested:
            if value and not _UNRESOLVED.fullmatch(value):
                pending.pop(section, None)
            chosen.add(n)
            continue
        if _SECTION.fullmatch(label) or (_TARGET.fullmatch(label) and (heading or label != bare)):
            section, depth = n, level
            pending[n] = line
            chosen.add(n)
            continue
        if not bare:
            if not depth and section not in pending:
                section = None
            continue
        if re.fullmatch(r"[| :_=-]+", bare):
            if section is not None and "|" in bare:
                chosen.add(n)  # Keep table structure for _fields, never as a passage.
            continue
        if re.fullmatch(r"(?:(?:see|source|参见|来源)[:： ]*)?(?:\[link\]|\[[^\]]+\]\([^)]+\))[.。]?",
                        _PREFIX.sub("", line), re.I) or re.fullmatch(
                            r"(?:(?:see|source|参见|来源)[:： ]*)?\[link\][.。]?", bare, re.I):
            # A standalone citation is not a new section. Only implicit paragraph scopes end here.
            if not depth:
                section = None
            continue
        if section is not None:
            if not _UNRESOLVED.fullmatch(bare):
                pending.pop(section, None)
            chosen.add(n)
        # Keep project-specific statements for semantic judgment even if
        # their wording does not match a known field or imperative.
        if _TARGET.search(clean):
            chosen.add(n)
    return chosen


def _excerpts(text, native_name="", required=(), *, issues=None, ref=None):
    # Exclude metadata, code examples and opaque link destinations before field matching.
    excerpts, pending = {}, {}
    research = native_name == "domain-research.md"
    rows = [(n, line.strip(), _visible(line.strip())) for n, line in document_lines(text, visible_fragments=True)]
    chosen = _passages(rows, pending)
    _fields([row for row in rows if row[0] in chosen] if research else rows, excerpts, pending)
    for n, line, clean in rows:
        if not line or re.fullmatch(r"[| :_=-]+|G[1-4]: (?:not )?applicable(?: - .+)?", line, re.I):
            continue
        if re.fullmatch(r"(?:[-*#\s]|\[link\]|\[\w+\]\(\[link\]\))+", clean):
            continue
        decision = _DECISION.search(clean)
        if research and _RESEARCH_REQUIREMENT.search(clean):
            excerpts[n] = line
        if not research and _MODE.search(clean):
            excerpts[n] = line
        if n not in chosen and not decision and re.fullmatch(r"#{1,6}\s+[^:：.!?。！？]+", clean):
            continue  # A section label alone is not a cited design decision.
        design = _DESIGN.search(clean)
        if n in required or n in chosen or (design and decision if research else design or decision):
            excerpts[n] = line
    if issues is not None:
        for n in pending:
            issues.append(_issue(ref, f"content/{n}", "missing_design_value", "complete_stage"))
    return dict(sorted(excerpts.items()))


def inspect(db, scope, project, view, composition):
    """Read only authoritative members. A failed check never yields a dispatchable plan."""
    issues = locations(view)
    if not composition or issues:
        return issues, None
    binding, report = composition["binding"], composition["report"]
    if not view["eligible"] or save_evidence.digest(binding) != view["combination_id"]:
        delivery_selection._changed()
    root = next(ref for ref in binding["members"] if ref["version_id"] == binding["root"])
    facts = _check_facts(root, report, issues)
    required = {s["line"] for fact in facts.values() for s in fact["sources"] if "line" in s}
    refs, lines, texts = {}, {}, {}
    for ref in binding["members"]:
        version = ref["version_id"]
        if ref.get("provenance"):
            _document(db, scope, project, ref, issues, (), texts)
            continue
        refs[version] = ref
        lines[version] = _document(db, scope, project, ref, issues,
                                   required if version == binding["root"] else (), texts)
    if not issues:
        for key, line, _, _, dest in selected_links(binding, texts):
            if not dest:
                issues.append(dict(_issue(refs[key], f"link/{line}", "unresolved_reference", "replace_or_clear"),
                                   line=line))
    if not issues and local_path((binding, report)):
        issues.append(_issue(root, "evidence", "local_absolute_path", "review_evidence"))
    for name, fact in facts.items():
        if any(ref.get("line") not in (lines[binding["root"]] or {}) for ref in fact["sources"]):
            issues.append(_issue(root, "mechanics/" + name, "unverified_passage"))
    # Only text originals pinned by the selected G1 receipt, never a directory or other UX candidates.
    document_keys = {d["source_id"] for d in binding["layers"]["G1"]["documents"]}
    for doc in report["documents"][1:]:
        key = doc["document_id"]
        if "text" not in doc or any(i["sha256"] == doc["sha256"] and i["native_name"] == doc["name"]
                                    for i in refs.values()):
            continue
        if key not in document_keys:
            issues.append(_issue(root, doc["name"], "unknown_reference"))
            continue
        attachment = dict(filename=doc["name"], version_id=key, native_name="referenced_text")
        lines[key] = _excerpts(doc["text"], issues=issues, ref=attachment)
        if not lines[key]:
            issues.append(_issue(root, doc["name"], "no_design_excerpt"))
        refs[key] = dict(version_id=key, filename=doc["name"], native_name="referenced_text",
                         revision=root["revision"], sha256=doc["sha256"], root_id=root["version_id"])
    from .prototype_gate import allow_layer
    for layer, data in binding["layers"].items():
        if not allow_layer(layer, data, binding):
            issues.append(_issue(root, layer, "rules_incomplete"))
    for kind, pin in binding["pins"].items():
        if kind in ("mechanics", "pillars"):
            continue
        for ref in pin["files"]:
            if refs.get(ref["version_id"]) != ref:
                issues.append(_issue(ref, kind, "unknown_reference"))
            if kind in ("ux", "narrative") and ref["group_id"] != pin["id"]:
                issues.append(_issue(ref, kind, "group_mismatch", "replace_or_clear"))
    if issues:
        return issues, None
    return [], _plan(scope, view, binding, refs, lines, facts)


def _plan(scope, view, binding, refs, lines, facts):
    root = binding["root"]
    pins = binding["pins"]
    # The mechanics source is the selected GDD, never the model's description of a fact.
    rule_id = pins["mechanics"]["id"]
    refs[rule_id] = dict(refs[root], evidence=rule_id, native_name="mechanics")
    lines[rule_id] = {s["line"]: lines[root][s["line"]] for f in facts.values() for s in f["sources"]}
    digests = {}
    for key, ref in refs.items():
        edges = [pin for pin in pins.values() if any(f["version_id"] == key for f in pin.get("files", []))]
        if ref["native_name"] == "narrative-design.md":
            edges.append(binding["narrative"])
        if key == rule_id:
            edges = [pins["mechanics"], binding["layers"]]
        digests[key] = save_evidence.digest([ref, edges, lines[key]])
    pairs = {}
    decisions = sorted(key for key in refs if lines[key])
    for left, right in combinations(decisions, 2):
        kinds = {refs[left]["native_name"], refs[right]["native_name"]}
        focus = "cross-file"
        if {root, pins["brief"]["id"]} == {left, right}:
            focus = "brief/gdd"
        elif "mechanics" in kinds:
            if "narrative-design.md" in kinds:
                focus = "narrative/mechanics"
            elif root in (left, right) or "EXPERIENCE.md" in kinds:
                focus = "interaction/rules"
        key = save_evidence.digest([scope, RULE, binding["contracts"], focus, digests[left], digests[right]])
        pairs[key] = dict(left=left, right=right, focus=focus)
    fingerprint = save_evidence.digest([view["combination_id"], RULE, sorted(pairs)])
    from .delivery_owner import sections
    return dict(fingerprint=fingerprint, pairs=pairs, refs=refs, lines=lines, sections=sections(binding))
