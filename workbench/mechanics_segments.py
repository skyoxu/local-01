"""Bounded, sequential, source-scoped extraction envelopes (ADR-0047)."""
from hashlib import sha256
import json

from . import mechanics as rules, mechanics_blocks, mechanics_fragments, mechanics_patch as patch
from .native import NativeOutcome
from .opencode_prompt import mechanics_budget, schema_suffix
from .paths import ProjectError


def capacity(native=None, configured=None):
    """Conservative UTF-8 byte upper bound for byte-fallback tokenizers, including tool headroom."""
    native = native or {}
    limits = [native, native.get("limit"), native.get("limits"), configured]
    def smallest(keys, default):
        values = [d[k] for d in limits if isinstance(d, dict) for k in keys
                  if type(d.get(k)) is int and d[k] > 0]
        return min(values, default=default)
    window = smallest(("context", "contextWindow", "contextLength", "context_window"), 131072)
    inputs = smallest(("input", "maxInputTokens", "inputTokens"), window)
    outputs = smallest(("output", "maxOutputTokens", "outputTokens"), window)
    reserve = min(outputs, max(4096, window // 4), 65536)
    return max(0, min(rules._MAX_PROMPT_BYTES, min(inputs, window - reserve) - 4096))


def model_probe(work, available):
    def check(model):
        ok = available(model)
        if ok and model["id"] == work.bound_model.get("id") and model.get("providerID") == work.bound_model.get("providerID"):
            work.mechanics_model = model
        return ok
    return check


def validate(source, focus, executor):
    budget = mechanics_budget(executor, rules.MECHANICS_SCHEMA)
    try:
        source.prompt(focus, budget=budget)
    except ProjectError as error:
        if error.code != "mechanics_input_too_large" or source.review or focus:
            raise
        split(source, budget)


def prepare(work, limit):
    """Choose one full request if it fits. Scoped repairs must never silently widen."""
    if not getattr(work, "mechanics", None):
        return
    work.mechanics_limit = limit
    try:
        if len((work.model_prompt + schema_suffix(work.output_schema)).encode()) <= limit:
            return
        raise too_large()
    except ProjectError as error:
        if error.code != "mechanics_input_too_large":
            raise
        if (work.mechanics.review or work.prompt or work.replacement_memory is not None
                or (work.mechanics_feedback or {}).get("patch")):
            raise NativeOutcome("unavailable", error.code) from error
        try:
            budget = limit - len(schema_suffix(rules.MECHANICS_SCHEMA).encode())
            segments = split(work.mechanics, budget, (work.mechanics_feedback or {}).get("errors", []))
        except ProjectError as problem:
            raise NativeOutcome("unavailable", problem.code) from problem
        work.segmented = True
        return segments


def too_large():
    return ProjectError("mechanics_input_too_large", "One extraction unit exceeds 256 KiB or the model budget.")


def split(source, budget, errors=()):
    """Keep absolute line numbers and complete blocks where possible. Never split a quotation line."""
    lines = list(source.lines())
    instruction = (rules._INSTRUCTIONS + " Process only this segment. Cite only the supplied lines using absolute "
                   "line numbers. Use local IDs and local dependencies only. Do not infer cross-segment edges. "
                   "Return null playability. If no rules are present return empty arrays.")
    parents = {}
    instruction += " Parent context is for interpretation only. Never cite it or extract it again."
    def render(number, count, rows):
        data = dict(example=rules._example(), selection=source.metadata, input_scope=dict(
            kind="segment", number=number, count=count), errors=list(errors), lines=rows)
        if rows:
            scopes = parents.get(rows[0][0], ())
            context = [[span.start, lines[span.start-1][1]] for span in scopes if span.start < rows[0][0]]
            if context and len(patch.encode(context).encode()) <= 1536:
                data["parent_context"] = context
        return instruction + "\n" + patch.encode(data)

    space = budget - len(render(32, 32, []).encode()) - 1600
    segments, current, used = [], [], 0
    for block in mechanics_blocks.structure(lines):
        rows = [[n, lines[n-1][1]] for n in block.numbers if lines[n-1][1].strip()]
        for n, _ in rows:
            parents[n] = block.parents
        costs = [len(patch.encode(r).encode()) + 1 for r in rows]
        if current and used + sum(costs) > space:
            segments.append(current)
            current, used = [], 0
        for row, cost in zip(rows, costs):
            if cost > space:
                raise too_large()
            if used + cost > space:
                segments.append(current)
                current, used = [], 0
            current.append(row)
            used += cost
    if current:
        segments.append(current)
    if (not 1 <= len(segments) <= 32 or [i for part in segments for i, _ in part] !=
            [n for n, (_, text, _) in enumerate(lines, 1) if text.strip()]):
        raise too_large()
    prompts = [render(i, len(segments), rows) for i, rows in enumerate(segments, 1)]
    if any(len(p.encode()) > budget for p in prompts):
        raise too_large()
    return prompts


def combine(prompts, replies):
    """Keep namespaces disjoint. Out-of-scope citations remain defective rows for local repair."""
    result = dict(mechanisms=[], quantities=[], playability=None)
    try:
        if not prompts or len(prompts) != len(replies):
            raise NativeOutcome("paused", "outcome_unknown")
        for n, (prompt, text) in enumerate(zip(prompts, replies), 1):
            envelope = json.loads(prompt.split("\n", 1)[1])
            if envelope["input_scope"] != dict(kind="segment", number=n, count=len(prompts)):
                raise ValueError
            owned = {i for i, _ in envelope["lines"]}
            raw = patch._read(text)
            raw.setdefault("playability", None)
            rules._fields(raw, rules.MECHANICS_SCHEMA)
            if raw["playability"] is not None:
                raise ValueError
            for row in patch._rows(raw):
                patch.isolate_shape(row)
            rules._normalize_ids(raw)
            def local(key):
                key = rules._key(key)
                return f"s{n}_" + (key if len(key) <= 59 else sha256(key.encode()).hexdigest()[:48])

            def reference(key):
                # ADR-0047: declarations must be addressable. Keep malformed references
                # invalid for per-fact diagnosis; they cannot name a valid scoped key.
                return local(key) if rules._KEY.fullmatch(key) else key

            for row in patch._rows(raw):
                row["id"] = local(row["id"])
                row["depends_on"] = [reference(i) for i in row["depends_on"]]
                if row["quantity_id"] is not None:
                    row["quantity_id"] = reference(row["quantity_id"])
                refs = row["source_refs"]
                for ref in refs if isinstance(refs, list) else ():
                    if isinstance(ref, dict) and ("ref" in ref or "part" in ref or
                            type(ref.get("line")) is not int or ref["line"] not in owned):
                        ref.clear()
            for key in ("mechanisms", "quantities"):
                for item in raw[key]:
                    item["id"] = local(item["id"])
                    result[key].append(item)
        if not result["mechanisms"]:
            raise ValueError
        return {"text": patch.encode(result)}
    except patch._INVALID as error:
        raise NativeOutcome("invalid_result", "invalid_mechanics_result") from error
