"""Recompute explicit ordered number ledgers from declared, unit-bearing inputs (E03-REQ-11)."""

from collections import defaultdict
from decimal import (
    DecimalException, Inexact, ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_EVEN, ROUND_HALF_UP, localcontext,
)

from .rule_check_dbt import authority_candidates, authority_index, inspect_dbt
from .rule_check_led_native import native_supply
from .rule_check_tables import (
    column_aliases, decimal, decimal_text, declared_rows, empty_layer, exclusion_conflicts,
    fields, finding, layer_result, normalized, unit_text,
)


_SECTIONS = ("led", "numeric ledger", "calculation ledger", "modifier composition", "数值账本", "计算账本", "组合结算")
_COLUMNS = column_aliases(
    calculation=("ledger", "case", "计算", "案例", "结算"), identifier=("id", "编号", "名称"),
    role=("type", "kind", "类型", "角色"), operation=("operator", "op", "操作", "运算"),
    operand=("input", "argument", "输入", "参数"), value=("amount", "值", "数值"), unit=("单位",),
    order=("step", "position", "次序", "序号"),
)
_ROLES = {"input": "input", "输入": "input", "start": "start", "开始": "start", "初始": "start", "step": "step",
          "步骤": "step", "claim": "claim", "expected": "claim", "原稿": "claim", "声称": "claim", "预期": "claim"}
_OPERATIONS = {
    "replace": "replace", "替换": "replace", "add": "add", "加": "add", "加成": "add", "subtract": "subtract",
    "减": "subtract", "multiply": "multiply", "乘": "multiply", "倍率": "multiply",
    "min": "min", "lower limit": "min", "下限": "min", "max": "max", "upper limit": "max", "上限": "max",
    "floor": "floor", "向下取整": "floor", "ceil": "ceil", "向上取整": "ceil", "truncate": "truncate",
    "截断": "truncate", "half_up": "half_up", "四舍五入": "half_up", "half_even": "half_even",
}
_ROUND = {"floor": ROUND_FLOOR, "ceil": ROUND_CEILING, "truncate": ROUND_DOWN, "half_up": ROUND_HALF_UP,
          "half_even": ROUND_HALF_EVEN}
_DIMENSIONLESS = {"1", "ratio", "x", "×", "倍", "无量纲"}
_REASON = "Recompute each declared ledger in its original order using Decimal and explicit units."
_LIMIT = 25


def _error(code, row, **details):
    return finding(code, "pending", sources=[row["source"]], **details)


def _quantity(row, inputs, *, dbt=None, related=None, literal_only=False):
    """An operand refers to a named input or one unit-bearing literal."""
    name = normalized(row.get("operand", ""))
    value = row.get("value", "")
    unit = unit_text(row.get("unit", ""))
    if name.startswith("dbt:"):
        identifier, separator, scope = name.removeprefix("dbt:").partition("@")
        reference, refs = authority_candidates(dbt, identifier.strip(), scope.strip(), unit) \
            if dbt is not None and separator else (None, [])
        if related is not None:
            related.extend(refs)
        if reference is None or value:
            raise ValueError("A DBT operand requires a unique scoped authority and matching unit.")
        return reference
    if name:
        if literal_only or value or name not in inputs:
            raise ValueError("Missing or mixed input reference.")
        amount, input_unit, source = inputs[name]
        if unit and unit != input_unit:
            raise ValueError("An input reference uses a different unit.")
        return amount, input_unit, source
    if not unit:
        raise ValueError("A literal requires a unit.")
    return decimal(value), unit, row["source"]


def _apply(current, operand, operation, unit, operand_unit):
    if operation == "multiply":
        if operand_unit.casefold() not in _DIMENSIONLESS:
            raise ValueError("A multiplier must be dimensionless.")
        return current * operand
    if operation in _ROUND:
        if operand_unit.casefold() not in _DIMENSIONLESS or not 0 <= operand <= 18 or operand != int(operand):
            raise ValueError("Rounding requires an explicit precision from 0 to 18 decimal places.")
        with localcontext() as context:
            context.traps[Inexact] = False
            return current.quantize(decimal("1").scaleb(-int(operand)), rounding=_ROUND[operation])
    if unit != operand_unit:
        raise ValueError("This operation requires matching units.")
    if operation == "replace":
        return operand
    if operation == "add":
        return current + operand
    if operation == "subtract":
        return current - operand
    if operation == "min":
        return max(current, operand)
    if operation == "max":
        return min(current, operand)
    raise ValueError("Unknown operation.")


def _replay(name, rows, dbt):
    start = [item for item in rows if item["role"] == "start"]
    claims = [item for item in rows if item["role"] == "claim"]
    steps = [item for item in rows if item["role"] == "step"]
    if len(start) != 1 or len(claims) != 1 or not steps or len(steps) > _LIMIT:
        return finding("missing_or_ambiguous_led_declarations", "pending", target=name,
                       sources=[row["source"] for row in rows])
    if rows.index(start[0]) > rows.index(steps[0]) or rows.index(claims[0]) < rows.index(steps[-1]):
        return finding("led_declaration_order", "issue", target=name, sources=[row["source"] for row in rows])
    inputs = {}
    row = start[0]
    trail = []
    refs = []
    operand_refs = []
    try:
        for declaration in (item for item in rows if item["role"] == "input"):
            row = declaration
            key = normalized(declaration.get("identifier", ""))
            if not key or key in inputs:
                raise ValueError("Missing or duplicate input ID.")
            inputs[key] = _quantity(declaration, inputs, dbt=dbt, related=operand_refs, literal_only=True)
            refs.extend([declaration["source"], inputs[key][2]])
        row = start[0]
        current, unit, reference = _quantity(row, inputs, dbt=dbt, related=operand_refs)
        refs.extend([row["source"], reference])
        initial = decimal_text(current)
        with localcontext() as context:
            context.prec = 80
            context.traps[Inexact] = True
            for index, row in enumerate(steps, 1):
                if row.get("order") and row["order"] != str(index):
                    return finding("led_step_order", "issue", target=name, sources=[row["source"]], steps=trail)
                amount, amount_unit, operand_source = _quantity(row, inputs, dbt=dbt, related=operand_refs)
                operation = _OPERATIONS.get(normalized(row.get("operation", "")))
                before = current
                current = _apply(current, amount, operation, unit, amount_unit)
                refs.extend([row["source"], operand_source])
                trail.append({"operation": operation, "before": decimal_text(before), "operand": decimal_text(amount),
                              "operand_unit": amount_unit, "after": decimal_text(current), "source": row["source"],
                              "input_source": operand_source})
            row = claims[0]
            claim, claim_unit, claim_source = _quantity(row, inputs, literal_only=True)
            if claim_unit != unit:
                raise ValueError("The stated result must use the same unit as the calculation.")
            refs.extend([row["source"], claim_source])
            difference = current - claim
    except (DecimalException, ValueError):
        return finding("unresolved_led_input_or_operation", "pending", target=name, steps=trail,
                       sources=[row["source"], *operand_refs])
    return calculation_finding(name, initial, current, claim, difference, unit, trail, refs)


def calculation_finding(name, initial, computed, claim, difference, unit, steps, refs):
    refs = list({(ref["source_id"], ref["start"], ref["end"]): ref for ref in refs}.values())
    status = "pass" if difference == 0 else "issue"
    return finding("led_result_match" if status == "pass" else "led_result_mismatch", status,
                   target=name, initial=initial, computed=decimal_text(computed), claim=decimal_text(claim),
                   difference=decimal_text(difference), unit=unit, steps=steps, sources=refs)


def inspect_led(documents, dbt=None):
    rows, markers = declared_rows(documents, _SECTIONS, ("led-", "mod-"))
    table = {"kind": "LED", "rows": rows}
    if not rows:
        return empty_layer(documents, "G4", table, markers, _REASON)
    dbt_rows = (dbt if dbt is not None else inspect_dbt(documents))["table"]["rows"]
    authority = authority_index(dbt_rows)
    collections = defaultdict(list)
    findings = []
    unresolved = set()
    for row in rows:
        item = fields(row, _COLUMNS)
        name = normalized(item.get("calculation", ""))
        role = _ROLES.get(normalized(item.get("role", "")))
        if name and role:
            collections[name].append({**item, "role": role, "source": row["source"]})
        elif normalized(row["cells"][0]) == "mod-06":
            try:
                native, related = native_supply(documents, row, dbt_rows)
            except (DecimalException, ValueError):
                native, related = None, [row["source"]]
            if native is None:
                findings.append(finding("unresolved_native_supply", "pending", target="MOD-06", sources=related))
            else:
                findings.append(calculation_finding(*native))
        else:
            unresolved.add(name)
            findings.append(_error("unresolved_led_entry", row, target=row["cells"][0]))
    for name, entries in collections.items():
        if name not in unresolved and "" not in unresolved:
            findings.append(_replay(name, entries, authority))
    findings.extend(exclusion_conflicts(documents, "G4", [rows[0]["source"]]))
    return layer_result(findings, table, _REASON)
