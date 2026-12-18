"""Portable local01.delivery/1 evidence, archive v2/v3. AD-6/12, ADR-0032/35."""

from base64 import b64encode
import json
from datetime import datetime, timedelta
from hashlib import sha256
from . import delivery_flat

from . import handoff_package as package, handoff_reader as reader, rule_check_documents as documents
from .artifact_lineage import validation_digest
from .gds_sources import _source_id
from .delivery_portability import local_path, selected_links
from .execution_intent import _json
from .save_evidence import digest


VERSION = 3
MANIFEST = package.MANIFEST
DECISION = package.DECISION
PORTFOLIO = package.PORTFOLIO


def _require(valid, path, message):
    if not valid:
        raise reader._invalid(f"{path}: {message}.", path=path)


def _portable(value, path):
    if isinstance(value, dict):
        for name, child in value.items():
            _require(name.lower() not in {"session", "session_id", "native_session", "token", "credential",
                                          "authorization", "password", "prompt", "cookie", "api_key", "seen"},
                     path, "private field in delivery evidence")
            _portable(child, path)
    elif isinstance(value, list):
        for child in value:
            _portable(child, path)
    elif isinstance(value, str):
        _require(not local_path(value), path, "local absolute path")


def _portable_binding(receipt, evidence):
    # The original digest includes a private session. Bind its public projection to
    # the full exported decision, retaining that digest verbatim as a commitment.
    original = {k:v for k,v in receipt.items() if k != "portable_binding_sha256"}
    return digest([original, digest(evidence)])


def _check_identity(receipt, evidence):
    binding, clearance, report = evidence["binding"], evidence["preflight"], evidence["report"]
    source = binding["source"]
    _require(receipt["status"] == "confirmed" and receipt["decision"] == "H1"
             and all(reader._matches(reader._CONFIRMATION_ID, receipt[k]) for k in ("confirmation_id", "snapshot_id"))
             and reader._matches(reader._SHA256, receipt["creator"])
             and datetime.fromisoformat(receipt["confirmed_utc"]).utcoffset() == timedelta(0)
             and binding["scope"] == [receipt["workspace_id"], receipt["project_id"]]
             and receipt["root_id"] == binding["root"] and receipt["revision"] == source["revision"]
             and receipt["source"] == source == report["source"]
             and receipt["members_sha256"] == digest(receipt["members"])
             and receipt["combination_id"] == digest(binding)
             and receipt["review_id"] == clearance["review_id"] and clearance["status"] == "passed"
             and clearance["pairs"] == clearance["covered"] == len({f["pair"] for f in clearance["findings"]})
             and all(f["finding"] != "conflict" or f.get("exclusion") for f in clearance["findings"])
             and evidence["rule"], DECISION, "invalid H1, scope, preflight or combination")
    combo, pins = report["combination"], binding["pins"]
    from .prototype_gate import allow_layer
    layers = binding["layers"]
    _require(not combo["blockers"] and combo["ready_for_review"] is True
             and report["decisions"] == binding["decisions"]
             and report["rule_evidence"]["layers"] == layers
             and report["rule_evidence"]["receipt"] == binding["receipt"]
             and set(layers) == {"G1","G2","G3","G4"} and layers["G1"]["status"] == "pass"
             and all(allow_layer(key, row, binding) for key, row in layers.items()), PORTFOLIO, "incomplete rules or decisions")
    for item in binding["decisions"]:
        if item["decision"] == "defer":
            _require(item["owner"].strip() and item["next_verification"].strip() and item["reason"].strip(),
                     PORTFOLIO, "incomplete deferral")
    for name, data in (("mechanics", combo["mechanics"]), ("pillars", combo["pillars"])):
        pin = pins[name]
        _require(pin["id"] == data["result_id"] and pin["task_id"] == data["task_id"]
                 and pin["digest"] == digest(data if name == "mechanics" else data["evaluation"]),
                 PORTFOLIO, f"{name} evidence mismatch")
    _require(pins["mechanics"]["ids"] == combo["selection"]["mechanic_ids"]
             and pins["pillars"]["mechanics"] == pins["mechanics"]["id"]
             and pins.get("ux", {}).get("id") == combo["selection"]["ux_result_id"],
             PORTFOLIO, "selection mismatch")
    reader._verify_selections(dict(combo, workspace_id=receipt["workspace_id"], project_id=receipt["project_id"],
                                   source=source, documents={d["name"]: d for d in report["documents"]}))
    ux = combo["direction"]["ux"]
    if ux is None:
        _require(receipt["evidence_sha256"] == digest(evidence), PORTFOLIO, "frozen evidence mismatch")
    else:
        selected = pins["ux"]
        artifacts = {(a["id"], a["name"], a["sha256"], a["revision"]) for a in ux["artifacts"]}
        originals = {(f["version_id"], f["native_name"], f["sha256"], f["revision"])
                     for f in binding["members"] if f["group_id"] == selected["id"]}
        _require(len(selected["files"]) == len(originals) == 2 and originals == artifacts
                 and {f["version_id"] for f in selected["files"]} == {a["id"] for a in ux["artifacts"]}
                 and ux["source"]["id"] == source["id"], PORTFOLIO, "wrong selected UX originals")
        _require(reader._matches(reader._SHA256, receipt["evidence_sha256"])
                 and receipt.get("portable_binding_sha256") == _portable_binding(receipt, evidence),
                 PORTFOLIO, "portable UX evidence differs from the decision")


def _lineage(receipt, files, item, lineage):
    project = receipt["project_id"]
    name = item["filename"]
    group = item["group_id"]
    _require(lineage["group_id"] == group and any(all(item.get(k) == v for k,v in row.items())
             for row in lineage["members"]), name, "source group mismatch")
    if item["parent"] and group is None:
        # Manual revisions use revision_lineage and the project-scoped H1 member binding.
        parent, = lineage["sources"]
        _require(item["parent"].items() <= parent.items() and parent["artifact_id"] == item["artifact_id"]
                 and item["version_id"] in {m["version_id"] for m in receipt["members"]},
                 name, "unbound manual revision")
    elif item["task_id"] is None:
        # Fixed imports bind the project in validation_sha256 on the root.
        upstream = item["kind"] == "provenance"
        root = files[lineage["gdd_version_id"] if upstream else receipt["root_id"]]
        original = root["lineage"]
        _require(group == root["group_id"] and (upstream or group == receipt["source"]["id"])
                 and original["members"] == lineage["members"]
                 and original["validation_sha256"] == validation_digest(project, group, root["revision"],
                                                                        lineage["members"]),
                 name, "unbound fixed source")
    else:
        _require(lineage["project_id"] == project and lineage["task_id"] == item["task_id"],
                 name, "wrong publication project or task")
    for source in lineage["sources"]:
        target = files.get(source["version_id"])
        if "source_id" in source:
            # See design_projection.gds_evidence_sources: the evidence ID identifies the consumer's input.
            ref = f"{project}/{item['revision']}/{item['source_id']}/{source['native_name']}/{source['sha256']}"
            expected = sha256(ref.encode()).hexdigest()
            _require(target and source["source_id"] == expected, name, "wrong GDS source identity")
            target = dict(target, source_id=expected)
        if target:
            _require(all(target.get(k) == v for k,v in source.items() if k in target),
                     name, "source version mismatch")


def _provenance(receipt, files):
    """Bind the exact upstream group at each generated design edge, without using live candidates."""
    design = files[receipt["root_id"]]
    project, identity = receipt["project_id"], receipt["source"]["id"]
    required = set()
    while design["task_id"] and design["group_id"] is not None:
        lineage = design["lineage"]
        root = design["version_id"]
        _require(design["workflow_id"] == lineage["workflow_id"] == "gds-gdd"
                 and design["native_name"] == "gdd.md" and lineage["gdd_version_id"] == root
                 and _source_id(project, "generated", root) == identity
                 and all(files[m["version_id"]]["lineage"] == lineage
                         and files[m["version_id"]]["source_id"] == design["source_id"]
                         for m in lineage["members"]), design["filename"], "unbound generated design")
        inputs = [s for s in lineage["sources"] if "source_id" in s]
        identity = design["source_id"]
        if not identity and not inputs:
            break
        _require(inputs and inputs[0]["version_id"] not in required, design["filename"], "invalid design chain")
        origin = files[inputs[0]["version_id"]]
        keys = {m["version_id"] for m in origin["lineage"]["members"]}
        expected = (origin["group_id"] if origin["task_id"] is None and not origin["parent"]
                    else _source_id(project, "generated", origin["version_id"]))
        _require(identity == expected and origin["revision"] == design["revision"]
                 and (origin["parent"] or origin["lineage"]["gdd_version_id"] == origin["version_id"])
                 and len(inputs) == len(keys) and keys == {s["version_id"] for s in inputs},
                 design["filename"], "wrong upstream design group")
        required.update(keys)
        design = origin
    _require(required == {k for k, f in files.items() if f["kind"] == "provenance"},
             PORTFOLIO, "incomplete or unrelated design provenance")


def _branch(receipt, files, pin, workflow, ux):
    root = receipt["root_id"]
    group = [files[ref["version_id"]] for ref in pin["files"]]
    _require(group and len(group) == len({f["version_id"] for f in group}), PORTFOLIO, "empty or duplicate branch")
    lineage = group[0]["lineage"]
    fields = ("version_id","filename","native_name","artifact_id","sha256","group_id")
    members = [{k:item[k] for k in fields} for item in group]
    _require(lineage["members"] == members and lineage["workflow_id"] == workflow and
             all(f["lineage"] == lineage and f["workflow_id"] == workflow and f["group_id"] == pin["id"]
                 and f["source_id"] == receipt["source"]["id"] and f["revision"] == receipt["revision"]
                 for f in group), group[0]["filename"], "wrong branch publication")
    sources = lineage["sources"]
    _require(lineage["gdd_version_id"] == root and sources and sources[0]["version_id"] == root,
             group[0]["filename"], "wrong branch root")
    parent = files[root]["lineage"]["members"]
    _require(len(sources) == len(parent) and {s["version_id"] for s in sources} == {m["version_id"] for m in parent}
             and all(s.get("source_id") and all(s.get(k) == files[s["version_id"]][k] for k in fields)
                     for s in sources), group[0]["filename"], "incomplete branch sources")
    if workflow == "gds-ux":
        source_files = [dict(name=s["native_name"], source_id=s["source_id"], sha256=s["sha256"]) for s in sources]
        _require(ux["task_id"] == lineage["task_id"] and ux["source"]["files"] == source_files,
                 PORTFOLIO, "wrong UX source references")


def _inventory(receipt, record):
    binding = record["evidence"]["binding"]
    refs = {row["version_id"]: row for row in binding["members"]}
    files = {row["version_id"]: row for row in record["files"]}
    root = binding["root"]
    _require(root in refs and len(files) == len(record["files"]) == len(receipt["members"])
             and len(refs) == len(binding["members"]), PORTFOLIO, "missing root or duplicate version")
    paths = {}
    originals = {root: ("gdd", binding["source"]["filename"])}
    originals.update((k, ("attachment", f["filename"])) for k,f in files.items() if k not in refs)
    slots = package.original_paths(originals.values())
    for member in receipt["members"]:
        key, name = member["version_id"], member["filename"]
        item = files.get(key)
        package.validate_member_path(name)
        _require(reader._matches(reader._SHA256, key) and key not in paths and item
                 and member.keys() == {"version_id","filename","sha256","kind"}
                 and all(item[k] == v for k,v in member.items()), name, "H1 member identity mismatch")
        if key in refs:
            kind = "provenance" if refs[key].get("provenance") else "artifact"
            _require(item["kind"] == kind and all(item[k] == v for k,v in refs[key].items()),
                     name, "artifact binding mismatch")
            lineage = item.get("lineage")
            _require(isinstance(lineage, dict) and {"group_id","members","sources","gdd_version_id"} <= lineage.keys(),
                     name, "missing artifact lineage")
            _lineage(receipt, files, item, lineage)
        else:
            _require(item["kind"] == "attachment" and item["root_id"] == root, name, "wrong attachment root")
        paths[key] = slots[originals[key]] if key in originals else f"materials/{key}/{name}"
    package.unique_member_paths([MANIFEST, DECISION, PORTFOLIO, *paths.values()])
    _provenance(receipt, files)
    pins = binding["pins"]
    _require(pins["brief"]["files"][0]["version_id"] == pins["brief"]["id"]
             and (binding["narrative"]["choice"] != "enabled" or "narrative" in pins),
             PORTFOLIO, "missing selected brief or narrative")
    for kind in ("brief","ux","narrative"):
        for ref in pins.get(kind, {}).get("files", []):
            _require(refs.get(ref["version_id"]) == ref and (kind == "brief" or
                     ref["group_id"] == pins[kind]["id"] and pins[kind]["brief"] == pins["brief"]["id"]),
                     ref["filename"], "wrong selected version")
    for kind, workflow in (("ux", "gds-ux"), ("narrative", "gds-create-narrative")):
        if kind in pins:
            _branch(receipt, files, pins[kind], workflow, record["evidence"]["report"]["combination"]["direction"]["ux"])
    for finding in record["evidence"]["preflight"]["findings"]:
        for ref in (finding["left"], finding["right"]):
            item = files.get(ref["version_id"])
            _require(item and item["sha256"] == ref["sha256"] and item["filename"] == ref["filename"],
                     ref["filename"], "unknown preflight source")
    return files, paths


def _links(receipt, evidence, files, paths, raw):
    root, source = receipt["root_id"], receipt["source"]
    texts = {k:package.readable_design(raw[k], f["encoding"]).decode() for k,f in files.items()
             if f["encoding"] != "binary"}
    for key, text in texts.items():
        _portable(text, paths[key])
    docs = evidence["report"]["documents"]
    sources, index, locations = {}, {}, {}
    for n, doc in enumerate(docs):
        name, key = doc["name"], doc["document_id"] if n else root
        _require(key in files and name.lower() not in index, name, "missing or duplicate source")
        path, item = paths[key], files[key]
        text = "" if doc["encoding"] == "binary" else package.readable_design(raw[key], doc["encoding"]).decode()
        actual = documents.SourceDocument(source["id"], documents.DesignInput(name, raw[key], doc["encoding"], text))
        _require(doc["document_id"] == actual.identity and doc["sha256"] == item["sha256"]
                 and doc.get("text", "") == text and doc["size_bytes"] == len(raw[key])
                 and (doc["kind"] == "attachment" and name == item["filename"] and key == actual.identity if n else
                      doc["kind"] == "gdd" and name == source["filename"] and source["sha256"] == item["sha256"]),
                 path, "invalid document binding")
        index[name.lower()] = doc
        sources[actual.identity] = path
        locations[key] = actual
    _require(set(locations) == {root, *(k for k,v in files.items() if v["kind"] == "attachment")},
             PORTFOLIO, "document inventory mismatch")
    layer = evidence["binding"]["layers"]["G1"]
    _require(layer["documents"] == [documents._entry(doc) for doc in locations.values()],
             PORTFOLIO, "G1 source inventory mismatch")
    # Re-parse only these verified bytes. No directory lookups, even on failure.
    for key, doc in locations.items():
        for line, _, target, kind in documents._references(doc):
            if kind == "table" and not (documents.table_file(target) or target.startswith("#")):
                continue
            name, anchor, error = documents.reference_target(doc.input.name, target)
            dest = index.get(name.lower()) if not error else None
            _require(dest and (not anchor or anchor in documents._anchors(
                locations[root if dest["kind"] == "gdd" else dest["document_id"]])),
                paths[key], f"unresolved reference on line {line}: {target}")
    links = reader._relative_links(dict(documents={d["name"]:d for d in docs},
                                        rule_evidence=evidence["report"]["rule_evidence"]), sources)
    for key, line, target, anchor, dest in selected_links(evidence["binding"], texts):
        _require(dest, paths[key], f"unresolved reference on line {line}")
        links.append(dict(from_member=paths[key], line=line, target=target, anchor=anchor, member=paths[dest]))
    return paths[root], {**sources, **paths}, links, locations[root].input.text


def _validate(receipt, record):
    _portable(receipt, DECISION)
    _portable(record, PORTFOLIO)
    _require(record["format"] == "local01.delivery/1", PORTFOLIO, "unsupported frozen format")
    _check_identity(receipt, record["evidence"])
    return _inventory(receipt, record)


def validate(snapshot, raw, *, version=VERSION):
    """Check transfer eligibility without generating an archive or recording an export."""
    # Use the exact representation frozen.save will persist (including scope arrays).
    record = json.loads(_json(snapshot))
    receipt = record.pop("receipt")
    receipt.pop("seen")
    evidence = record["evidence"]
    _require(receipt["evidence_sha256"] == digest(evidence), PORTFOLIO, "original evidence mismatch")
    ux = evidence["report"]["combination"]["direction"]["ux"]
    if ux is not None:
        ux.pop("session_id", None)
        receipt["portable_binding_sha256"] = _portable_binding(receipt, evidence)
    files, paths = _validate(receipt, record)
    if version == VERSION:
        paths = delivery_flat.layout(files, receipt["root_id"])
    for key, path in paths.items():
        item = files[key]
        data = raw.get(key)
        _require(data and len(data) == item["size_bytes"] and sha256(data).hexdigest() == item["sha256"],
                 path, "missing or damaged original")
    _, _, links, _ = _links(receipt, evidence, files, paths, raw)
    return receipt, record, files, paths, links


def build(snapshot, raw, *, version=VERSION):
    _require(version in (2, VERSION), MANIFEST, "unknown delivery archive version")
    receipt, record, files, paths, links = validate(snapshot, raw, version=version)
    payloads = {DECISION: package.json_bytes(receipt), PORTFOLIO: package.json_bytes(record)}
    members = {path: package.describe(role, "utf-8", payloads[path])
               for path, role in ((DECISION,"decision"), (PORTFOLIO,"portfolio"))}
    for key, path in paths.items():
        payloads[path] = raw[key]
        members[path] = delivery_flat.description(files[key])
    if version == VERSION:
        for name, data in delivery_flat.views(receipt, record, files, paths, links).items():
            payloads[name] = data
            members[name] = package.describe("guide", "utf-8", data)
    payloads[MANIFEST] = package.json_bytes(_manifest(receipt, record, members, links, version))
    return delivery_flat.archive_bytes(payloads)


def _manifest(receipt, record, members, links, version):
    # The original evidence digest remains the receipt's. A UX session is private.
    return dict(version=version, confirmation_id=receipt["confirmation_id"], snapshot_id=receipt["snapshot_id"],
                decision_sha256=digest(receipt), portable_evidence_sha256=digest(record["evidence"]),
                members=members, relative_links=links)


def inspect(archive, manifest, member):
    _require(archive.namelist()[-1] == MANIFEST and type(manifest["version"]) is int,
             MANIFEST, "unsupported version or unfinished archive")
    members = manifest["members"]
    _require(isinstance(members, dict), MANIFEST, "missing member descriptors")
    for path, role in ((DECISION, "decision"), (PORTFOLIO, "portfolio")):
        if path not in members:
            raise reader._missing(path, role)
        entry = members[path]
        _require(isinstance(entry, dict) and entry.keys() == {"role","encoding","size_bytes","sha256"}
                 and entry["role"] == role and entry["encoding"] == "utf-8"
                 and type(entry["size_bytes"]) is int and entry["size_bytes"] > 0
                 and reader._matches(reader._SHA256, entry["sha256"]), path, "invalid core descriptor")
        reader._verify_member(archive, path, entry)
    receipt = reader._json(archive, DECISION, "decision")
    record = reader._json(archive, PORTFOLIO, "portfolio")
    files, paths = _validate(receipt, record)
    version = manifest["version"]
    if version == VERSION:
        paths = delivery_flat.layout(files, receipt["root_id"])
    expected = {DECISION, PORTFOLIO, *paths.values()}
    if version == VERSION:
        expected.update(delivery_flat.GUIDES)
    unexpected = (set(members) | (set(archive.namelist()) - {MANIFEST})) - expected
    if unexpected:
        _require(False, min(unexpected), "unexpected member")
    raw = {}
    for key, path in paths.items():
        item = files[key]
        if path not in members:
            raise reader._missing(path, item["kind"])
        _require(members[path] == delivery_flat.description(item), path, "wrong version or digest")
        reader._verify_member(archive, path, members[path])
        raw[key] = archive.read(path)
    primary, sources, links, text = _links(receipt, record["evidence"], files, paths, raw)
    if version == VERSION:
        for name, data in delivery_flat.views(receipt, record, files, paths, links).items():
            _require(members.get(name) == package.describe("guide", "utf-8", data), name, "incorrect guide")
            reader._verify_member(archive, name, members[name])
    _require(manifest == _manifest(receipt, record, members, links, version), MANIFEST, "incorrect identity or relative links")
    if member is not None:
        package.validate_member_path(member)
        entry = members.get(member, {"role": "manifest"} if member == MANIFEST else None)
        if not entry:
            raise reader._invalid(f"Unknown member: {member}.", path=member, code="unknown_handoff_member")
        return dict(status="verified", confirmation_id=receipt["confirmation_id"],
                    member=dict(path=member, **entry, content_base64=b64encode(archive.read(member)).decode()))
    return dict(status="verified", decision=receipt, portfolio=record, original_gdd=primary,
                design=dict(path=primary, text=text), members=members, source_members=sources, relative_links=links)
