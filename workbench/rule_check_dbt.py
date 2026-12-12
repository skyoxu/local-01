"""Check scoped data-table ownership and consumer values (E03-REQ-09)."""

from collections import defaultdict

from .rule_check_tables import (
    column_aliases, decimal, decimal_text, declared_rows, empty_layer, exclusion_conflicts,
    fields, finding, layer_result, normalized, unit_text,
)


_COLUMNS = column_aliases(identifier=("id", "parameter", "parameter id", "参数", "编号", "规则"),
                          scope=("范围", "作用域"), unit=("单位",),
                          role=("type", "kind", "角色", "类型"), value=("值", "取值", "数值"))
_ROLES = {
    "authority": "authority", "definition": "authority", "authoritative": "authority", "权威": "authority",
    "定义": "authority", "权威定义": "authority",
    "consumer": "consumer", "use": "consumer", "usage": "consumer", "引用": "consumer", "消费": "consumer",
    "消费者": "consumer", "使用": "consumer",
}
_SECTIONS = ("dbt", "data & balance tables", "data and balance tables", "数据平衡表", "数据与平衡表")
_REASON = "Compare each declared consumer with its authoritative value in the same scope and unit."


def _partial_identity(row):
    """Use visible prefix fields as evidence of ambiguity, never as verified values."""
    columns = [_COLUMNS.get(normalized(column)) for column in row["columns"]]
    cells = row["cells"]
    keys = ("identifier", "scope", "role")
    positions = {key: columns.index(key) for key in keys if columns.count(key) == 1}
    role_pos = positions.get("role")
    role = _ROLES.get(normalized(cells[role_pos])) if role_pos is not None and role_pos < len(cells) else None
    oriented = role is not None and not any(
        _ROLES.get(normalized(value)) for value in cells[:role_pos]
    )
    item = {}
    identifier_pos = positions.get("identifier")
    if identifier_pos is not None and identifier_pos < len(cells) and (
            identifier_pos == 0 or oriented and identifier_pos < role_pos):
        item["identifier"] = cells[identifier_pos]
    scope_pos = positions.get("scope")
    if oriented and scope_pos is not None and scope_pos < role_pos:
        item.update(scope=cells[scope_pos], role=cells[role_pos])
    return item


def _entry(row):
    complete = fields(row, _COLUMNS)
    item = complete or _partial_identity(row)
    role = _ROLES.get(normalized(item.get("role", "")))
    identifier, scope = (normalized(item.get(field, "")) for field in ("identifier", "scope"))
    unit = unit_text(item.get("unit", ""))
    try:
        value = decimal(complete.get("value", ""))
    except ValueError:
        value = None
    return item, identifier, scope, role, unit, value


def authority_index(rows):
    """Keep complete authorities and any competing evidence with a recognizable identity."""
    candidates = defaultdict(list)
    for row in rows:
        _, identifier, scope, role, unit, value = _entry(row)
        if identifier and role != "consumer":
            candidates[identifier, scope].append((value if role == "authority" else None, unit, row["source"]))
    return candidates


def authority_candidates(index, identifier, scope, unit):
    exact = index.get((identifier, scope), [])
    unknown = index.get((identifier, ""), [])
    refs = [item[2] for item in (*exact, *unknown)]
    if scope and len(exact) == 1 and not unknown and exact[0][0] is not None and exact[0][1] and exact[0][1] == unit:
        return exact[0], refs
    return None, refs


def inspect_dbt(documents):
    rows, markers = declared_rows(documents, _SECTIONS, ("dbt-",))
    table = {"kind": "DBT", "rows": rows}
    if not rows:
        return empty_layer(documents, "G2", table, markers, _REASON)
    grouped = defaultdict(list)
    findings = []
    ambiguous = defaultdict(list)
    for row in rows:
        item, identifier, scope, role, unit, value = _entry(row)
        if not identifier or not scope or not unit or not role or value is None:
            findings.append(finding("unresolved_dbt_entry", "pending", sources=[row["source"]],
                                    target=item.get("identifier") or row["cells"][0], scope=scope or None))
            if identifier:
                ambiguous[identifier, scope].append(row["source"])
            continue
        row["entry"] = {**item, "role": role}
        grouped[identifier, scope].append((role, unit, value, row["source"]))

    for (identifier, scope), items in grouped.items():
        authority = [item for item in items if item[0] == "authority"]
        consumers = [item for item in items if item[0] == "consumer"]
        where = {"target": identifier, "scope": scope}
        sources = [item[3] for item in items]
        unclear = [*ambiguous.get((identifier, scope), []), *ambiguous.get((identifier, ""), [])]
        if unclear:
            findings.append(finding("ambiguous_dbt_scope", "pending", sources=[*sources, *unclear], **where))
            continue
        if len(authority) != 1:
            code = "missing_dbt_authority" if not authority else "multiple_dbt_authorities"
            findings.append(finding(code, "pending", sources=sources, **where))
            continue
        _, unit, value, source = authority[0]
        authority_details = {**where, "unit": unit, "expected": decimal_text(value)}
        if not consumers:
            findings.append(finding("dbt_authority", "pass", sources=[source], **authority_details))
        for _, consumer_unit, actual, consumed_at in consumers:
            status = "pending" if unit != consumer_unit else "issue" if actual != value else "pass"
            codes = {"pending": "dbt_unit_ambiguous", "issue": "dbt_value_conflict", "pass": "dbt_value_match"}
            findings.append(finding(codes[status], status, sources=[source, consumed_at],
                                    **authority_details, actual=decimal_text(actual), consumer_unit=consumer_unit))
    findings.extend(exclusion_conflicts(documents, "G2", [rows[0]["source"]]))
    return layer_result(findings, table, _REASON)
