"""ADR-0046. One read-only decision for the inspector, delivery picker and signed package."""
from . import playable_model

# Only completed, scoped observations can remain as hypotheses.
_SOFT = {"dbt_unit_ambiguous", "ambiguous_dbt_scope", "unresolved_dbt_entry",
         "rt_fallback_not_verified", "rt_branches_not_verified", "missing_rt_expectation",
         "unresolved_rt_initial_state", "unresolved_rt_entry", "unresolved_led_input_or_operation",
         "unresolved_led_entry", "unresolved_native_supply"}


_NUMERIC = {"G2": "dbt_value_conflict", "G4": "led_result_mismatch"}


def numeric(key, finding):
    return (key in _NUMERIC and finding.get("code")==_NUMERIC[key] and finding["status"]=="issue"
            and bool(finding.get("sources")))


def caution(key, layer):
    rows = layer.get("findings", [])
    if (key not in ("G2","G3","G4") or layer.get("applicability") != "applicable"
            or layer.get("status") not in ("pending","issue")):
        return False
    return (any(f["status"] == layer["status"] for f in rows) and all(
        f["status"] == "pass" or numeric(key, f) or
        (f["status"] == "pending" and f["code"] in _SOFT and f.get("sources")) for f in rows))


def numeric_only(key, layer):
    return layer["status"]=="issue" and caution(key, layer) and all(
        f["status"]=="pass" or numeric(key, f) for f in layer["findings"])


def _model(result, source, history):
    """Only read the repair plan of this published full-document job, never a nearby attempt."""
    origin = result["origin_source"]
    if origin["sha256"] != source["sha256"]:
        return None, False
    if result.get("playability") or not history:
        return result.get("playability"), False
    if (result.get("input_scope", {}).get("kind") != "complete_gdd" or result.get("focused_rule")
            or (origin["source_id"], origin["revision"]) != (source["id"], source["revision"])):
        return None, False
    from . import mechanics, mechanics_correction
    db, scope = history
    try:
        plan = mechanics_correction.previous(db, scope, result["task_id"])["patch"]
        if plan["source"] != origin or not plan["issues"]:
            return None, False
        # The fact patch cannot write the model. Re-apply the original ID mapping, then
        # inspect against the *current* verified facts. Never expose the rejected payload.
        raw = plan["base"]
        if not isinstance(raw["playability"], dict):
            return None, False
        mechanics._normalize_ids(raw)
        return dict(raw["playability"], complete=False), True
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return None, False


def classify(result, source, doc, *, explain=False, history=None, witnesses=None):
    from .handoff_evidence import _selected_mechanics

    ids = [m["id"] for m in result["mechanisms"]]
    projection, issues = _selected_mechanics(result, sorted(ids), source, doc)
    verified = {f["id"]: f for m in projection["mechanisms"] for f in m["facts"]}
    pending = {f["id"]: f for m in projection["mechanisms"] for f in m["pending_facts"]}
    # An open design decision cannot be used to verify a missing citation or prerequisite.
    advisory = {key for key,f in pending.items() if f["evidence_status"] in ("inferred","open")}
    optional = {m["id"] for m in projection["mechanisms"] if m["pending_facts"]
                and all(f["id"] in advisory for f in m["pending_facts"])}
    hard = [i for i in issues if not (
        i["code"] == "mechanic_fact_pending" and i["fact_id"] in advisory or
        i["code"] == "mechanic_evidence_required" and i["mechanic_id"] in optional)]
    if not any(f["kind"] in ("trigger","core_loop") for f in verified.values()) or not any(
            f["kind"] in ("result","feedback") for f in verified.values()):
        hard.append(dict(code="core_action_missing"))
    model, recovered = _model(result, source, history)
    analysis = playable_model.inspect(model, verified, explain=explain, witnesses=witnesses)
    if recovered and analysis["scope"] != "unavailable":
        analysis["recovered"] = True
    for item in analysis["findings"]:
        if item["status"] == "block":
            hard.append(dict(item, check=item["code"], code="prototype_blocked"))
    # Recompute against current verified citations, excluding withdrawn and stale facts.
    from .mechanics import MechanicSource, quantity_warnings
    if len({f.get("quantity_id") for f in verified.values() if f.get("quantity_id")}) > 1:
        keys = quantity_warnings(verified.values(), list(MechanicSource(source["id"], source["revision"], doc).lines()))
        if keys:
            analysis["findings"].append(dict(code="quantity_conflict", status="warning", facts=keys))
    if explain:
        from .mechanics_coverage import coverage, hints
        analysis["coverage"] = coverage(source,doc,verified)
        analysis["boundary_hints"] = hints(projection["mechanisms"])
    analysis["pending"] = sorted(advisory)
    analysis["issues"] = hard
    return projection, analysis


def describe(layers, receipt, analysis):
    states, blocked, warnings = {}, [], []
    for key in ("G1","G2","G3","G4"):
        layer = layers.get(key, {})
        status = layer.get("status") if receipt else "waiting"
        if receipt and caution(key, layer):
            status = "warning"
            warnings.append(key)
        elif status in ("pending","issue") or (key=="G1" and status=="not_applicable"):
            blocked.append(key)
        elif status not in ("pass","not_applicable"):
            status = "waiting"
        states[key] = status
    if analysis:
        blocked.extend(i["code"] for i in analysis["issues"])
        warnings.extend(analysis["pending"])
        warnings.extend(f["code"] for f in analysis.get("findings", ()) if f["code"]=="quantity_conflict")
        warnings.extend(k for k,v in analysis["checks"].items() if v=="warning")
        if "scoped" in analysis["checks"].values() and "warning" not in analysis["checks"].values():
            warnings.append("partial_model")
    state = ("blocked" if blocked else "waiting" if "waiting" in states.values() or not analysis
             else "warning" if warnings else "ready")
    return dict(state=state, layers=states, blockers=len(blocked), warnings=len(warnings), analysis=analysis)


def allow_layer(key, layer, binding):
    if layer["status"]=="pass":
        return True
    if key!="G1" and layer["status"]=="not_applicable" and layer.get("reason","").strip():
        return True
    gate = binding.get("prototype")
    return bool(gate and gate["state"]=="warning" and gate["layers"][key]=="warning"
                and binding.get("receipt") and caution(key,layer))
