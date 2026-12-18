"""Bound and merge a targeted mechanics revision without rewriting unaffected facts (AD-3, AD-4)."""

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json

from .mechanics_anchors import meaningful_span, merge_spans
from .mechanics_impact import SCOPE_KINDS, has_connected_review, names_quantity
from .paths import ProjectError


@dataclass(frozen=True)
class ReviewInput:
    task_id: str
    basis: dict

    @property
    def fingerprint(self):
        data = json.dumps(self.basis, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        return sha256(data.encode("utf-8")).hexdigest()

    @classmethod
    def select(cls, task_id, current, source_id):
        if (current is None or not current["current_revision"] or current["source"]["source_id"] != source_id):
            raise ProjectError("mechanics_review_mismatch", "Choose a verified extraction in the selected GDD lineage.")
        if not current.get("review_lines"):
            raise ProjectError("mechanics_review_empty", "The selected extraction has no changed source sections to revisit.")
        row = current.get("focused_rule")
        if row and row["line"] not in current["review_lines"]:
            raise ProjectError("mechanics_focus_mismatch", "The focused rule has no changed current row to revisit.")
        keys = ("result_id", "source", "mechanisms", "quantities", "review_lines", "pending_spans",
                "dispositions", "original", "focused_rule")
        return cls(task_id, {key: current.get(key) for key in keys})

    def prompt_data(self):
        original = self.basis["original"]
        previous = {fact["id"]: [ref["excerpt"] for ref in fact["sources"]]
                    for item in (original["mechanisms"] if original else ()) for fact in item["facts"]}
        context = []
        for item in self.basis["mechanisms"]:
            facts = []
            for fact in item["facts"]:
                facts.append({field: fact[field] for field in
                              ("id", "kind", "status", "detail", "quantity_id", "depends_on", "evidence_status")})
                facts[-1]["references"] = [[ref["line"], ref["excerpt"]] for ref in fact["sources"]]
                if fact["evidence_status"] in ("needs_review", "withdrawn"):
                    facts[-1]["prior_excerpts"] = previous.get(fact["id"], [])
                    facts[-1]["surviving_references"] = [[ref["line"], ref["excerpt"]]
                                                        for ref in fact.get("review_sources", ())]
            context.append({"id": item["id"], "title": item["title"], "facts": facts})
        return {"mechanisms": context, "quantities": self.basis["quantities"],
                "pending_spans": self.basis["pending_spans"]}

    @property
    def quantities(self):
        return {item["id"]: item["label"] for item in self.basis["quantities"]}

    @property
    def connected_lines(self):
        facts = [fact for item in self.basis["mechanisms"] for fact in item["facts"]]
        return {line for fact in facts if has_connected_review(fact)
                for line in fact.get("review_origins", ())} | {
            ref["line"] for fact in facts if fact["kind"] in SCOPE_KINDS for ref in fact["sources"]}

    def merge(self, mechanisms, quantities, lines):
        inherited = deepcopy(self.basis["mechanisms"])
        existing = {item["id"]: item for item in inherited}
        positions = {fact["id"]: (item["id"], n) for item in inherited for n, fact in enumerate(item["facts"])}
        for item in inherited:
            for fact in item["facts"]:
                fact.pop("evidence_status", None)
        proposed = {fact["id"]: (mechanism["id"], fact) for mechanism in mechanisms for fact in mechanism["facts"]}
        for identity, (owner, fact) in proposed.items():
            if identity not in positions:
                continue
            previous_owner, n = positions[identity]
            previous = existing[previous_owner]["facts"][n]
            if previous_owner != owner or not previous.get("review_reason"):
                raise ValueError("A targeted revision cannot replace unaffected evidence.")
            if previous["review_reason"] == "creator_discarded":
                raise ValueError("A targeted revision cannot override a creator's discard.")

        inherited_quantities = self.quantities
        withheld = set()
        while True:
            committed = {identity: (owner, fact) for identity, (owner, fact) in proposed.items()
                         if identity not in withheld}
            explicit = _connected_claims(inherited, committed.values(), self.basis.get("pending_spans") or (),
                                         inherited_quantities)
            pending = self._remaining_spans(lines, explicit)
            restricted = _withheld_facts(inherited, committed.values(), positions, pending)
            if not restricted:
                break
            withheld.update(restricted)

        for proposal in mechanisms:
            identity = proposal["id"]
            for fact in proposal["facts"]:
                if fact["id"] in withheld:
                    continue
                target = existing.setdefault(identity, {**proposal, "facts": []})
                earlier = positions.get(fact["id"])
                if earlier is None:
                    target["facts"].append(fact)
                else:
                    target["facts"][earlier[1]] = fact
                    # ADR-0047. Keep the ID and archived title. Only an accepted, cited
                    # replacement can carry a new display name into this revision.
                    if fact["status"] == "explicit" and fact["sources"]:
                        target["title"] = proposal["title"]
        for identity, label in quantities.items():
            if identity in inherited_quantities and inherited_quantities[identity] != label:
                raise ValueError("A targeted revision cannot silently rename an existing quantity identity.")
        needs_review = any(fact.get("review_reason") not in (None, "creator_discarded", "source_rules_removed", "source_anchor_removed")
                           for item in existing.values() for fact in item["facts"])
        return existing, {**inherited_quantities, **quantities}, {
            "review_lines": self.basis["review_lines"] if pending or needs_review or not explicit else [],
            "pending_spans": pending,
            "review_progress": any(fact["status"] == "explicit" and fact["sources"] for _, fact in committed.values()),
            "review_of": {"task_id": self.task_id, "result_id": self.basis["result_id"]},
            "inherited_dispositions": self.basis["dispositions"],
        }

    def _remaining_spans(self, lines, references):
        pending = []
        for number, spans in self.basis.get("pending_spans") or ():
            offset, text, _ = lines[number - 1]
            coverage = references.get(number, ((),))
            rest = [(start, end) for start, end in merge_spans(
                missing for group in coverage for missing in _subtract_spans(spans, group, offset)
            ) if meaningful_span(text, start, end)]
            if rest:
                pending.append((number, rest))
        return pending


def _subtract_spans(spans, coverage, offset):
    covered = merge_spans((start - offset, end - offset) for start, end in coverage)
    for start, end in spans:
        for left, right in covered:
            if left >= end:
                break
            if right <= start:
                continue
            if left > start:
                yield start, left
            start = max(start, right)
        if start < end:
            yield start, end


def _withheld_facts(inherited, offers, positions, pending):
    unaddressed = {number for number, _ in pending}
    blocked = {fact["id"]: fact["quantity_id"] for item in inherited for fact in item["facts"]
               if has_connected_review(fact) and unaddressed
               and (not fact.get("review_origins") or unaddressed.intersection(fact["review_origins"]))}
    quantities = set(blocked.values()) - {None}
    return {fact["id"] for _, fact in offers if fact["id"] in blocked
            or (fact["id"] not in positions and fact["quantity_id"] in quantities and fact["kind"] == "constraint")}


def _connected_claims(inherited, proposals, pending, quantities):
    targets = {}
    established = {}
    pending_lines = {number for number, _ in pending}
    for mechanism in inherited:
        identity = mechanism["id"]
        established[identity] = {fact["quantity_id"] for fact in mechanism["facts"]} - {None}
        for fact in mechanism["facts"]:
            if not has_connected_review(fact):
                continue
            affected = set(fact.get("review_origins", ())) or pending_lines
            for number in affected & pending_lines:
                targets.setdefault(number, set()).add((identity, fact["quantity_id"]))
    coverage = {number: {target: [] for target in choices} for number, choices in targets.items()}
    for identity, fact in proposals:
        if fact["status"] != "explicit":
            continue
        for ref in fact["sources"]:
            number = ref["line"]
            bound = coverage.setdefault(number, {None: []})
            if None not in bound and fact["kind"] not in SCOPE_KINDS:
                continue
            accepted = [group for target, group in bound.items()
                        if _same_scope(target, identity, fact["quantity_id"], ref["excerpt"], established, quantities)]
            if not accepted:
                raise ValueError("Changed scope must cite the affected mechanism and applicable quantity.")
            for group in accepted:
                group.append((ref["start"], ref["end"]))
    return {number: tuple(groups.values()) for number, groups in coverage.items()}


def _same_scope(target, identity, offered, excerpt, established, quantities):
    if target is None:
        return True
    owner, quantity = target
    if quantity is None:
        return identity == owner
    known = established.get(identity, ())
    if offered is not None:
        return offered == quantity and (identity == owner or quantity in known)
    return identity == owner and (len(known) == 1 or names_quantity(excerpt, quantities[quantity]))
