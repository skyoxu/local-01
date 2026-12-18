"""ADR-0046. Check a proposed edit in memory against the same GDD inputs used on save."""
from collections import Counter
import re

from . import artifact_mentions, rule_checks, prototype_gate
from .gds_sources import DesignInput
from .paths import ProjectError


def _problems(key, layer):
    return [f for f in layer["findings"] if f["status"] not in ("pass", "not_applicable")
            and not prototype_gate.numeric(key, f)]


def _on_line(finding, line, sha):
    return any(ref["sha256"] == sha and ref["line"] == line for ref in finding.get("sources", ()))


def assess(path, source, documents, line, candidate, stage=None, *, span=1):
    first = documents[0]
    eol = "\r\n" if "\r\n" in first.text else "\n"
    lines = re.split(r"\r\n?|\n", first.text)
    if stage and not line:
        text = first.text + eol * 2 + eol.join(re.split(r"\r\n?|\n", candidate))
    else:
        lines[line-1:line-1+span] = re.split(r"\r\n?|\n", candidate)
        text = eol.join(lines)
    amended = DesignInput(first.name, text.encode("utf-8"), "utf-8", text)
    before = rule_checks._evaluate(path, source, documents)
    after = rule_checks._evaluate(path, source, [amended, *documents[1:]])
    issues = []
    for key, layer in after.items():
        soft = prototype_gate.numeric_only(key, layer)
        old = _problems(key, before[key])
        new = _problems(key, layer)
        counts = Counter(f["code"] for f in old)
        paired = key == "G2" and any(
            f["code"] in ("dbt_value_match", "missing_dbt_authority", "dbt_value_conflict", "dbt_unit_ambiguous")
            and _on_line(f, line, first.sha256) for f in before[key]["findings"])
        for f in new:
            counts[f["code"]] -= 1
            if key == stage or counts[f["code"]] < 0 or _on_line(f, line, amended.sha256):
                refs = [r["line"] for r in f.get("sources", ()) if r["sha256"] == amended.sha256]
                issues.append(dict(stage=key, code=f["code"], lines=refs[:3]))
                break
        else:
            if key == stage and not soft and layer["status"] not in ("pass", "not_applicable"):
                issues.append(dict(stage=key, code="incomplete_stage", lines=[]))
            elif (key == stage == "G2" and layer["status"] == "pass"
                  and not any(f["code"] == "dbt_value_match" for f in layer["findings"])):
                issues.append(dict(stage=key, code="unverified_pair", lines=[]))
            elif paired and not any(
                    _on_line(f, line, amended.sha256) and (f["code"] == "dbt_value_match" or prototype_gate.numeric(key, f))
                    for f in layer["findings"]):
                issues.append(dict(stage=key, code="unverified_pair", lines=[line]))
            elif (not soft and before[key]["status"] in ("pass", "not_applicable")
                  and layer["status"] not in ("pass", "not_applicable")):
                issues.append(dict(stage=key, code="lost_check", lines=[]))
    return dict(layers={k: "warning" if prototype_gate.numeric_only(k,v) else v["status"]
                        for k, v in after.items()}, issues=issues)


def verify(db, scope, path, item, line, candidate, stage, *, span=1):
    docs, source = rule_checks.load_source(db, scope, dict(
        source_id=artifact_mentions._design(scope, item), source_revision=item["base_revision"]))
    if docs[0].text != item["markdown"] or source["sha256"] != item["sha256"]:
        raise ProjectError("artifact_changed", "Reopen the verified GDD source.")
    return assess(path, source, docs, line, candidate, stage, span=span)
