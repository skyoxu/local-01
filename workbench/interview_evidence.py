"""Find verified design decisions in the creator's selected scope (AD-1, AD-4, ADR-0031)."""

from hashlib import sha256
import json
import re
import unicodedata

from . import pillars_decisions, rule_check_originals
from .gds_sources import select_design_input
from .interview_mechanics import choices as mechanic_choices
from .interview_meaning import add as add_meaning, paragraphs, same_meaning
from .paths import ProjectError
from .pillar_evidence import source_entries
from .pillars import PILLAR_EVIDENCE_CONTRACT, PILLAR_ROLE
from .rule_check_dbt import inspect_dbt
from .rule_check_documents import SourceDocument, inspect_structure
from .rule_check_led import inspect_led
from .rule_check_rt import inspect_rt


_SPINE = {
    "spine-pillar": ("individual_validation",),
    "spine-coverage": ("whole_set_coverage", "additional_pillar"),
    "spine-conflict": ("cross_pillar_conflicts",),
    "spine-fit": ("mechanic_fit",),
}
_SPINE_SOURCE_KINDS = {
    "spine-pillar": {"pillar"}, "spine-coverage": {"premise", "pillar"},
    "spine-conflict": {"pillar"}, "spine-fit": {"pillar", "mechanic"},
}
_SELECTION = {
    "missing_file": ("Which source should supply {target}?", "Independent readers need the referenced material.",
                     "Restore the intended attachment.", "Replace the reference with a current source."),
    "missing_anchor": ("Which passage should {target} reference?", "The GDD currently cannot locate the intended evidence.",
                      "Point to the current design passage.", "Restore the cited section."),
    "multiple_dbt_authorities": ("Which scoped definition governs {target}?", "Conflicting authorities make checks ambiguous.",
                                 "Pick one canonical definition for the cited scope.", "Split the definitions into distinct scopes."),
    "missing_dbt_authority": ("Where should {target} be defined?", "Consumers need a stable value for this scope.",
                               "Record one authority in DBT.", "Separate the consumers into explicitly named scopes first."),
    "dbt_value_conflict": ("Should the cited consumers of {target} use the recorded authority?", "These values currently disagree.",
                           "Use the declared authority consistently.", "Revise the authority first if the consuming value is intended."),
    "dbt_unit_ambiguous": ("Which unit should {target} use in this scope?", "The cited quantities cannot be compared safely.",
                           "Use the authority's unit with an explicit conversion.", "Define separate scoped quantities."),
    "rt_branch_shadowed": ("Should the cited {target} branch handle the overlapping case?", "An earlier branch handles it instead.",
                           "Make the specific case reachable before the overlapping rule.", "Keep the earlier rule and remove the unreachable promise."),
    "unexpected_rt_branch": ("Should {target} produce the declared expected branch?", "The first matching rule produces another result.",
                             "Align the rules with the declared expectation.", "Update the expectation if the matched rule reflects the intended design."),
    "rt_branch_outside_domain": ("Does {target} belong inside the valid input domain?", "The cited branch cannot occur within the declared range.",
                                 "Keep the domain and remove the unrelated branch.", "Expand the documented domain if that case is intended."),
    "rt_no_matching_branch": ("How should {target} handle the cited unmatched state?", "The rule table does not select an outcome.",
                              "Specify a default for the unmatched state.", "Declare the state unavailable explicitly."),
    "missing_rt_expectation": ("Which result should {target} produce?", "Without an expected path the scenario cannot check the design.",
                               "Record the intended result of the documented scenario.", "Replace the scenario with one that has a defined decision."),
    "led_result_mismatch": ("Should {target} use the result of the declared steps?", "The claimed result differs from the computed result.",
                            "Align the claim with the declared steps.", "Revise the steps if the claim represents the intended behavior."),
    "led_step_order": ("What order should the effects on {target} follow?", "The declared order changes the final result.",
                       "Declare a single precedence for the cited effects.", "Separate effects that apply at different times."),
}
_SPINE_QUESTIONS = {
    "spine-pillar": ("Should the cited pillar be made into an observable design constraint?",
                     "The creator needs to know when the design meets this pillar.",
                     "State a player-facing outcome that would demonstrate the pillar.", "Keep the existing wording and add a specific design test."),
    "spine-coverage": ("Should the pillar set explicitly cover the cited commitment?",
                       "This choice affects which design commitments the set protects.",
                       "Assign the cited commitment to a specific pillar.", "Keep its scope separate and document why."),
    "spine-conflict": ("Should the cited pillar tension be intentional within a named scope?",
                       "The two expectations can lead to different player outcomes.",
                       "Keep the tension with a named exception and a player-facing consequence.", "Choose which pillar takes priority."),
    "spine-fit": ("Should the cited mechanic be revised to support the cited pillar?",
                  "The mechanic and pillar imply different player experiences.",
                  "Keep the pillar and adjust the mechanic at the cited decision.", "Keep the mechanic and record the intended exception."),
}
_FAILURES = {"unreadable_file", "unsafe_reference", "attachment_limit", "attachment_too_large", "invalid_reference"}


def _normalized(text):
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _bind(ref, document, source):
    return {
        "name": document.input.name, "source_id": source["id"], "source_revision": source["revision"],
        "document_id": document.identity, "sha256": document.sha256, "line": ref["line"],
        "start": ref["start"], "end": ref["end"], "excerpt": ref["excerpt"],
    }


def _rule_reference(ref, inventory, source):
    return _bind(ref, inventory[ref["source_id"]], source)


def _candidate(topic, code, subject, refs, phrases, *, detail=None, identity_subject=None, contexts=None, reward=None):
    decision, impact, recommended, alternative = phrases
    # Location is retained separately. Titles, line movement and the model recommendation cannot change identity.
    identity = _digest((topic, code, _normalized(subject if identity_subject is None else identity_subject)))
    citations = sorted(_normalized(item["excerpt"]) for item in refs)
    semantics = _digest((identity, citations, detail))
    return add_meaning({"id": semantics, "decision_key": identity, "topic": topic, "code": code, "subject": subject,
                        "decision": decision, "impact": impact, "choices": [recommended, alternative],
                        "sources": refs, "prerequisites": [], **({"reward": reward} if reward else {})},
                       contexts, material=detail)


def _matching_focus(selected, kind, values):
    focus = _normalized(selected.get(kind, ""))
    if not focus:
        return True
    return any(focus == _normalized(value) for value in values)


def _same_rule_scope(selected, finding):
    return _matching_focus(selected, "mechanic", tuple(finding[key] for key in ("route", "scope", "target") if finding.get(key)))


def _rule_gaps(selected, layer):
    return any(finding["status"] in ("pending", "issue") and _same_rule_scope(selected, finding)
               and (finding["code"] not in _SELECTION or not finding.get("sources"))
               for finding in layer["findings"])


def _rule_candidates(selected, layer, inventory, source):
    for finding in layer["findings"]:
        code = finding["code"]
        refs = finding.get("sources", [])
        if finding["status"] not in ("issue", "pending") or code not in _SELECTION or not refs:
            continue
        subject = finding.get("route") or finding.get("scope") or finding.get("target") or "the cited rule"
        target = finding.get("target", subject)
        if not _same_rule_scope(selected, finding):
            continue
        phrases = tuple(text.format(target=target) for text in _SELECTION[code])
        semantic_fields = ("target", "route", "scope", "matched", "coverage", "expected", "actual", "unit",
                           "state", "expected_branch", "path", "action", "fallback", "initial", "computed", "claim",
                           "difference", "steps", "consumer_unit")
        detail = {key: finding[key] for key in semantic_fields if key in finding}
        yield _candidate(selected["kind"], code, f"{subject} / {target}",
                         [_rule_reference(ref, inventory, source) for ref in refs], phrases, detail=detail)


def _exists(connection, table):
    return connection.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (table,)).fetchone()


def _pillar_review(connection, scope, source):
    if not _exists(connection, "executor_parent_result"):
        return None
    for row in connection.execute(
        """SELECT result.payload, task.task_id FROM executor_parent_result AS result
           JOIN executor_task AS task USING (workspace_id, project_id, task_id)
           WHERE workspace_id=? AND project_id=? AND role=? AND status='completed' AND session_id IS NOT NULL
           ORDER BY result.sequence DESC""", (*scope, PILLAR_ROLE),
    ):
        payload = json.loads(row["payload"])
        saved = payload.get("source", {})
        review = payload.get("pillar_review", {})
        if ((saved.get("source_id"), saved.get("revision"), saved.get("sha256"))
                == (source["id"], source["revision"], source["sha256"])
                and review.get("evidence_contract") == PILLAR_EVIDENCE_CONTRACT):
            dispositions = pillars_decisions.history(connection, scope, row["task_id"], payload)
            if dispositions["current_revision"] and dispositions["can_dispose"]:
                return review, {item["finding_id"] for item in dispositions.get("dispositions", [])}
    return None


def _entry_label(document, identity):
    marker = identity.partition(":")[2]
    original = document.lines.get(int(marker)) if marker.isdigit() else None
    if original is None:
        return ""
    label = re.sub(r"^(?:#+|[-+*]|\d+[.)])\s+", "", original[1].strip())
    return re.split(r"[:\uff1a]", label, maxsplit=1)[0].strip("*_ ")


def _entities(document, kind):
    identities = dict.fromkeys(entry.identifier for entry in source_entries(document.input.text.splitlines()).values()
                                if entry.kind == kind)
    return {identity: _entry_label(document, identity) for identity in identities}


def pillar_names(document):
    labels = list(filter(None, _entities(document, "pillar").values()))
    counts = {}
    for label in labels:
        key = _normalized(label)
        counts[key] = counts.get(key, 0) + 1
    return [label for label in labels if counts[_normalized(label)] == 1]


def selected_pillars(connection, scope, source, selection):
    primary, *_ = select_design_input(connection, scope[1], source["revision"], source["id"], scope[0])
    names = pillar_names(SourceDocument(source["id"], primary))
    available = {_normalized(name): name for name in names}
    for selected in selection:
        if "pillar" in selected:
            key = _normalized(selected["pillar"])
            if key not in available:
                raise ProjectError("interview_scope", "Choose one exact, uniquely named pillar from the current GDD.")
            selected["pillar"] = available[key]
    return selection


def _entry_labels(refs, kind, document):
    return {ref["entry_id"]: _entry_label(document, ref["entry_id"]) for ref in refs if ref["evidence_kind"] == kind}


def _exact_scope(selected, field, referenced, available):
    if field not in selected:
        return True
    matches = {identity for identity, title in available.items() if _normalized(title) == _normalized(selected[field])}
    return len(matches) == 1 and set(referenced) == matches


def _pillar_candidates(selected, saved, document, source):
    review, decided = saved
    kind = selected["kind"]
    available_pillars = _entities(document, "pillar")
    available_mechanics = _entities(document, "mechanic")
    for name in _SPINE[kind]:
        for finding in review["aspects"][name]["findings"]:
            refs = finding["sources"]
            if finding["id"] in decided or finding.get("direction") == "supports":
                continue
            if any(ref["evidence_kind"] not in _SPINE_SOURCE_KINDS[kind] for ref in refs):
                continue
            pillars = _entry_labels(refs, "pillar", document)
            mechanics = _entry_labels(refs, "mechanic", document)
            if kind == "spine-pillar" and len(pillars) != 1:
                continue
            if not (_exact_scope(selected, "pillar", pillars, available_pillars)
                    and _exact_scope(selected, "mechanic", mechanics, available_mechanics)):
                continue
            grounded = []
            for ref in refs:
                start, _ = document.lines.get(ref["line"], (None, None))
                text = document.input.text
                if (start is None or ref["start"] < start or text[ref["start"]:ref["end"]] != ref["excerpt"]
                        or ref["sha256"] != document.sha256):
                    grounded = []
                    break
                grounded.append(_bind(ref, document, source))
            if grounded:
                subject = " / ".join(filter(None, [*pillars.values(), *mechanics.values()])) or "the cited design premise"
                phrases = _SPINE_QUESTIONS[kind]
                if kind == "spine-fit":
                    phrases = (f"Should the cited mechanic for {subject} change to support the selected pillar?", *phrases[1:])
                stable_subject = " / ".join(sorted(_normalized(ref["excerpt"]) for ref in refs))
                yield _candidate(selected["kind"], name, subject, grounded, phrases, identity_subject=stable_subject,
                                 contexts=paragraphs(document, refs))


def _overlapping_evidence(left, right):
    return any(first["document_id"] == second["document_id"] and first["line"] == second["line"]
               and max(first["start"], second["start"]) < min(first["end"], second["end"])
               for first in left for second in right)


def collect(connection, scope, project_path, interview, *, freeze=True):
    if "offer" in interview:
        from .guided_grill import material
        from .stage_decisions import questions

        ancestry = []
        text = material(connection, scope, interview, ancestry=ancestry)
        if interview.get("dialogue"):
            from . import grill_dialogue
            return grill_dialogue.collect(connection, scope, project_path, interview, text, ancestry, _candidate)
        if interview["offer"].get("moment") == "mechanic":
            from . import mechanic_grill
            return mechanic_grill.questions(interview, text, _candidate)
        if interview["offer"].get("moment") == "preflight":
            from .paths import ProjectError
            raise ProjectError("interview_source_changed", "Read the current issue before starting a new interview.")
        return questions(interview, text, _candidate, ancestry), {"stage_end": "checked"}
    source = interview["source"]
    inputs = select_design_input(connection, scope[1], source["revision"], source["id"], scope[0])
    g1, documents = inspect_structure(project_path, source["id"], inputs)
    if freeze:
        rule_check_originals.save(connection, scope, source, documents)
    inventory = {item.identity: item for item in documents}
    kinds = {item["kind"] for item in interview["scope"]}
    layers = {"G1": g1}
    if kinds & {"G2", "G4"}:
        layers["G2"] = inspect_dbt(documents)
    if "G3" in kinds:
        layers["G3"] = inspect_rt(documents)
    if "G4" in kinds:
        layers["G4"] = inspect_led(documents, layers["G2"])
    pillar_review = _pillar_review(connection, scope, source) if kinds & _SPINE.keys() else None
    verified = {}
    assessment = {}
    primary = documents[0]
    named_pillars = _entities(primary, "pillar")
    for selected in interview["scope"]:
        kind = selected["kind"]
        candidates = []
        reviewed = False
        if kind in ("G3", "spine-fit"):
            proposals, reviewed = mechanic_choices(connection, scope, source, primary, selected, named_pillars)
            for item in proposals:
                refs = [_rule_reference(ref, inventory, source) for ref in item["refs"]]
                reward = item.get("reward")
                pillar_refs = item["refs"][reward["rule_count"]:] if reward else []
                contexts = paragraphs(primary, pillar_refs) if pillar_refs else None
                candidates.append(_candidate(kind, item["code"], item["subject"], refs, item["phrases"],
                                             detail=item["detail"], identity_subject=item["key"], contexts=contexts, reward=reward))
        if kind in layers:
            report = layers[kind]
            candidates.extend(_rule_candidates(selected, report, inventory, source))
            if any(item["code"] in _FAILURES for item in report["findings"]):
                assessment[kind] = "evidence_failed"
            elif _rule_gaps(selected, report):
                assessment[kind] = "rules_unresolved"
            elif not candidates and not reviewed and report["applicability"] == "unknown":
                assessment[kind] = "evidence_required"
        elif pillar_review is not None:
            candidates.extend(_pillar_candidates(selected, pillar_review, primary, source))
            review, decided = pillar_review
            aspects = [review["aspects"][name] for name in _SPINE[kind]]
            if any(item["outcome"] == "insufficient" for item in aspects):
                assessment[kind] = "evidence_required"
            elif not candidates and not reviewed and any(finding["id"] not in decided and finding.get("direction") != "supports"
                                        for item in aspects for finding in item["findings"]):
                assessment[kind] = "rules_unresolved"
        elif not candidates and not reviewed:
            assessment[kind] = "evidence_required"
        assessment.setdefault(kind, "checked")
        for candidate in candidates:
            verified[candidate["id"]] = candidate
    # One stated cost is a single decision when SPINE supplies the additional relevant pillar citation.
    covered = {item["meaning_id"] for item in verified.values() if item.get("reward") and item["topic"] == "spine-fit"}
    verified = {key: item for key, item in verified.items()
                if not (item.get("reward") and item["topic"] == "G3" and item["meaning_id"] in covered)}
    # Downstream decisions that rely on the same verified excerpt wait for the upstream answer.
    variants = {}
    known = []
    for candidate in verified.values():
        key = candidate["meaning_id"]
        peers = variants.setdefault(key, [])
        if not any(same_meaning(peer, candidate) for peer in peers):
            peers.append(candidate)
            known.append(candidate)
    prior = {"G3": {"G2"}, "G4": {"G2", "G3"}, "spine-fit": {"spine-conflict", "spine-pillar", "spine-coverage"}}
    for candidate in known:
        previous = prior.get(candidate["topic"], ())
        candidate["prerequisites"] = [other["id"] for other in known if other["topic"] in previous
                                      and _overlapping_evidence(candidate["sources"], other["sources"])]
    return known, assessment
