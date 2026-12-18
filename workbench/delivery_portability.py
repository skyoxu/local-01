"""Shared transfer checks for selected text and frozen evidence. AD-12, ADR-0032/35."""

import re

from . import rule_check_documents as documents


def local_path(value):
    if isinstance(value, dict):
        return any(local_path(v) for key, v in value.items() if key != "session_id")
    if isinstance(value, (list, tuple)):
        return any(local_path(v) for v in value)
    return isinstance(value, str) and bool(re.search(
        r"(?i)(?:\b[a-z]:[\\/]|file://|\\\\[^\\]+\\|(?<![\w:/])/(?:home|users|tmp|var|etc|opt|mnt)/)", value))


def selected_links(binding, texts):
    """Resolve non-G1 Markdown by native or saved name inside its exact publication group."""
    groups, docs, names = {}, {}, {}
    for ref in binding["members"]:
        key = ref["version_id"]
        if ref.get("provenance"):
            continue
        name, group = ref["native_name"], ref["group_id"] or key
        text = texts[key]
        docs[key] = documents.SourceDocument(group, documents.DesignInput(name, text.encode(), "utf-8", text))
        groups[key] = group
        for alias in (name, ref["filename"]):
            names.setdefault((group, alias.lower()), set()).add(key)
    # ADR-0052. Resolve companion references against the new GDD, including its current anchors.
    supporting = binding["pins"].get("supporting")
    if supporting and supporting.get("inheritance"):
        names.setdefault((supporting["id"], "gdd.md"), set()).add(binding["root"])
    for key, doc in docs.items():
        if key == binding["root"]:
            continue  # G1 owns the root and its separately pinned attachment inventory.
        for line, _, target, kind in documents._references(doc):
            if kind == "table" and not (documents.table_file(target) or target.startswith("#")):
                continue
            name, anchor, error = documents.reference_target(doc.input.name, target)
            if error == "external_unverified" and kind in ("link", "table_link"):
                continue  # Public citations are not archive paths. Never fetch them.
            matches = names.get((groups[key], name.lower()), ()) if not error else ()
            dest = next(iter(matches)) if len(matches) == 1 else None
            if kind in ("duplicate_reference", "undefined_reference") or (
                    dest and anchor and anchor not in documents._anchors(docs[dest])):
                dest = None
            yield key, line, target, anchor, dest
