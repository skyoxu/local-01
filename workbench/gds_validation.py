"""Validate native findings before rendering the pinned GDD Markdown companion (AD-4)."""

from collections import Counter
from datetime import datetime, timezone
import json
import re

from .design_projection import gds_reference, gds_source_lines


CHECKLIST = "assets/gdd-validation-checklist.md"
REPORT = "validation-report.md"
_IDS = re.compile(r"^- \*\*([A-Z]+-\d+)\. ([^\n*]+?)\.\*\*", flags=re.MULTILINE)
_STATUSES = ("pass", "warn", "fail", "n/a")
_SEVERITY = ("critical", "high", "medium", "low")
_FINDING_PROPERTIES = {
    "id": {"type": "string"}, "status": {"type": "string", "enum": list(_STATUSES)},
    "severity": {"type": "string", "enum": list(_SEVERITY)},
    "location": {"type": "object", "additionalProperties": False, "required": ["source_id", "line", "quote"],
                 "properties": {"source_id": {"type": "string"}, "line": {"type": "integer"},
                                "quote": {"type": "string"}}},
    "note": {"type": "string"}, "suggested_fix": {"type": "string"},
}
VALIDATION_SCHEMA = {
    "type": "object", "required": ["synthesis", "findings"], "additionalProperties": False,
    "properties": {"synthesis": {"type": "string"},
                   "findings": {"type": "array", "items": {
                       "type": "object", "required": list(_FINDING_PROPERTIES), "additionalProperties": False,
                       "properties": _FINDING_PROPERTIES,
                   }}},
}
EMPTY_VALIDATION = {"synthesis": "", "findings": []}


def _paragraph(value, *, optional=False):
    if not isinstance(value, str) or len(value) > 1200 or (not optional and not value.strip()):
        raise ValueError("Invalid GDD validation report text.")
    return " ".join(value.split())


def _grade(status, fails):
    if fails["critical"]:
        return "Poor"
    if fails["high"] or status["fail"] >= 4:
        return "Fair"
    if status["fail"] or status["warn"] > 2:
        return "Good"
    return "Excellent"


def _verified_findings(identifiers, sources, findings, *, stored=False):
    if not isinstance(findings, list) or not 1 <= len(findings) <= len(identifiers):
        raise ValueError("A GDD validation report needs verified checklist findings.")
    selected = [source for source in sources if source["kind"] == "design_file"]
    lines = gds_source_lines(selected)
    seen = set()
    verified = []
    for finding in findings:
        if not isinstance(finding, dict) or set(finding) != set(_FINDING_PROPERTIES):
            raise ValueError("Invalid native GDD finding.")
        identifier, status, severity = (finding[field] for field in ("id", "status", "severity"))
        if identifier not in identifiers or identifier in seen or status not in _STATUSES or severity not in _SEVERITY:
            raise ValueError("Invalid or repeated GDD checklist disposition.")
        seen.add(identifier)
        ref = finding["location"]
        if stored:
            ref = {"source_id": ref["source_id"], "line": ref["line"], "quote": ref["excerpt"]}
        location = gds_reference(lines, ref)
        verified.append({"id": identifier, "status": status, "severity": severity, "location": location,
                         "note": _paragraph(finding["note"]),
                         "suggested_fix": _paragraph(finding["suggested_fix"], optional=True)})
    statuses = Counter(item["status"] for item in verified)
    if statuses["n/a"] == len(verified):
        raise ValueError("A GDD validation report needs at least one applicable result.")
    return verified, statuses, seen


def check_saved_findings(markdown, sources, findings):
    """Recheck frozen checklist entries against the exact report, independent of later registry updates."""
    section = "\n## Findings by severity\n"
    headings = re.findall(r"^### \[[A-Z/]+\] ([A-Z]+-\d+) — (.+?) _\(severity: \w+\)_$",
                          markdown.partition(section)[2], flags=re.MULTILINE)
    identifiers = dict(headings)
    verified, _, _ = _verified_findings(identifiers, sources, findings, stored=True)
    if (len(verified) != len(headings) or json.dumps(verified, sort_keys=True) != json.dumps(findings, sort_keys=True)
            or markdown.partition(section)[2] != "\n".join(_finding_lines(verified, identifiers)) + "\n"):
        raise ValueError("The findings differ from the original report.")


def validation_report(checklist, sources, validation):
    identifiers = dict(_IDS.findall(checklist))
    if not isinstance(validation, dict) or set(validation) != {"synthesis", "findings"}:
        raise ValueError("Invalid native GDD validation report.")
    synthesis = _paragraph(validation["synthesis"])
    selected = [source for source in sources if source["kind"] == "design_file"]
    verified, statuses, seen = _verified_findings(identifiers, selected, validation["findings"])
    fails = Counter(item["severity"] for item in verified if item["status"] == "fail")
    unassessed = [identifier for identifier in identifiers if identifier not in seen]
    coverage = f"**Coverage:** {len(verified)} of {len(identifiers)} checklist items assessed."
    if unassessed:
        coverage += " Unassessed: " + ", ".join(unassessed) + "."
    grade = "Incomplete" if unassessed else _grade(statuses, fails)
    report = [
        f'# Validation Report — {selected[0]["name"]}', "",
        f'- **PRD:** `{selected[0]["name"]}`', f"- **Checklist:** `{CHECKLIST}`",
        f'- **Run at:** {datetime.now(timezone.utc).isoformat(timespec="seconds")}', f"- **Grade:** {grade}",
        "", "**Summary:** " + " · ".join(f"{statuses[status]} {status}" for status in _STATUSES)
        + f' (total {len(verified)}; critical fails: {fails["critical"]}, high fails: {fails["high"]})',
        coverage, "", "## Overall synthesis", "", synthesis, "", "## Findings by severity",
    ]
    report.extend(_finding_lines(verified, identifiers))
    return "\n".join(report) + "\n", verified


def _finding_lines(verified, identifiers):
    report = []
    for severity in _SEVERITY:
        matching = [item for item in verified if item["severity"] == severity]
        if matching:
            report.extend(("", f"### {severity.title()} ({len(matching)})", ""))
        for item in matching:
            location = item["location"]
            report.extend((
                f'### [{item["status"].upper()}] {item["id"]} — {identifiers[item["id"]]} _(severity: {severity})_',
                f'- **Location:** {location["name"]}, line {location["line"]}',
                f'- **Finding:** {item["note"]}',
            ))
            if item["suggested_fix"]:
                report.append(f'- **Suggested fix:** {item["suggested_fix"]}')
    return report
