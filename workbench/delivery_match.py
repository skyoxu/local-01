"""Deterministic delivery composition, independent of review authority (AD-6/10/11, ADR-0031/32/35)."""

from . import edition_scope, artifact_mentions, artifact_revisions, delivery_tree, design_drafts, design_portfolio
from . import gds_sources, handoff_actions, handoff_evidence as evidence, handoff_review, project_options
from . import rule_check_lineage, rule_checks, save_evidence
from . import prototype_gate
from .paths import ProjectError


def gap(place, expected, actual, action, **detail):
    return dict(location=place, expected=expected, actual=actual, action=action, **detail)


def _resolve(kind, options, pins, gaps, required, match, *, db=None, scope=None):
    selected = pins.get(kind)
    if selected:
        if selected == options.get(selected["id"]):
            return selected
        missing = delivery_tree.damaged_pair(db, scope, selected) if kind == "ux" else []
        gaps.append(gap(kind, selected["id"], "missing_members" if missing else "selection_changed",
                        "replace_or_clear", files=missing))
        return None
    if not required:
        return None
    if match and len(options) == 1:
        selected, = options.values()
        pins[kind] = selected
        return selected
    if options:
        gaps.append(gap(kind, "one_version", "ambiguous" if len(options) > 1 else "unselected", "select"))
    else:
        gaps.append(gap(kind, "verified_version", "unavailable", "complete_stage"))
    return None


def _rules(db, scope, source, docs, path, material_pins):
    prior = rule_check_lineage.current_record(db, scope, source)
    originals, pending = [], {}
    rules = rule_checks.evidence_view(path, docs, source, prior, current=True, observe_inventory=originals.extend,
                                     material_pins=material_pins, observe_pending=pending.update)
    rules["receipt"] = handoff_review._receipt(prior)
    return rules, originals, pending


def _mechanics(db, scope, source, document, pins, options, gaps, match, view, path, choosing):
    from .delivery_selection import chose_mechanics
    extractions, details, analyses = {}, {}, {}
    for key, result in evidence._mechanics(db, scope, source).items():
        ids = sorted(i["id"] for i in result["mechanisms"])
        projection, analysis = prototype_gate.classify(result, source, document, history=(db, scope))
        analyses[key] = analysis
        issues = list(analysis["issues"])
        if result.get("input_scope", {}).get("kind") not in ("complete_gdd", "revision_sections") or result.get("focused_rule"):
            issues.append({"code": "full_extraction_required"})
        if issues:
            details[key] = issues
            continue
        extractions[key] = result, projection
        options["mechanics"][key] = dict(id=key, task_id=result["task_id"], ids=ids,
                                         digest=save_evidence.digest(projection))
    conflicts = [dict(id=key, codes=sorted({i.get("check", i["code"]) for i in issues}))
                 for key, issues in details.items() if not any(i["code"] == "full_extraction_required" for i in issues)]
    if conflicts and extractions:
        view["conflicts"] = conflicts
    if edition_scope.scoped() and extractions:
        # Verified publications are in sequence order. Manual selections belong to standalone delivery.
        latest = next(reversed(extractions))
        options["mechanics"] = {latest: options["mechanics"][latest]}
    pin = pins.get("mechanics")
    valid = bool(pin and pin == options["mechanics"].get(pin["id"]))
    blocked = bool(pin and any(c["id"] == pin["id"] for c in conflicts))
    explicit = choosing or (valid and chose_mechanics(db, scope, view["root_id"], path.name, pin))
    # ADR-0046. Count only usable whole-document results. A read never changes stored selections.
    if not edition_scope.scoped() and len(extractions) > 1 and not explicit and (not pin or valid or blocked):
        gaps.append(gap("mechanics", "one_version", "conflicting_extractions", "select"))
        return None, None, None
    if len(extractions) == 1 and (not pin or blocked):
        if not match:
            view["match_mechanics"] = True
        elif blocked:
            del pins["mechanics"]
            if pins.get("pillars", {}).get("mechanics") == pin["id"]:
                del pins["pillars"]
    selected = _resolve("mechanics", options["mechanics"], pins, gaps, True, match)
    if selected and not explicit:
        view["mechanics_auto"] = True
    if not selected:
        for key, issues in details.items():
            if not options["mechanics"] or key == pins.get("mechanics", {}).get("id"):
                for issue in issues:
                    gaps.append(gap("mechanics", key, issue["code"], "review_evidence", detail=issue))
        if "pillars" in pins:
            gaps.append(gap("pillars", pins["pillars"]["id"], "mechanics_required", "replace_or_clear"))
        diagnostic = pins.get("mechanics", {}).get("id")
        if options["mechanics"] and any(c["id"] == diagnostic for c in conflicts):
            view["can_reselect_mechanics"] = True
        if not diagnostic and not options["mechanics"] and analyses:
            diagnostic = next(reversed(analyses))
        return None, None, analyses.get(diagnostic)
    extraction, projection = extractions[selected["id"]]
    reports = {}
    # ADR-0045. Refreshes share a mechanics revision. Retain a pinned review;
    # otherwise offer the newest verified publication for that exact revision.
    candidates = evidence._pillars(db, scope, source)
    for key, candidate in reversed(list(candidates.items())):
        binding = candidate["mechanics_revision"]
        if evidence._identity(binding) != evidence._identity(extraction):
            continue
        if reports or ("pillars" in pins and pins["pillars"]["id"] in candidates and pins["pillars"]["id"] != key):
            continue
        report, issues = evidence._selected_pillars(candidate, document.text, extraction)
        if issues:
            for issue in issues:
                gaps.append(gap("gdd", issue["evidence_kind"], issue["code"], "complete_stage"))
            continue
        reports[key] = report
        options["pillars"][key] = dict(id=key, task_id=report["task_id"], mechanics=selected["id"],
                                       digest=save_evidence.digest(report["evaluation"]))
    reviewed = _resolve("pillars", options["pillars"], pins, gaps, True, match or choosing)
    return projection, reports.get(reviewed["id"]) if reviewed else None, analyses[selected["id"]]


def _materials(db, scope, items, root, source, docs, narrative, pins, gaps, match, first_prepare=False):
    portfolio = design_portfolio.bound_evidence(db, scope, evidence._pillar_source(source), docs)
    from .delivery_inheritance import preferred
    initial = first_prepare or (match and not pins)
    fixed, options, pairs, damaged = delivery_tree.graph(db, scope, items, root, portfolio, narrative)
    chosen = _resolve("brief", options["brief"], pins, gaps, True, match)
    for key in damaged:
        if chosen and key != chosen["id"] and delivery_tree.is_brief(db, scope, items, key):
            continue
        gaps.append(gap("source", key, "reuse_unverified", "verify_source"))
    body = portfolio["gdd"]
    required = {"ux": bool(evidence._direction_blockers(body, None)), "narrative": narrative["choice"] == "enabled"}
    if "supporting" in options or "supporting" in pins:
        required["supporting"] = False
        options.setdefault("supporting", {})
    members = dict(fixed)
    if chosen:
        members.update((ref["version_id"], ref) for ref in chosen["files"])
    ux = None
    for kind, needed in required.items():
        allowed = {k: v for k, v in options[kind].items() if chosen and v["brief"] == chosen["id"]}
        if kind == "ux":
            # Only sufficient pairs can be matched. A complete optional pair is still checked on selection.
            allowed = {k: v for k, v in allowed.items() if not evidence._direction_blockers(body, pairs[k])}
        if edition_scope.scoped() and len(allowed) > 1:
            latest = next(reversed(allowed))
            allowed = {latest: allowed[latest]}
        options[kind] = allowed
        if kind == "ux" and chosen and needed and not allowed and not pins.get("ux"):
            damaged_pairs = list(delivery_tree.incomplete_pairs(db, scope, root, chosen))
            if damaged_pairs:
                gaps.extend(gap("ux", group, "missing_members", "prepare_ux", files=missing)
                            for group, missing in damaged_pairs)
                continue
        # Include one complete same-branch pair on first preparation only. Never undo a later opt-out.
        inherited = any("inheritance" in op for op in allowed.values())
        if inherited and match and not pins.get(kind) and (initial or needed):
            previous = preferred(db, scope, kind, allowed, items, root)
            if previous:
                pins[kind] = previous
        include = needed or (initial and match and inherited) or (first_prepare and kind == "ux" and len(allowed) == 1)
        current = _resolve(kind, allowed, pins, gaps, include, match, db=db, scope=scope)
        if current:
            members.update((ref["version_id"], ref) for ref in current["files"])
            if kind == "ux":
                ux = pairs[current["id"]]
    for issue in evidence._direction_blockers(body, ux):
        gaps.append(gap("ux", issue["code"], "insufficient_direction", "complete_stage"))
    files = dict(members)
    for group in options.values():
        for option in group.values():
            files.update((ref["version_id"], ref) for ref in option["files"])
    return files, members, options, {"gdd": body, "ux": ux}


def _decisions(db, scope, source, rules, originals, pending, direction, mechanics, pillars):
    ux = direction["ux"]
    selection = dict(mechanic_ids=sorted(i["id"] for i in (mechanics or {}).get("mechanisms", [])),
                     mechanics_result_id=(mechanics or {}).get("result_id"), pillar_result_id=(pillars or {}).get("result_id"),
                     ux_result_id=(ux or {}).get("result_id"))
    combination = dict(selection=selection, direction=direction, mechanics=mechanics, pillars=pillars, blockers=[])
    report = dict(source=source, rule_evidence=rules, combination=combination,
                  documents=[handoff_review._document(doc, primary=not n) for n, doc in enumerate(originals)])
    handoff_actions.apply_decisions(db, scope, report, originals, pending)
    return report


def pending_stage(db, scope, items, root, narrative, current, diagnostics=None, path=None):
    """Read progress for one exact branch, without running checks or issuing a preflight receipt."""
    identity = artifact_mentions._design(scope, root)
    if (identity, root["base_revision"]) not in current:
        return "historical"
    docs, source = rule_checks.load_source(db, scope, dict(source_id=identity, source_revision=root["base_revision"]))
    if not design_drafts.brief_lineage(db, scope, items, root):
        return "brief"
    if len(design_drafts.evidence(docs[0].text)) != 3:
        return "draft"
    results = [r for r in evidence._mechanics(db, scope, source).values() if not r.get("focused_rule")
               and r.get("input_scope", {}).get("kind") in ("complete_gdd", "revision_sections")]
    if not results:
        return "mechanics"
    if diagnostics is not None:
        rules, _, _ = _rules(db, scope, source, docs, path, None)
        reports = [prototype_gate.classify(r, source, docs[0], history=(db, scope))[1]
                   for r in reversed(results)]
        analysis = next((a for a in reports if not a["issues"]), reports[0])
        gate = prototype_gate.describe(rules["layers"], rules["receipt"], analysis)
        gate["usable_extractions"] = sum(not a["issues"] for a in reports)
        if not edition_scope.scoped() and gate["state"] in ("ready", "warning") and gate["usable_extractions"] > 1:
            gate["state"] = "choice"
        diagnostics[root["version_id"]] = {**gate, "source_id": identity}
        diagnostics[root["version_id"]].pop("analysis")
    portfolio = design_portfolio.bound_evidence(db, scope, evidence._pillar_source(source), docs)
    _, choices, _, _ = delivery_tree.graph(db, scope, items, root, portfolio, narrative)
    briefs = set(choices["brief"])
    if not briefs:
        return "brief"
    if narrative["choice"] == "enabled":
        briefs.intersection_update(o["brief"] for o in choices["narrative"].values())
        if not briefs:
            return "narrative"
    # AD-11, ADR-0031/35. A verified pair completes authoring. Its evidence is checked by
    # _materials when opening this branch, and remains mandatory before comparison or H1.
    if evidence._direction_blockers(portfolio["gdd"], None) and not any(
            option["brief"] in briefs for option in choices["ux"].values()):
        return "direction"
    return None


def stage_map(db, scope, project, only=None, *, diagnostics=None, path=None):
    items, _ = artifact_revisions.history(db, scope, project)
    roots = delivery_tree.roots(scope, items)
    current = {(i["id"], i["revision"]) for i in gds_sources.current_design_inputs(db, scope[1], scope[0])}
    narrative = project_options.choices(db, project, scope)["choices"]["narrative"]
    from .gdd_editions import archived
    hidden = archived(items) if only is None else set()
    result = {}
    for key, root in roots.items():
        if key in hidden:
            continue
        if only is not None and key != only:
            continue
        try:
            result[key] = pending_stage(db, scope, items, root, narrative, current, diagnostics, path)
        except ProjectError:
            result[key] = "unverified"
    return result


def evaluate(db, scope, project, path, root_id, saved, *, match=False, material_pins=None, choosing=False,
             first_prepare=False):
    """Reconstruct the exact combination inside the caller's observation or write transaction."""
    items, _ = artifact_revisions.history(db, scope, project)
    roots = delivery_tree.roots(scope, items)
    from .gdd_editions import archived
    if edition_scope.scoped():
        if edition_scope.current(db, scope, items=items)["gdd"] != root_id:
            raise ProjectError("delivery_changed", "Reopen the active GDD in this conversation.")
        roots = {root_id: roots[root_id]} if root_id in roots else {}
    hidden = archived(items) if not root_id else set()
    pins = {} if edition_scope.scoped() else dict(saved)
    view = dict(root_id=root_id, pins=pins, eligible=False, files=[], members=[], options={}, gaps=[],
                roots=[] if root_id else [delivery_tree.member(i) for k, i in roots.items() if k not in hidden])
    gaps = view["gaps"]
    if root_id not in roots:
        gaps.append(gap("gdd", root_id or "saved_version", "root_changed" if root_id else "unselected", "choose_root"))
        return view, None
    root = roots[root_id]
    view["root"] = delivery_tree.member(root)
    identity = artifact_mentions._design(scope, root)
    ref = dict(source_id=identity, source_revision=root["base_revision"])
    docs, source = rule_checks.load_source(db, scope, ref)
    view["source"] = source
    current = any(i["id"] == identity and i["revision"] == root["base_revision"]
                  for i in gds_sources.current_design_inputs(db, scope[1], scope[0]))
    if not current:
        gaps.append(gap("gdd", root_id, "historical", "choose_root"))
    body = design_drafts.evidence(docs[0].text)
    for field in sorted({"loop", "mechanics", "experience"} - body.keys()):
        gaps.append(gap("gdd", field, "incomplete", "complete_stage"))
    narrative = project_options.choices(db, project, scope)["choices"]["narrative"]
    files, members, options, direction = _materials(
        db, scope, items, root, source, docs, narrative, pins, gaps, match, first_prepare)
    view.update(files=list(files.values()), members=list(members.values()), narrative=narrative,
                direction={key: not any(b["code"] == key + "_evidence_required" for b in
                                      evidence._direction_blockers(direction["gdd"], direction["ux"]))
                           for key in ("visual", "interaction")})
    options.update(mechanics={}, pillars={})
    if not current:
        view["options"] = {k: list(v.values()) for k, v in options.items()}
        return view, None
    rules, originals, pending = _rules(db, scope, source, docs, path, material_pins)
    mechanics, pillars, analysis = _mechanics(
        db, scope, source, docs[0], pins, options, gaps, match, view, path, choosing)
    report = _decisions(db, scope, source, rules, originals, pending, direction, mechanics, pillars)
    view["prototype"] = prototype_gate.describe(rules["layers"], rules["receipt"], analysis)
    if (any(g["actual"] == "conflicting_extractions" for g in gaps)
            and not {"waiting", "pending", "issue"}.intersection(view["prototype"]["layers"].values())):
        view["prototype"]["state"] = "choice"
    for issue in evidence._rule_blockers(rules):
        if rules["receipt"] and prototype_gate.caution(issue["layer"], rules["layers"][issue["layer"]]):
            continue
        findings = [f for f in rules["layers"][issue["layer"]]["findings"]
                    if f["status"] not in ("pass", "not_applicable")
                    and not prototype_gate.numeric(issue["layer"], f)]
        gaps.append(gap(issue["layer"], "applicable_pass_or_exclusion", issue["status"], "review_evidence",
                        detail=issue, findings=findings))
    for issue in report["combination"]["blockers"]:
        gaps.append(gap("decision", issue.get("item_id"), issue["code"], "review_evidence", detail=issue))
    view.update(options={k: list(v.values()) for k, v in options.items()}, eligible=not gaps,
                layers={k: v["status"] for k, v in rules["layers"].items()})
    if gaps:
        if all(g["location"] == "decision" for g in gaps):
            view["blocked_decisions"] = report["decisions"]
        return view, None
    # Show upstream originals for signing without adding them to the editable catalog.
    view["members"].extend(delivery_tree.provenance(db, scope, items, root))
    # Deliberately omit project head, timestamps of unrelated work and unselected alternatives.
    binding = dict(scope=scope, root=root_id, source=source, pins=pins, narrative=narrative,
                   members=sorted(view["members"], key=lambda ref: ref["version_id"]),
                   layers=rules["layers"], receipt=rules["receipt"], decisions=report["decisions"],
                   contracts={k: save_evidence.rules(k) for k in ("layers", "mechanics", "pillars")})
    if mechanics and save_evidence.compatible_mechanics(mechanics.get("rule_hash")):
        binding["contracts"]["mechanics"] = mechanics["rule_hash"]
    binding["prototype"] = view["prototype"]
    combination = save_evidence.digest(binding)
    if "ux" not in pins and len(options["ux"]) > 1 and all("inheritance" in op for op in options["ux"].values()):
        # An existing H1 remains readable even if more candidates are discoverable after an upgrade.
        from .delivery_frozen import existing
        if not existing(db, scope, combination):
            gaps.append(gap("ux", "one_version", "ambiguous", "select"))
            view["eligible"] = False
            return view, None
    view["combination_id"] = combination
    return view, dict(binding=binding, report=report, originals=originals)


def require_eligible(result):
    view, composition = result
    if not view["eligible"] or composition is None:
        raise ProjectError("delivery_incomplete", "Check the current delivery tree and its missing evidence.")
    return composition
