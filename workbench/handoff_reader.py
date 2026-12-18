"""Inspect a portable H1 archive using only its local file (E05.2, AD-5, ADR-0032)."""

from base64 import b64encode
from datetime import datetime, timedelta
from hashlib import file_digest
import json
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from . import handoff_frozen, handoff_package as package
from .design_portfolio import UX_ARTIFACT_NAMES, ux_artifact_identity
from .design_projection import _object
from .handoff_evidence import selection_fields
from .handoff_snapshot import PORTFOLIO_REQUIRED_FIELDS, review_identity
from .paths import ProjectError
from .rule_check_documents import reference_target


COMMAND = "inspect-handoff"
_SHA256 = re.compile(r"[a-f0-9]{64}")
_CONFIRMATION_ID = re.compile(r"[a-f0-9]{32}")
_ROLES = {"gdd", "attachment", "native_ux"}
_DESCRIPTION_FIELDS = {"role", "encoding", "sha256", "size_bytes"}
_ORIGINAL_FIELDS = {"original_name", "source_id"}


def add_command(commands):
    inspect = commands.add_parser(COMMAND, help="Verify and read a handoff ZIP without opening a workspace.")
    inspect.add_argument("path", type=Path, help="H1 handoff ZIP to inspect.")
    inspect.add_argument("--member", help="Return the exact bytes of one case-sensitive archive member as base64.")


def _invalid(message, *, path=None, role=None, code="invalid_handoff", **detail):
    if path is not None:
        detail.update(member=path, role=role)
    return ProjectError(code, message, details=detail or None)


def _missing(path, role, original_name=None):
    message = f"Missing required handoff member: {path} ({role})."
    extra = {}
    if original_name is not None and path != package.original_path(role, original_name):
        message += f" The original relative name is {original_name}."
        extra["original_name"] = original_name
    return _invalid(message, path=path, role=role, code="missing_handoff_member", **extra)


def _info(archive, path, role, original_name=None):
    try:
        return archive.getinfo(path)
    except KeyError as error:
        raise _missing(path, role, original_name) from error


def _check_entries(archive):
    entries = archive.infolist()
    package.unique_member_paths([item.orig_filename for item in entries])
    for item in entries:
        mode = stat.S_IFMT(item.external_attr >> 16) if item.create_system == 3 else 0
        if item.compress_type != ZIP_STORED or item.flag_bits & 1 or mode not in (0, stat.S_IFREG):
            raise _invalid(f"Unsupported ZIP entry: {item.filename}.", path=item.filename)


def _verify_member(archive, path, entry):
    info = _info(archive, path, entry["role"], entry.get("original_name"))
    try:
        with archive.open(info) as stream:
            digest = file_digest(stream, "sha256").hexdigest()
    except (BadZipFile, EOFError, RuntimeError) as error:
        raise _invalid(f"Unreadable handoff bytes: {path}.", path=path, role=entry["role"],
                       code="handoff_member_digest") from error
    if digest != entry["sha256"] or info.file_size != entry["size_bytes"]:
        raise _invalid(f"Size or digest mismatch for {path} ({entry['role']}).", path=path, role=entry["role"],
                       code="handoff_member_digest")


def _json(archive, path, role):
    info = _info(archive, path, role)
    try:
        payload = json.loads(archive.read(info).decode("utf-8"), object_pairs_hook=_object)
        if not isinstance(payload, dict):
            raise ValueError
        return payload
    except (UnicodeError, ValueError, RecursionError, BadZipFile, EOFError, RuntimeError) as error:
        raise _invalid(f"Expected a UTF-8 JSON object in {path}.", path=path, role=role) from error


def _compatible(record):
    return type(record.get("version")) is int and record["version"] == package.VERSION


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _manifest(archive, manifest):
    if (not _compatible(manifest) or manifest.keys() != {"version", "confirmation_id", "snapshot_id", "members"}
            or not _matches(_CONFIRMATION_ID, manifest["confirmation_id"]) or not _matches(_SHA256, manifest["snapshot_id"])
            or not isinstance(manifest["members"], dict)):
        raise _invalid("Invalid or unsupported handoff manifest.", path=package.MANIFEST, role="manifest")
    members = manifest["members"]
    package.unique_member_paths([package.MANIFEST, *members])
    for path, entry in members.items():
        if (not isinstance(entry, dict)
                or entry.keys() not in (_DESCRIPTION_FIELDS, _DESCRIPTION_FIELDS | _ORIGINAL_FIELDS)
                or not _matches(_SHA256, entry["sha256"]) or type(entry["size_bytes"]) is not int
                or entry["size_bytes"] < 0):
            raise _invalid(f"Invalid manifest entry for {path}.", path=path)
    for path, (role, encoding) in package.CORE_MEMBERS.items():
        if path not in members:
            raise _missing(path, role)
        entry = members[path]
        if entry.keys() != _DESCRIPTION_FIELDS or (entry["role"], entry["encoding"]) != (role, encoding):
            raise _invalid(f"Expected {path} to be the {role} member.", path=path, role=role)
    return manifest


def _records(archive, manifest):
    members = manifest["members"]
    for path in (package.DECISION, package.PORTFOLIO):
        _verify_member(archive, path, members[path])
    decision = _json(archive, package.DECISION, "decision")
    portfolio = _json(archive, package.PORTFOLIO, "portfolio")
    missing = sorted(PORTFOLIO_REQUIRED_FIELDS - portfolio.keys())
    if missing:
        raise _invalid(f"The reviewed portfolio is missing fields: {', '.join(missing)}.",
                       path=package.PORTFOLIO, role="portfolio", missing_fields=missing)
    try:
        if (not _compatible(decision) or decision.keys() != {"version", *package.DECISION_FIELDS}
                or decision["status"] != "confirmed" or decision["confirmation_id"] != manifest["confirmation_id"]
                or decision["snapshot_id"] != decision["review_id"] or decision["snapshot_id"] != manifest["snapshot_id"]
                or any(not isinstance(decision[key], str) or not decision[key].strip()
                       for key in ("creator", "project_name", "project_id", "workspace_id"))
                or datetime.fromisoformat(decision["confirmed_utc"]).utcoffset() != timedelta(0)):
            raise ValueError
    except (KeyError, ValueError, TypeError) as error:
        raise _invalid("The stored H1 decision has invalid fields or does not match the manifest.",
                       path=package.DECISION, role="decision") from error
    try:
        source = decision["source"]
        ux = portfolio["direction"]["ux"]
        if (not _compatible(portfolio) or any(portfolio[key] != decision[key]
                for key in ("workspace_id", "project_id", "project_revision", "source"))
                or type(decision["project_revision"]) is not int or type(source["revision"]) is not int
                or not 0 <= source["revision"] <= decision["project_revision"]
                or not _matches(_SHA256, source["id"]) or not _matches(_SHA256, source["sha256"])
                or portfolio["readiness"]["ready_for_review"] is not True
                or (review_identity(portfolio) != decision["snapshot_id"] if ux is None else "session_id" in ux)):
            raise ValueError
    except (KeyError, ValueError, TypeError, RecursionError) as error:
        raise _invalid("The reviewed portfolio could not be bound to the H1 decision.",
                       path=package.PORTFOLIO, role="portfolio") from error
    _verify_selections(portfolio)
    return decision, portfolio


def _verify_selections(portfolio):
    ux = portfolio["direction"]["ux"]
    selection = portfolio["selection"]
    if not isinstance(selection, dict):
        raise _invalid("The reviewed portfolio must identify its selections.",
                       path=package.PORTFOLIO, role="portfolio", field="selection")
    for section, field, record in (
        ("mechanics", "mechanics_result_id", portfolio["mechanics"]),
        ("pillars", "pillar_result_id", portfolio["pillars"]),
        ("direction.ux", "ux_result_id", ux),
    ):
        expected = selection.get(field)
        if record is None:
            matches = section == "direction.ux" and field in selection and expected is None
        else:
            matches = (isinstance(record, dict) and _matches(_SHA256, expected) and record.get("result_id") == expected)
        if not matches:
            raise _invalid(f"Portfolio selection {field} does not match {section}.",
                           path=package.PORTFOLIO, role="portfolio", field=f"selection.{field}")

    try:
        selected_ids = selection_fields(selection)["mechanic_ids"]
        mechanisms = portfolio["mechanics"]["mechanisms"]
        matches = bool(selected_ids) and isinstance(mechanisms, list) and selected_ids == [
            item["id"] for item in mechanisms
        ]
    except (KeyError, TypeError, ProjectError):
        matches = False
    if not matches:
        raise _invalid("Portfolio selection mechanic_ids does not match the recorded mechanisms.",
                       path=package.PORTFOLIO, role="portfolio", field="selection.mechanic_ids")

    if ux is None:
        return
    artifacts = ux.get("artifacts")
    if not isinstance(artifacts, list) or any(not isinstance(item, dict) or not isinstance(item.get("name"), str)
                                               for item in artifacts):
        raise _invalid("The selected UX must identify its original artifact pair.",
                       path=package.PORTFOLIO, role="portfolio", field="direction.ux.artifacts")
    names = {item["name"] for item in artifacts}
    required = [("native_ux", name) for name in UX_ARTIFACT_NAMES]
    for role, name in required:
        if name not in names:
            documents = [(item["kind"], key) for key, item in portfolio["documents"].items()]
            raise _missing(package.original_paths([*documents, *required])[(role, name)], role, name)
    scope = (portfolio["workspace_id"], portfolio["project_id"])
    if (len(artifacts) != len(required)
            or not all(isinstance(ux.get(field), str) and ux[field].isascii() and ux[field]
                       for field in ("task_id", "operation_id"))):
        raise _invalid("The selected UX artifact pair does not identify its recorded task.",
                       path=package.PORTFOLIO, role="portfolio", field="direction.ux.artifacts")
    for artifact in artifacts:
        name = artifact["name"]
        if (artifact.get("id") != ux_artifact_identity(scope, ux["task_id"], ux["operation_id"], name)
                or not _matches(_SHA256, artifact.get("sha256"))
                or artifact.get("revision") != ux.get("base_revision")
                or artifact.get("revision") != portfolio["source"]["revision"]):
            raise _invalid(f"The selected UX artifact identity does not match: {name}.",
                           path=package.PORTFOLIO, role="portfolio", field="direction.ux.artifacts")


def _original_paths(portfolio, members):
    try:
        originals = handoff_frozen.expected_originals(portfolio)
    except (KeyError, AttributeError, TypeError) as error:
        raise _invalid("The portfolio does not identify its original materials.",
                       path=package.PORTFOLIO, role="portfolio") from error
    source = portfolio["source"]
    expected_gdd = ("gdd", source["filename"])
    if ([entry for entry in originals if entry[0] == "gdd"] != [expected_gdd]
            or originals[expected_gdd][1] != source["sha256"]):
        raise _invalid("The portfolio does not identify the exact original GDD.",
                       path=package.PORTFOLIO, role="portfolio")
    paths = package.original_paths(originals)
    source_members = {}
    for key, (source_id, digest, encoding, size) in originals.items():
        role, name = key
        if role not in _ROLES or not _matches(_SHA256, source_id) or source_id in source_members:
            raise _invalid(f"Invalid original material in the portfolio: {name!r}.",
                           path=package.PORTFOLIO, role="portfolio")
        path = paths[key]
        if path not in members:
            raise _missing(path, role, name)
        entry = members[path]
        expected = {"role": role, "original_name": name, "source_id": source_id, "sha256": digest, "encoding": encoding}
        if (entry.keys() != _DESCRIPTION_FIELDS | _ORIGINAL_FIELDS
                or any(entry[key] != value for key, value in expected.items())
                or (size is not None and entry["size_bytes"] != size)):
            raise _invalid(f"Original reference mismatch for {path} ({role}).", path=path, role=role)
        source_members[source_id] = path
    gdd_path = paths[expected_gdd]
    return {**source_members, source["id"]: gdd_path}, gdd_path


def _relative_links(portfolio, source_members):
    # Resolve recorded G1 references only against the archive's frozen inventory.
    links = []
    documents = {name.lower(): item for name, item in portfolio["documents"].items()}
    evidence = portfolio["rule_evidence"]["layers"]["G1"]
    for finding in evidence["findings"]:
        if finding["code"] not in {"resolved_reference", "resolved_table"}:
            continue
        sources = finding["sources"]
        for locator in sources:
            item = documents.get(locator["name"].lower())
            if item is None or (item["sha256"], item["document_id"]) != (locator["sha256"], locator["source_id"]):
                raise _invalid(f"Unbound G1 source reference: {locator['name']!r}.",
                               path=package.PORTFOLIO, role="portfolio")
        if finding["code"] == "resolved_reference":
            origin = sources[0]
            name, anchor, problem = reference_target(origin["name"], finding["target"])
            target = documents.get(name.lower()) if problem is None else None
            if target is None:
                raise _invalid(f"Unresolved relative reference: {finding['target']!r}.",
                               path=package.PORTFOLIO, role="portfolio")
            links.append({"from_member": source_members[origin["source_id"]], "line": origin["line"],
                          "target": finding["target"], "member": source_members[target["document_id"]], "anchor": anchor})
    return links


def _inspect(archive, member):
    _check_entries(archive)
    from . import delivery_package
    manifest = _json(archive, package.MANIFEST, "manifest")
    if manifest.get("version") in (2, delivery_package.VERSION):
        return delivery_package.inspect(archive, manifest, member)
    manifest = _manifest(archive, manifest)
    members = manifest["members"]
    decision, portfolio = _records(archive, manifest)
    sources, gdd_path = _original_paths(portfolio, members)
    expected = {*package.CORE_MEMBERS, *sources.values()}
    unexpected = (set(members) | (set(archive.namelist()) - {package.MANIFEST})) - expected
    if unexpected:
        path = min(unexpected)
        raise _invalid(f"Unexpected handoff member: {path}.", path=path)
    for path, entry in members.items():
        if path not in {package.DECISION, package.PORTFOLIO}:
            _verify_member(archive, path, entry)
    links = _relative_links(portfolio, sources)

    original = archive.read(gdd_path)
    design = archive.read(package.DESIGN)
    if package.readable_design(original, members[gdd_path]["encoding"]) != design:
        raise _invalid("The UTF-8 design does not reproduce the original GDD.", path=package.DESIGN, role="readable_design")
    if member is not None:
        package.validate_member_path(member)
        entry = members.get(member, {"role": "manifest"} if member == package.MANIFEST else None)
        if entry is None:
            raise _invalid(f"No handoff member named {member}.", path=member, code="unknown_handoff_member")
        return {"status": "verified", "confirmation_id": decision["confirmation_id"], "member": {
            "path": member, **entry, "content_base64": b64encode(archive.read(member)).decode("ascii"),
        }}
    return {"status": "verified", "decision": decision, "portfolio": portfolio, "members": members,
            "source_members": sources, "original_gdd": gdd_path, "relative_links": links,
            "design": {"path": package.DESIGN, "text": design.decode("utf-8")}}


def run(args):
    try:
        with ZipFile(args.path) as archive:
            return _inspect(archive, args.member)
    except OSError as error:
        raise ProjectError("handoff_file_io", "Could not read the selected handoff ZIP.", args.path) from error
    except (BadZipFile, EOFError, RuntimeError) as error:
        raise _invalid("The selected handoff is not a complete supported ZIP.") from error
    except (AttributeError, IndexError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise _invalid("The handoff has malformed portfolio or material data.") from error
