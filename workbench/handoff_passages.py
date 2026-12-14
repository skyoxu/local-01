"""Bind passage returns to exact evidence in the current review (AD-1, AD-5, ADR-0032)."""

from bisect import bisect_right
from collections import Counter, defaultdict, deque
from hashlib import sha256
from itertools import chain, groupby
import json

from . import handoff_evidence, mechanics_revisions, rule_checks
from .execution_intent import _json
from .artifact_lineage import verified_edit_parent
from .gds_sources import _present, _source_id
from .mechanics import MechanicSource
from .mechanics_anchors import _DocumentAnchors
from .paths import ProjectError


_REASON = "A creator returned a source passage used by this evidence."
_AMBIGUOUS = "A returned passage has multiple possible locations. Revise the material to resolve it."


def source_lineage(connection, scope, source, *, legacy_returns=False):
    """Follow only accepted edits of the selected design, including explicit candidate selection."""
    lineage = [source["id"]]
    if not _present(connection, "intake_source"):
        return lineage
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(intake_source)")}
    names = ("edit_source_id", "lineage_version", "edit_manifest")
    fields = [name if name in columns else f"NULL AS {name}" for name in names]
    rows = connection.execute(
        f"""SELECT id, revision, base_revision, {", ".join(fields)} FROM intake_source
            WHERE kind='txt' AND disposition='current' AND revision<=?""", (source["revision"],),
    )
    by_source = {_source_id(scope[1], "intake", row["id"]): row for row in rows}
    while (row := by_source.get(lineage[-1])) is not None:
        try:
            previous = verified_edit_parent(connection, scope, row, legacy_returns=legacy_returns)
        except ProjectError:
            break
        if previous is None or previous["revision"] >= row["revision"]:
            break
        lineage.append(previous["id"])
    return lineage


def review_lineages(connection, scope, source):
    current = source_lineage(connection, scope, source) if source else []
    if current and _present(connection, "handoff_decision"):
        return current, source_lineage(connection, scope, source, legacy_returns=True)
    return current, current


def resolve_passages(report, originals, lineage, returns, receipts):
    # Unmarked databases can contain both kinds of anchors. Match each receipt only once.
    passages = ReviewPassages(report, originals, lineage[-1])
    same_root = lineage[-1] == returns[-1]
    active, ambiguous, resolved = passages.resolve(receipts, allow_own=same_root)
    if not same_root and len(resolved) < len(receipts):
        historical = ReviewPassages(report, originals, returns[-1])
        old = [receipt for receipt in receipts if receipt["item"]["item_id"] not in resolved]
        prior, uncertain, matched = historical.resolve(old)
        active.update(prior)
        ambiguous.update(uncertain)
        if matched and not resolved:
            passages = historical
        resolved.update(matched)
    passages.locate_returns(active)
    return passages, active, ambiguous, resolved


def passage_receipts(connection, scope, lineage):
    if not lineage or not _present(connection, "handoff_decision"):
        return []
    rows = connection.execute(
        """SELECT receipt FROM handoff_decision WHERE sequence IN (
               SELECT max(sequence) FROM handoff_decision WHERE workspace_id=? AND project_id=?
               AND json_extract(receipt, '$.source_id') IN (SELECT value FROM json_each(?))
               AND json_extract(receipt, '$.item.kind')='passage'
               AND json_extract(receipt, '$.decision')='return'
               GROUP BY item_id
           ) ORDER BY sequence DESC""",
        (*scope, _json(lineage)),
    )
    return [json.loads(row["receipt"]) for row in rows]


def _digest(value):
    return sha256(_json(value).encode("utf-8")).hexdigest()


def _facts(combination):
    mechanics = combination["mechanics"]
    for mechanic in mechanics["mechanisms"] if mechanics else ():
        yield from mechanic["facts"]
        yield from mechanic["prerequisites"]


def _key(passage):
    return passage["document_id"], passage["line"]


def _overlap(left, right):
    return left["start"] < right["end"] and right["start"] < left["end"]


def _occurrences(anchors):
    """Identify repeated runs by their neighbors within the same heading context."""
    starts = (number for number, block in anchors.blocks.items()
              if number == block.start and number != anchors.title)

    def key(line):
        return anchors.keys[line][:2]

    runs = [tuple(group) for _, group in groupby(starts, key=key)]
    occurrence = {}
    for index, run in enumerate(runs):
        context, _ = key(run[0])
        previous = key(runs[index - 1][0]) if index else None
        following = key(runs[index + 1][0]) if index + 1 < len(runs) else None
        neighbors = [adjacent[1] if adjacent and context == adjacent[0] else None
                     for adjacent in (previous, following)]
        series = _digest((key(run[0]), neighbors, len(run)))
        occurrence.update((start, (series, ordinal)) for ordinal, start in enumerate(run))
    return occurrence, Counter(occurrence.values())


class ReviewPassages:
    """Index exact citations from the originals already observed in the current transaction."""

    def __init__(self, report, originals, lineage_root):
        self.source = report["source"]
        self.root = lineage_root
        self.documents = {document.identity: document for document in originals}
        self.primary = originals[0]
        source = MechanicSource(self.source["id"], self.source["revision"], self.primary.input)
        self.anchors = _DocumentAnchors(source)
        self.offsets = [offset for offset, _, _ in self.anchors.lines]
        self.occurrences = None
        self.anchor_ids = {}
        self.locations = defaultdict(dict)
        self.groups = defaultdict(set)
        self.items = {}
        layers = report["rule_evidence"]["layers"]
        self.rule_rows = {(ref["source_id"], ref["start"], ref["end"])
                          for layer in layers.values() for row in layer.get("table", {}).get("rows", ())
                          for ref in (row["source"],)}
        refs = ((ref, False) for fact in _facts(report.get("combination", {"mechanics": None}))
                for ref in fact.get("sources", ()))
        rule_refs = ((ref, True) for layer in layers.values()
                     for finding in layer["findings"] for ref in finding["sources"])
        for ref, for_rule in chain(refs, rule_refs):
            passage = self._citation(ref)
            if passage is None:
                continue
            item = self._item(passage)
            identity = item["item_id"]
            self.items[identity] = item
            anchor = passage["anchor_id"]
            self.groups[passage["anchor_group"]].add(anchor)
            locations = self.locations[anchor]
            if for_rule and self._is_row(ref):
                locations[identity] = self._citation(ref, for_rule=True)
            else:
                locations.setdefault(identity, passage)

    def _line(self, document, line):
        if document is not self.primary:
            return document.lines.get(line)
        if 1 <= line <= len(self.anchors.lines):
            return self.anchors.lines[line - 1][:2]
        return None

    def _anchor(self, document, line):
        identity = document.identity, line
        if identity not in self.anchor_ids:
            self.anchor_ids[identity] = self._anchor_ids(document, line)
        return self.anchor_ids[identity]

    def _anchor_ids(self, document, line):
        key = self.anchors.keys.get(line) if document is self.primary else None
        if key is None:
            group = _digest((self.root, document.input.name, document.sha256, line))
            return group, group
        group = _digest((self.root, "$gdd", key))
        if self.anchors.counts[key] == 1:
            return group, group
        if self.occurrences is None:
            self.occurrences = _occurrences(self.anchors)
        occurrences, counts = self.occurrences
        occurrence = occurrences.get(self.anchors.blocks[line].start)
        # An indistinguishable occurrence can be selected in this exact original only.
        locator = occurrence if counts[occurrence] == 1 else (document.identity, line)
        return group, _digest((group, locator))

    def _is_row(self, ref):
        return (ref["source_id"], ref["start"], ref["end"]) in self.rule_rows

    def _citation(self, ref, *, for_rule=False):
        document = self.documents.get(ref["source_id"])
        mechanic = document is None and (ref["source_id"], ref.get("revision")) == (
            self.source["id"], self.source["revision"],
        )
        if mechanic:
            document = self.primary
        if document is None or (ref["name"], ref["sha256"]) != (document.input.name, document.sha256):
            return None
        start, end = ref["start"], ref["end"]
        if not 0 <= start < end <= len(document.input.text) or document.input.text[start:end] != ref["excerpt"]:
            return None
        original_line = ref["line"]
        observed = self._line(document, original_line) if mechanic else document.lines.get(original_line)
        if observed is None or not observed[0] <= start < end <= observed[0] + len(observed[1]):
            return None

        # Rule captures may split Unicode separators inside the extractor's physical line.
        line = bisect_right(self.offsets, start) if document is self.primary else original_line
        offset, _ = self._line(document, line)
        group, anchor = self._anchor(document, line)
        return {"source_id": self.source["id"], "source_revision": self.source["revision"],
                "document_id": document.identity, "name": document.input.name, "sha256": document.sha256,
                "line": line, "column": start - offset + 1, "start": start, "excerpt": ref["excerpt"],
                "end": observed[0] + len(observed[1].rstrip()) if for_rule and self._is_row(ref) else end,
                "anchor_id": anchor, "anchor_group": group}

    @staticmethod
    def _item(passage):
        identity = _digest(("passage", passage["anchor_id"], passage["column"], passage["excerpt"]))
        return {"kind": "passage", "label": f'{passage["name"]}:{passage["line"]}', "item_id": identity,
                "passage": passage}

    def _rebase(self, saved, anchor):
        cited = self.locations.get(anchor)
        if not cited:
            return None
        current = next(iter(cited.values()))
        offset, text = self._line(self.documents[current["document_id"]], current["line"])
        first = saved["column"] - 1
        last = first + len(saved["excerpt"])
        if not 0 <= first < last <= len(text) or text[first:last] != saved["excerpt"]:
            return None
        passage = {**current, "column": saved["column"], "excerpt": saved["excerpt"],
                   "start": offset + first, "end": offset + last}
        return passage if any(_overlap(passage, ref) for ref in cited.values()) else None

    def _own_return(self, saved):
        # A broken parent changes the anchor root, never the receipt for this exact original.
        document = self.documents.get(saved["document_id"])
        if (document is None or saved["source_id"] != self.source["id"]
                or saved["source_revision"] != self.source["revision"]):
            return None
        _, anchor = self._anchor(document, saved["line"])
        current = self._rebase(saved, anchor)
        if current and {**current, "anchor_id": saved["anchor_id"], "anchor_group": saved["anchor_group"]} == saved:
            return saved

    def locate_returns(self, active):
        # A historical or broken-parent anchor replaces the same citation under the displayed root.
        for identity, (passage,) in active.items():
            _, anchor = self._anchor(self.documents[passage["document_id"]], passage["line"])
            if anchor != passage["anchor_id"]:
                local = self._item({**passage, "anchor_id": anchor})["item_id"]
                if local not in active:
                    self.items.pop(local, None)
            self.items[identity] = self._item(passage)

    def resolve(self, receipts, *, allow_own=True):
        active, ambiguous, resolved = {}, {}, {}
        for receipt in receipts:
            item = receipt["item"]
            identity = item["item_id"]
            saved = item["passage"]
            passage = self._rebase(saved, saved["anchor_id"])
            if passage is None and allow_own:
                passage = self._own_return(saved)
            if passage is not None and self._item(passage)["item_id"] == identity:
                active[identity] = [passage]
                resolved[identity] = receipt
                continue
            candidates = [passage for anchor in sorted(self.groups[saved["anchor_group"]])
                          if (passage := self._rebase(saved, anchor)) is not None]
            if candidates:
                ambiguous[identity] = candidates
                resolved[identity] = receipt
        return active, ambiguous, resolved

    def matching(self, passages):
        by_line = defaultdict(list)
        for identity, matches in passages.items():
            for passage in matches:
                by_line[_key(passage)].append((identity, passage))

        def matching(refs, *, for_rule=False):
            return {identity for ref in refs
                    if (citation := self._citation(ref, for_rule=for_rule)) is not None
                    for identity, passage in by_line.get(_key(citation), ()) if _overlap(citation, passage)}

        return matching

    def rule_impact(self, rules, active, ambiguous):
        if not (active or ambiguous):
            return False
        return _apply_rules(rules, self.matching(active), self.matching(ambiguous))

    def impact(self, report, active, ambiguous):
        if active:
            _apply_mechanics(report["combination"], self.matching(active))
        rules = report["rule_evidence"]
        if self.rule_impact(rules, active, ambiguous):
            blockers = report["combination"]["blockers"]
            blockers[:] = [blocker for blocker in blockers if blocker["code"] != "rule_evidence_required"]
            blockers.extend(handoff_evidence._rule_blockers(rules))

def _apply_mechanics(combination, matching):
    facts = {fact["id"]: fact for fact in _facts(combination)}
    dependents = mechanics_revisions.dependent_facts(facts)
    direct = {identity: items for identity, fact in facts.items()
              if (items := matching(fact.get("sources", ())))}

    affected = defaultdict(set)
    pending = deque((identity, item_id) for identity, items in direct.items() for item_id in items)
    while pending:
        identity, item_id = pending.popleft()
        if item_id not in affected[identity]:
            affected[identity].add(item_id)
            pending.extend((child, item_id) for child, _ in dependents(identity))
    if not affected:
        return

    def pending_fact(fact):
        reason = "returned_source_passage" if fact["id"] in direct else "returned_fact_dependency"
        return {**handoff_evidence._pending_fact(fact), "evidence_status": "needs_review", "review_reason": reason,
                "review_sources": fact["sources"], "returned_passage_ids": sorted(affected[fact["id"]])}

    for mechanic in combination["mechanics"]["mechanisms"]:
        selected = mechanic["facts"]
        current = [fact for fact in selected if fact["id"] not in affected]
        impacted = [pending_fact(fact) for fact in selected if fact["id"] in affected]
        identity = mechanic["id"]
        blockers = combination["blockers"]
        if impacted:
            mechanic["facts"] = current
            mechanic["pending_facts"].extend(impacted)
            mechanic["scope"]["citations"] = [ref for fact in current if fact["kind"] == "scope" for ref in fact["sources"]]
            if mechanic["scope"]["kind"] == "documented" and not mechanic["scope"]["citations"]:
                mechanic["scope"]["kind"] = "selected_gdd"
            blockers.extend({"code": "mechanic_fact_pending", "mechanic_id": identity, "fact_id": fact["id"],
                             "status": "needs_review", "reason": _REASON} for fact in impacted)
            if not current:
                blockers.append({"code": "mechanic_evidence_required", "mechanic_id": identity, "reason": _REASON})
            outcomes = [fact["id"] for fact in impacted if fact["kind"] == "result" and fact["status"] == "explicit"]
            if outcomes and not any(fact["kind"] == "result" and fact["status"] == "explicit" for fact in current):
                blockers.append({"code": "mechanic_outcome_required", "mechanic_id": identity,
                                 "fact_ids": outcomes, "reason": _REASON})
        for n, fact in enumerate(mechanic["prerequisites"]):
            if fact["id"] in affected and fact["evidence_status"] == "verified":
                mechanic["prerequisites"][n] = {**fact, **pending_fact(fact), "sources": []}
                blockers.append({"code": "mechanic_prerequisite_pending", "mechanic_id": identity,
                                 "prerequisite_mechanic_id": fact["mechanic_id"], "fact_id": fact["id"],
                                 "status": "needs_review", "reason": _REASON})


def _apply_rules(rules, matching, uncertain):
    layers = {}
    for name, layer in rules["layers"].items():
        findings = []
        affected = set()
        ambiguous = set()
        for finding in layer["findings"]:
            refs = finding["sources"]
            ambiguous.update(uncertain(refs, for_rule=True))
            if items := matching(refs, for_rule=True):
                affected.update(items)
                finding = {**finding, "returned_passage_ids": sorted(items)}
                if finding["status"] in {"pass", "not_applicable"}:
                    finding.update(observed_status=finding["status"], status="stale")
            findings.append(finding)
        if affected or ambiguous:
            layer = {**layer, "findings": findings}
            if affected:
                layer["returned_passage_ids"] = sorted(affected)
            if ambiguous:
                layer["ambiguous_passage_return_ids"] = sorted(ambiguous)
            if layer["status"] in {"pass", "not_applicable"}:
                layer.update(observed_status=layer["status"], observed_reason=layer["reason"], status="stale",
                             applicability="unknown" if layer["applicability"] == "excluded" else layer["applicability"])
            if layer["status"] == "stale":
                layer["reason"] = _AMBIGUOUS if ambiguous else _REASON
        layers[name] = layer
    if layers == rules["layers"]:
        return False
    rules.update(layers=layers, counts=rule_checks._counts(layers, True), next_action="revise_returned_passages")
    return True
