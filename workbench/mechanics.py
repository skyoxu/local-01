"""Extract cited mechanics from one immutable GDD (AD-1, AD-4, E03.1, ADR-0032)."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
import re

from .design_projection import _object, _result_id
from . import mechanics_blocks
from .mechanics_fragments import Citations, GUIDE, encode_prompt
from .gds_sources import DesignInput
from .mechanics_prompt import _example, _INSTRUCTIONS
from .mechanics_feedback import feedback_edges
from .mechanics_evidence import focus_selection, quantity_warnings, verify_distinct_claims, verify_row
from .mechanics_anchors import share_line_context
from .mechanics_recheck import ReviewInput
from .native import NativeOutcome
from .paths import ProjectError


from . import playable_model  # ADR-0046

MECHANICS_COMMAND = "local01-extract-mechanics"
MECHANICS_ROUTE = "/api/projects/execution/extract-mechanics"
MECHANICS_ROLE = MECHANICS_COMMAND
_MAX_PROMPT_BYTES = 256 * 1024
_MAX_RESULT_BYTES = 192 * 1024
_SOURCE_ID = re.compile(r"[a-f0-9]{64}")
_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_NEWLINE = re.compile(r"\r\n|\r|\n")
# Single Han numeral glyphs also occur in ordinary words. Require a measure or a value context.
_HAN_NUMBER = r"[零〇一二两兩三四五六七八九十百千万萬亿億兆壹贰貳叁參肆伍陆陸柒捌玖拾佰仟半]"
_AMOUNT = re.compile(
    rf"\d|{_HAN_NUMBER}{{2,}}|{_HAN_NUMBER}\s*(?:毫秒|分钟|小时|回合|游戏日|金币|生命|伤害|"
    r"[秒分时天周月年次轮局场关级层格帧点倍成折件个枚块张条只把颗人名队组套份桶箱发滴米码吨克度%％])"
    rf"|(?<![上下]){_HAN_NUMBER}\s*步"
    rf"|(?:^|[为是到至达约限值加减第=：:<>≤≥])\s*{_HAN_NUMBER}(?=$|[\s，。、；？！])"
)
_KINDS = ("trigger", "condition", "result", "constraint", "feedback", "scope", "exception", "pillar", "core_loop")
_STATES = ("explicit", "inferred", "open")
_STRING = {"type": "string"}
_NULLABLE_STRING = {"type": ["string", "null"]}


def _schema(fields):
    return {"type": "object", "required": list(fields), "additionalProperties": False, "properties": fields}


def _array(items):
    return {"type": "array", "items": items}


def _enum(values):
    return {"type": "string", "enum": list(values)}


_REFERENCE_SCHEMA = {"anyOf": [
    _schema({"source_id": _STRING, "line": {"type": "integer"}, "quote": _STRING}),
    _schema({"line": {"type": "integer"}, "ref": _STRING}),
    _schema({"line": {"type": "integer"}, "ref": _STRING, "part": {"type": "integer"}}),
]}
_FACT_SCHEMA = _schema({
    "id": _STRING, "kind": _enum(_KINDS), "status": _enum(_STATES), "detail": _NULLABLE_STRING,
    "quantity_id": _NULLABLE_STRING, "depends_on": _array(_STRING), "source_refs": _array(_REFERENCE_SCHEMA),
})
_MECHANISM_SCHEMA = _schema({"id": _STRING, "title": _STRING, "facts": _array(_FACT_SCHEMA)})
_QUANTITY_SCHEMA = _schema({"id": _STRING, "label": _STRING})
MECHANICS_SCHEMA = _schema({"mechanisms": _array(_MECHANISM_SCHEMA), "quantities": _array(_QUANTITY_SCHEMA),
                            "playability": playable_model.SCHEMA})


@dataclass(frozen=True)
class MechanicSource:
    source_id: str
    revision: int
    document: DesignInput
    review: ReviewInput | None = None

    @property
    def metadata(self):
        return {"source_id": self.source_id, "revision": self.revision, "name": self.document.name,
                "kind": "design_file", "sha256": self.document.sha256, "offset_unit": "unicode_code_point"}

    def lines(self):
        text = self.document.text
        start = 0
        paragraph = 0
        in_paragraph = False
        for end, after in [*((match.start(), match.end()) for match in _NEWLINE.finditer(text)),
                           (len(text), len(text))]:
            line = text[start:end]
            if line.strip() and not in_paragraph:
                paragraph += 1
            in_paragraph = bool(line.strip())
            yield start, line, paragraph if in_paragraph else None
            start = after

    def prompt(self, focus, *, reserve=0, budget=_MAX_PROMPT_BYTES):
        lines = list(self.lines())
        scope, included = self.input_scope(lines, focus)
        data = {"example": _example(), "selection": self.metadata, "focus": focus or None, "input_scope": scope,
                "lines": [[n, lines[n - 1][1]] for n in included if lines[n - 1][1].strip()]}
        if self.review:
            data["prior"] = self.review.prompt_data()
        limit = budget - reserve
        # ADR-0047: charge the complete source and repair context before optional indexes.
        original = _INSTRUCTIONS + playable_model.PROMPT + "\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        prompt = original
        if len(original.encode()) <= limit:
            plan = mechanics_blocks.batch_plan(lines, included)
            instructions = _INSTRUCTIONS + GUIDE + mechanics_blocks.GUIDE + playable_model.PROMPT
            rich = encode_prompt(self, instructions, {**data, **plan}, limit)
            if len(rich.encode()) <= limit:
                return rich
            compact = {**data, "line_batches": mechanics_blocks.line_batches(plan)}
            guide = (" line_batches are [first line,last line,left context range,right context range]. "
                     "Review the supplied primary lines once in one result. Never extract extra copies from context.")
            text = _INSTRUCTIONS + guide + playable_model.PROMPT + "\n" + json.dumps(
                compact,ensure_ascii=False,separators=(",",":"))
            if len(text.encode()) <= limit:
                return text
        if len(prompt.encode("utf-8")) > budget:
            raise ProjectError("mechanics_input_too_large", "The complete extraction request exceeds 256 KiB or the current model budget.")
        return prompt

    def input_scope(self, lines, focus):
        if self.review is not None:
            row = self.review.basis["focused_rule"]
            if row:
                _, (_, context, _) = focus_selection(lines, f'{row["row_id"]}@{row["line"]}')
                return {"kind": "revision_sections", "focused_row": row}, sorted(set(context) | set(self.review.basis["review_lines"]))
            return {"kind": "revision_sections"}, self.review.basis["review_lines"]
        return _input_scope(lines, focus)

    def project(self, task, native_text, focus=""):
        try:
            return self._project(task, native_text, focus)
        except (KeyError, TypeError, ValueError, UnicodeError, RecursionError) as error:
            raise NativeOutcome("invalid_result", "invalid_mechanics_result") from error

    def _project(self, task, native_text, focus):
        if not isinstance(native_text, str) or len(native_text.encode("utf-8")) > _MAX_RESULT_BYTES:
            raise ValueError("Invalid mechanics result size.")
        raw = json.loads(native_text, object_pairs_hook=_object)
        if isinstance(raw, dict):
            raw.setdefault("playability", None)  # Preserve existing extraction receipts.
        _fields(raw, MECHANICS_SCHEMA)
        _normalize_ids(raw)
        quantities = {}
        for item in _items(raw["quantities"], 128):
            _fields(item, _QUANTITY_SCHEMA)
            _insert(quantities, item["id"], _label(item["label"]))
        lines = list(self.lines())
        scope, included = self.input_scope(lines, focus)
        citations = Citations(self, lines, set(included))
        mechanisms = {}
        facts = {}
        known_quantities = {**self.review.quantities, **quantities} if self.review else quantities
        review_metadata = {}
        used_quantities = set()
        for item in _items(raw["mechanisms"], 64):
            _fields(item, _MECHANISM_SCHEMA)
            projected = []
            for raw_fact in _items(item["facts"], 128, minimum=1):
                fact = self._fact(raw_fact, lines, citations, known_quantities)
                _insert(facts, fact["id"], fact)
                if fact["quantity_id"] is not None:
                    used_quantities.add(fact["quantity_id"])
                projected.append(fact)
            if not self.review and not any(fact["status"] == "explicit" for fact in projected):
                raise ValueError("A mechanism needs original evidence.")
            _insert(mechanisms, item["id"], {"id": item["id"], "title": _label(item["title"]), "facts": projected})
        if len(facts) > 512 or not quantities.keys() <= used_quantities <= known_quantities.keys():
            raise ValueError("Invalid total fact count or unused quantity.")
        if scope["kind"] == "table_row" and list(mechanisms) != [scope["row_id"]]:
            raise ValueError("The selected rule row must retain its ID.")
        if scope["kind"] == "table_row":
            _, (_, _, roles) = focus_selection(lines, focus)
            verify_row(facts.values(), lines, scope["line"], roles, scope["row_id"])
        new_quantities = quantities.keys() - (self.review.quantities.keys() if self.review else set())
        if not new_quantities <= {fact["quantity_id"] for fact in facts.values() if fact["status"] == "explicit"}:
            raise ValueError("A quantity needs original evidence.")
        if self.review is not None:
            mechanisms, quantities, review_metadata = self.review.merge(mechanisms.values(), quantities, lines)
            facts = {fact["id"]: fact for item in mechanisms.values() for fact in item["facts"]}
            if len(mechanisms) > 64 or len(facts) > 512 or len(quantities) > 128:
                raise ValueError("The merged mechanics result exceeds its record bounds.")
            if row := scope.get("focused_row"):
                if list(mechanisms) != [row["row_id"]]:
                    raise ValueError("The revised focused rule must retain its row identity.")
                _, (_, _, roles) = focus_selection(lines, f'{row["row_id"]}@{row["line"]}')
                verify_row(facts.values(), lines, row["line"], roles, row["row_id"],
                           scope_lines=self.review.connected_lines, complete=not review_metadata["review_lines"])
        _verify_dependencies(facts)
        verify_distinct_claims(mechanisms.values(), lines, labels=quantities)
        warnings = quantity_warnings(facts.values(), lines)
        bound_row = scope.get("focused_row") or (
            {"row_id": scope["row_id"], "line": scope["line"]} if scope["kind"] == "table_row" else None
        )
        return {"result_id": _result_id(task), "base_revision": task["base_revision"], "record_count": len(facts),
                "records": [], "source_contract": 1, "source": self.metadata, "input_scope": scope, "focused_rule": bound_row,
                **({"playability": raw["playability"]} if raw["playability"] and scope["kind"]=="complete_gdd"
                   and playable_model.inspect(raw["playability"], {k for k,v in facts.items() if v["status"]=="explicit"})
                   ["scope"] != "unavailable" else {}),
                **({"quantity_warnings": warnings} if warnings else {}),
                "mechanisms": list(mechanisms.values()),
                "line_context": share_line_context(mechanisms.values(), lines=lines,
                                                   pending=review_metadata.get("pending_spans", ())),
                "quantities": [{"id": key, "label": value} for key, value in quantities.items()], **review_metadata}

    @staticmethod
    def _fact(raw, lines, citations, quantities):
        _fields(raw, _FACT_SCHEMA)
        status = raw["status"]
        if raw["kind"] not in _KINDS or status not in _STATES:
            raise ValueError("Invalid mechanics fact classification.")
        detail = raw["detail"]
        if status == "explicit":
            if detail is not None and not isinstance(detail, str):
                raise ValueError("Invalid explicit detail type.")
            detail = None  # ADR-0047: only verified excerpts may reach a consumer.
        else:
            detail = _label(detail, maximum=360)
            if status == "open" and (not detail.rstrip().endswith(("?", "？", "؟"))
                                     or not any(char.isalnum() for char in detail)):
                raise ValueError("Open mechanics details must be questions.")
        quantity = raw["quantity_id"]
        if quantity is not None and quantity not in quantities:
            raise ValueError("Unknown quantity.")
        refs = [citations.resolve(ref) for ref in _items(raw["source_refs"], 5, minimum=int(status != "open"))]
        if status in ("inferred", "open"):
            # A matching digit alone proves neither the unit nor what the number measures.
            claim = detail.strip().rstrip("。？！?!.")
            if _AMOUNT.search(claim) and not any(
                    claim == ref["excerpt"].strip().rstrip("。？！?!.") for ref in refs):
                status, detail = "open", "原稿尚未给出可核实的数值，应采用什么规则？"
        if len({(ref["start"], ref["end"]) for ref in refs}) != len(refs):
            raise ValueError("Repeated source quotation.")
        for ref in refs:
            _, line_text, paragraph = lines[ref["line"] - 1]
            ref.update(revision=citations.source.revision, line_text=line_text,
                       paragraph=paragraph, offset_unit="unicode_code_point")
        depends_on = [_key(item) for item in _items(raw["depends_on"], 24)]
        if len(set(depends_on)) != len(depends_on):
            raise ValueError("Repeated mechanics dependency.")
        return {"id": raw["id"], "kind": raw["kind"], "status": status, "detail": detail, "depends_on": depends_on,
                "quantity_id": quantity, "sources": refs}


def _input_scope(lines, focus):
    selected = focus_selection(lines, focus) if focus else None
    if selected is not None:
        row_id, (number, context, _) = selected
        return {"kind": "table_row", "row_id": row_id, "line": number}, context
    return {"kind": "complete_gdd"}, range(1, len(lines) + 1)


def parse_selection(source_id, focus):
    if not isinstance(source_id, str) or not _SOURCE_ID.fullmatch(source_id):
        raise ProjectError("mechanics_source_mismatch", "Select a GDD source from the open project.")
    if (not isinstance(focus, str) or len(focus) > 120 or any(ord(char) < 32 for char in focus)
            or any(0xD800 <= ord(char) <= 0xDFFF for char in focus)):
        raise ProjectError("invalid_mechanics_focus", "Use a single rule row ID or a topic up to 120 characters.")
    return source_id, focus.strip()


def _fields(value, schema):
    if not isinstance(value, dict) or value.keys() != schema["properties"].keys():
        raise ValueError("Invalid mechanics result fields.")


def _items(value, maximum, *, minimum=0):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError("Invalid mechanics result item count.")
    return value


def _normalize_ids(raw):
    """Translate declared Chinese identifiers and their exact links, never source text or labels."""
    groups = _items(raw["mechanisms"], 64)
    facts = []
    for group in groups:
        _fields(group, _MECHANISM_SCHEMA)
        facts.extend(_items(group["facts"], 128, minimum=1))
    for fact in facts:
        _fields(fact, _FACT_SCHEMA)
    if len(facts) > 512:
        raise ValueError("Too many facts.")

    def translate(rows, prefix):
        aliases = {}
        for row in rows:
            key = row["id"]
            if (isinstance(key, str) and not _KEY.fullmatch(key)
                    and re.fullmatch(r"[A-Za-z0-9_.\-一-鿿]{1,64}", key) and re.search("[一-鿿]", key)):
                aliases[key] = prefix + sha256(key.encode("utf-8")).hexdigest()[:32]
                row["id"] = aliases[key]
        reserved = set(aliases.values())

        def reference(value):
            if value in reserved:
                raise ValueError("Alias is not a declared ID.")
            return aliases.get(value, value)
        return reference

    quantities = _items(raw["quantities"], 128)
    for row in quantities:
        _fields(row, _QUANTITY_SCHEMA)
    quantity = translate(quantities, "qty_")
    translate(groups, "mechanism_")
    link = translate(facts, "fact_")
    for fact in facts:
        fact["quantity_id"] = quantity(fact["quantity_id"])
        fact["depends_on"] = [link(i) for i in _items(fact["depends_on"], 24)]
    model = raw["playability"]
    if isinstance(model, dict) and "initial_fact" in model:
        model["initial_fact"] = link(model["initial_fact"])
        for item in [*model.get("targets", []), *model.get("exits", [])]:
            if isinstance(item, dict) and "fact" in item:
                item["fact"] = link(item["fact"])
        for step in model.get("steps", []):
            if isinstance(step, dict) and isinstance(step.get("facts"), list):
                step["facts"] = [link(i) for i in step["facts"]]


def _key(value):
    if not isinstance(value, str) or not _KEY.fullmatch(value):
        raise ValueError("Invalid mechanics ID.")
    return value


def _insert(mapping, key, value):
    if _key(key) in mapping:
        raise ValueError("Repeated mechanics ID.")
    mapping[key] = value


def _label(value, *, maximum=120):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError("Invalid mechanics label.")
    if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ValueError("Invalid mechanics label characters.")
    return value


def _verify_dependencies(facts, report=None):
    feedback = feedback_edges(facts)
    resolved = set()
    active = {}

    def visit(identity):
        if identity in active:
            cycle = list(active)[active[identity]:]
            if report is not None:
                report(cycle, "Circular mechanics dependency: separate next-turn events from prerequisites.")
                return
            error = ValueError("Circular mechanics dependency: " + " -> ".join([*cycle, identity]))
            error.evidence = [{"id": key, "kind": facts[key]["kind"], "depends_on": facts[key]["depends_on"],
                               "lines": [s["line"] for s in facts[key]["sources"]]} for key in cycle[:32]]
            raise error
        if identity in resolved:
            return
        active[identity] = len(active)
        for dependency in facts[identity]["depends_on"]:
            if (identity, dependency) not in feedback:
                visit(dependency)
        del active[identity]
        resolved.add(identity)

    for identity in facts:
        visit(identity)
