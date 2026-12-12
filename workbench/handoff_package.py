"""Build the portable, deterministic H1 handoff (E05.2, AD-5, ADR-0032)."""

from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile, ZipInfo

from .handoff_snapshot import canonical_portfolio
from .intake import decode_design_text
from .paths import ProjectError, validate_name


VERSION = 1
MANIFEST = "manifest.json"
DECISION = "decision.json"
PORTFOLIO = "portfolio.json"
GUIDE = "README.md"
DESIGN = "design.md"
MEDIA_TYPE = "application/zip"
CORE_MEMBERS = {
    DECISION: ("decision", "utf-8"), PORTFOLIO: ("portfolio", "utf-8"),
    GUIDE: ("guide", "utf-8"), DESIGN: ("readable_design", "utf-8"),
}
DECISION_FIELDS = (
    "status", "workspace_id", "project_id", "project_name", "project_revision", "source",
    "confirmation_id", "review_id", "snapshot_id", "creator", "confirmed_utc",
)


def validate_member_path(path):
    if not isinstance(path, str):
        raise ProjectError("invalid_handoff_path", "Handoff member names must be relative paths.")
    try:
        for part in path.split("/"):
            validate_name(part)
    except ProjectError as error:
        raise ProjectError("invalid_handoff_path", f"Invalid relative handoff member: {path!r}.") from error


def unique_member_paths(paths):
    # Catch case-collisions and file-as-directory conflicts on Windows and off it.
    seen, directories = set(), set()
    for path in paths:
        validate_member_path(path)
        key = path.casefold()
        parts = key.split("/")
        parents = {"/".join(parts[:end]) for end in range(1, len(parts))}
        if key in seen or key in directories or parents & seen:
            raise ProjectError("duplicate_handoff_member", f"Conflicting handoff member: {path!r}.")
        seen.add(key)
        directories.update(parents)


def original_path(role, name):
    validate_member_path(name)
    prefix = "native-ux" if role == "native_ux" else "originals"
    return f"{prefix}/{name}"


def original_paths(originals):
    keys = tuple(originals)
    paths = {key: original_path(*key) for key in keys}
    try:
        unique_member_paths([MANIFEST, *CORE_MEMBERS, *paths.values()])
    except ProjectError as error:
        if error.code != "duplicate_handoff_member":
            raise
        # An imported design name can also name an on-disk attachment directory.
        # Keep the project name in the manifest and use separate portable archive slots.
        paths = {key: f"materials/{index:03d}/{key[1].rsplit('/', 1)[-1]}"
                 for index, key in enumerate(sorted(keys), 1)}
    return paths


def json_bytes(value):
    return (canonical_portfolio(value) + "\n").encode("utf-8")


def describe(role, encoding, payload, **fields):
    return {"role": role, "encoding": encoding, "size_bytes": len(payload),
            "sha256": sha256(payload).hexdigest(), **fields}


def readable_design(original, encoding):
    if encoding == "utf-8":
        return original.decode("utf-8").encode("utf-8")
    text, detected = decode_design_text(original)
    if detected != encoding:
        raise ProjectError("invalid_confirmation_original", "The confirmed GDD encoding could not be verified.")
    return text.encode("utf-8")


def _guide(decision, original, members):
    material_paths = "\n".join(f"- `{path}` ({member['role']})" for path, member in sorted(members.items())
                               if "original_name" in member)
    links = ("Resolve design attachment paths relative to the original GDD.\n\n"
             if original.startswith("originals/") else
             "Use the manifest or the inspect-handoff link index to resolve original names to archive members.\n\n")
    return (
        "# Local 01 H1 handoff\n\n"
        f"- Confirmation: `{decision['confirmation_id']}`\n"
        f"- Review snapshot: `{decision['snapshot_id']}`\n"
        f"- Project revision: {decision['project_revision']}\n"
        f"- Source revision: {decision['source']['revision']}\n"
        f"- Confirmed UTC: {decision['confirmed_utc']}\n\n"
        f"Read `{DESIGN}` for the UTF-8 design and `{original}` for the exact original bytes. "
        f"{links}"
        f"Read `{DECISION}` for the recorded creator and decision, and `{PORTFOLIO}` "
        "for the selected design evidence, provenance, rule tables, and review dispositions. "
        f"Use `{MANIFEST}` to look up a source ID and verify its archive path and digest.\n\n"
        f"## Original materials\n\n{material_paths}\n"
    ).encode("utf-8")


def build(receipt, snapshot, originals):
    decision = {"version": VERSION, **{field: receipt[field] for field in DECISION_FIELDS}}
    portfolio = snapshot
    direction = snapshot["direction"]
    if direction["ux"] is not None:
        # The receiving project needs artifact provenance, not a native history handle.
        ux = {field: value for field, value in direction["ux"].items() if field != "session_id"}
        portfolio = {**snapshot, "direction": {**direction, "ux": ux}}

    paths = original_paths((item["kind"], item["name"]) for item in originals)
    records = [(paths[(item["kind"], item["name"])], item) for item in originals]
    members, payloads = {}, {}
    for path, item in records:
        data = item["original"]
        members[path] = describe(item["kind"], item["encoding"], data, original_name=item["name"],
                                 source_id=item["source_id"])
        payloads[path] = data

    primary, = [(path, item) for path, item in records if item["kind"] == "gdd"]
    payloads[DECISION] = json_bytes(decision)
    payloads[PORTFOLIO] = json_bytes(portfolio)
    payloads[DESIGN] = readable_design(primary[1]["original"], primary[1]["encoding"])
    payloads[GUIDE] = _guide(decision, primary[0], members)
    members.update({path: describe(role, encoding, payloads[path]) for path, (role, encoding) in CORE_MEMBERS.items()})
    payloads[MANIFEST] = json_bytes({"version": VERSION, "confirmation_id": decision["confirmation_id"],
                                     "snapshot_id": decision["snapshot_id"], "members": members})
    buffer = BytesIO()
    # Explicit metadata and stored bytes keep the archive stable between hosts and runs.
    with ZipFile(buffer, "w") as archive:
        for path, data in sorted(payloads.items()):
            entry = ZipInfo(path)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return buffer.getvalue()
