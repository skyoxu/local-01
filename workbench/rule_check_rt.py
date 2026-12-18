"""Walk explicit ordered rule tables and their declared scenarios (E03-REQ-10)."""

from collections import defaultdict
import operator
import re

from .rule_check_intervals import UNBOUNDED, axes, covering_indices, intersect
from .rule_check_tables import (
    column_aliases, decimal, declared_rows, empty_layer, exclusion_conflicts, fields, finding, layer_result, normalized,
)


_COLUMNS = column_aliases(
    route=("table", "规则表", "流程"), identifier=("id", "编号", "分支", "场景"),
    role=("type", "kind", "类型", "角色"), condition=("when", "guard", "条件", "前提"),
    action=("result", "动作", "结果"), state=("input", "initial state", "输入", "初始状态"),
    expected=("expected branch", "expect", "预期分支", "预期"),
)
_SECTIONS = ("rt", "rule table", "rule tables", "ordered rules", "规则表", "路由表", "决策表", "有序分支")
_COMPARISON = re.compile(r"([^\s<>=≤≥]+(?:[ ][^\s<>=≤≥]+)*)\s*(<=|>=|==|≤|≥|=|<|>)\s*([^\s]+)")
_AND = re.compile(r"\s*(?:&&|[，,]?\s*且|;|；|，)\s*|\s+and\s+", re.I)
_DEFAULTS = {"default", "otherwise", "else", "兜底", "否则", "默认"}
_ROLES = {"branch": "branch", "分支": "branch", "scenario": "scenario", "场景": "scenario",
          "default": "default", "兜底": "default", "默认": "default", "domain": "domain", "数值域": "domain"}
_TESTS = {"=": operator.eq, "==": operator.eq, "<": operator.lt, ">": operator.gt, "≤": operator.le,
          "≥": operator.ge, "<=": operator.le, ">=": operator.ge}
_CANONICAL = {"==": "=", "≤": "<=", "≥": ">="}
_REASON = "Replay explicit initial states through ordered conditions and identify the first matching branch."


def _conditions(text):
    conditions = []
    for part in _AND.split(text):
        match = _COMPARISON.fullmatch(part.strip())
        if match is None:
            raise ValueError("Unknown branch condition.")
        name, comparator, value = match.groups()
        conditions.append((normalized(name), _CANONICAL.get(comparator, comparator), decimal(value)))
    return conditions


def _alternatives(text):
    """A short numeric list on one equality is a union, never a continuous range."""
    if "或" not in text:
        return [_conditions(text)]
    parts = _AND.split(text)
    candidates = [i for i, part in enumerate(parts) if "或" in part]
    if len(candidates) != 1:
        raise ValueError("Ambiguous alternatives.")
    index, = candidates
    first, *rest = parts[index].split("或")
    name, op, value = _conditions(first)[0]
    if op != "=" or len(rest) > 15:
        raise ValueError("Expected a short list of equality values.")
    others = [test for i, part in enumerate(parts) if i != index for test in _conditions(part)]
    return [others + [(name, op, n)] for n in dict.fromkeys([value, *map(decimal, rest)])]


def _state(text):
    state = {}
    for name, comparator, value in _conditions(text):
        if comparator != "=" or name in state:
            raise ValueError("Initial states must set exactly one value per field.")
        state[name] = value
    return state


def _intervals(conditions):
    lower, upper = {}, {}
    for name, op, value in conditions:
        if op[0] == ">" or op == "=":
            candidate = (value, op == ">")
            lower[name] = max(candidate, lower.get(name, candidate))
        if op[0] == "<" or op == "=":
            candidate = (value, op != "<")
            upper[name] = min(candidate, upper.get(name, candidate))
    box = intersect((lower, upper), UNBOUNDED)
    if box is None:
        raise ValueError("A branch contains incompatible constraints.")
    return box


def _record(row):
    data = fields(row, _COLUMNS)
    identifier = normalized(data.get("identifier", ""))
    route = normalized(data.get("route", ""))
    role = _ROLES.get(normalized(data.get("role", "")))
    if not route or role is None or not (identifier or role == "domain"):
        raise ValueError("A rule row needs a route, ID and role.")
    if role == "domain":
        conditions = _conditions(data.get("condition", ""))
        intervals = _intervals(conditions)
        if len(axes(intervals)) != 1:
            raise ValueError("A declared numeric domain must specify exactly one state field.")
        return {**data, "route": route, "role": role, "conditions": conditions, "intervals": intervals}
    if role == "scenario":
        return {**data, "identifier": identifier, "route": route, "role": role}
    default = normalized(data.get("condition", "")) in _DEFAULTS or (
        role == "default" and not data.get("condition"))
    if not data.get("action") or role == "default" and not default:
        raise ValueError("A branch must declare its action and an explicit condition or fallback.")
    options = [[]] if default else _alternatives(data.get("condition", ""))
    return {**data, "identifier": identifier, "route": route, "role": "branch", "default": default,
            "options": options, "boxes": [_intervals(option) for option in options]}


def _branches(route, rows, domain):
    findings = []
    ids = set()
    shadowed = set()
    proven_fallbacks = set()
    bound, domain_refs = (domain[0]["intervals"], [domain[1]]) if domain else (UNBOUNDED, [])
    boxes, owners = [], []
    for index, (branch, source) in enumerate(rows):
        identifier = branch["identifier"]
        if identifier in ids:
            findings.append(finding("duplicate_rt_branch", "pending", target=identifier, route=route, sources=[source]))
        ids.add(identifier)
        targets = [t for box in branch["boxes"] if (t := intersect(box, bound)) is not None]
        proofs = [covering_indices(t, boxes) for t in targets]
        boxes.extend(branch["boxes"])
        owners.extend([index] * len(branch["boxes"]))
        if not targets:
            findings.append(finding("rt_branch_outside_domain", "issue", target=identifier, route=route,
                                    sources=[*domain_refs, source]))
            shadowed.add(identifier)
            continue
        if not all(proofs):
            continue
        prior = sorted({owners[p] for proof in proofs for p in proof})
        refs = [*domain_refs, *(rows[position][1] for position in prior), source]
        proof = [rows[position][0]["identifier"] for position in prior]
        if branch["default"]:
            proven_fallbacks.add(identifier)
            findings.append(finding("rt_fallback_unreachable", "pass", target=identifier, route=route,
                                    coverage=proof, sources=refs))
        else:
            shadowed.add(identifier)
            details = {"matched": proof[0]} if len(prior) == 1 else {"coverage": proof}
            findings.append(finding("rt_branch_shadowed", "issue", target=identifier, route=route,
                                    sources=refs, **details))
    return findings, shadowed, proven_fallbacks


def _replay(route, branches, scenario, source, domain):
    detail = {"target": scenario["identifier"], "route": route}
    refs = [source]
    try:
        state = _state(scenario.get("state", ""))
    except ValueError:
        return finding("unresolved_rt_initial_state", "pending", sources=refs, **detail)
    detail.update(state={name: str(value) for name, value in state.items()},
                  expected_branch=normalized(scenario.get("expected", "")), path=[])
    if domain:
        rule, reference = domain
        refs.append(reference)
        name = next(iter(axes(rule["intervals"])))
        if name not in state:
            return finding("unresolved_rt_initial_state", "pending", sources=refs, **detail)
        if not all(_TESTS[op](state[field], value) for field, op, value in rule["conditions"]):
            return finding("rt_initial_state_outside_domain", "issue", sources=refs, **detail)
    for branch, reference in branches:
        status = "false"
        for option in branch["options"]:
            tests = [_TESTS[op](state[name], value) if name in state else None for name, op, value in option]
            if False not in tests:
                status = "unknown" if None in tests else "match"
                if status == "match":
                    break
        refs.append(reference)
        detail["path"].append({"branch": branch["identifier"], "condition": branch.get("condition") or "default",
                               "status": status})
        if status == "false":
            continue
        if status == "unknown":
            return finding("unresolved_rt_initial_state", "pending", sources=refs, **detail)
        detail.update(matched=branch["identifier"], action=branch["action"], fallback=branch["default"])
        if not detail["expected_branch"]:
            return finding("missing_rt_expectation", "pending", sources=refs, **detail)
        if detail["expected_branch"] != branch["identifier"]:
            return finding("unexpected_rt_branch", "issue", sources=refs, **detail)
        return finding("rt_fallback_match" if branch["default"] else "rt_branch_match", "pass", sources=refs, **detail)
    return finding("rt_no_matching_branch", "issue", sources=refs, **detail)


def inspect_rt(documents):
    rows, markers = declared_rows(documents, _SECTIONS, ("rt-",))
    table = {"kind": "RT", "rows": rows}
    if not rows:
        return empty_layer(documents, "G3", table, markers, _REASON)
    routes = defaultdict(lambda: {"branches": [], "scenarios": [], "domains": [], "unresolved": []})
    findings = []
    for row in rows:
        try:
            entry = _record(row)
        except ValueError:
            route = normalized(fields(row, _COLUMNS).get("route", ""))
            routes[route]["unresolved"].append(row["source"])
            findings.append(finding("unresolved_rt_entry", "pending", sources=[row["source"]]))
        else:
            group = {"branch": "branches", "scenario": "scenarios", "domain": "domains"}[entry["role"]]
            routes[entry["route"]][group].append((entry, row["source"]))
    for route, rule in routes.items():
        branches, scenarios, domains = rule["branches"], rule["scenarios"], rule["domains"]
        # Unparsed conditions might have priority over every known branch.
        if rule["unresolved"] or routes.get("", {}).get("unresolved"):
            continue
        if len(domains) > 1:
            findings.append(finding("rt_multiple_domains", "pending", route=route, sources=[ref for _, ref in domains]))
            continue
        domain = domains[0] if domains else None
        declared, shadowed, proven_fallbacks = _branches(route, branches, domain)
        findings.extend(declared)
        if not branches or not scenarios:
            findings.append(finding("missing_rt_branches_or_scenarios", "pending", route=route,
                                    sources=[source for _, source in (*branches, *scenarios)]))
            continue
        actual = [_replay(route, branches, scenario, source, domain) for scenario, source in scenarios]
        findings.extend(actual)
        fallbacks = [(branch, source) for branch, source in branches if branch["default"]]
        covered = {item["matched"] for item in actual if item["status"] == "pass"}
        pending_fallbacks = [source for branch, source in fallbacks
                             if branch["identifier"] not in covered | proven_fallbacks]
        if not fallbacks:
            box, refs = (domain[0]["intervals"], [domain[1]]) if domain else (UNBOUNDED, [])
            indexed = [(i, guard) for i, (branch, _) in enumerate(branches) for guard in branch["boxes"]]
            proof = sorted({indexed[i][0] for i in covering_indices(box, [guard for _, guard in indexed])})
            if proof:
                findings.append(finding("rt_no_unmatched_state", "pass", route=route,
                                        coverage=[branches[i][0]["identifier"] for i in proof],
                                        sources=[*refs, *(branches[i][1] for i in proof)]))
            else:
                findings.append(finding("rt_fallback_not_verified", "pending", route=route, sources=refs))
        elif pending_fallbacks:
            findings.append(finding("rt_fallback_not_verified", "pending", route=route, sources=pending_fallbacks))
        untested = [source for branch, source in branches
                    if not branch["default"] and branch["identifier"] not in covered | shadowed]
        if untested:
            findings.append(finding("rt_branches_not_verified", "pending", route=route, sources=untested))
    findings.extend(exclusion_conflicts(documents, "G3", [rows[0]["source"]]))
    return layer_result(findings, table, _REASON)
