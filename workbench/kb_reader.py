"""ADR-0053. Read-only, opt-in Local 04 adapter. Never use during first extraction."""

from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import kb_reader_io as io
from .kb_reader_io import SNAPSHOT, require


# Local 04 main@2842fbe3. Stage only the sealed CLI dependency closure, never adjacent bytecode.
_MODULES = "__init__ catalog compatibility contracts matching paths query reader reopen request result"
FILES = sorted(["tool/local_kb.py", *[f"tool/local_kb/{name}.py" for name in _MODULES.split()],
                *[f"contracts/local-kb-{name}.v1.schema.json" for name in ("request", "result", "entry", "catalog", "pointer")]])
_DIGEST = "ba8e4c5b80b9d2bcd5b4b5b533b262d9bbec4fdc9618d5bdc41fb9ca179f3a17"
_LAUNCH = "import runpy,sys;sys.path.append('tool');runpy.run_path('tool/local_kb.py',run_name='__main__')"
_REF = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*@(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def _stage(kb, directory):
    digest = sha256()
    for name in FILES:
        data = io.load(kb, name, 256*1024, "reader_corrupt")
        digest.update(name.encode()+b"\0"+sha256(data).digest())
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    require(digest.hexdigest() == _DIGEST, "reader_corrupt")


def _verify(result, code, request):
    status = result["status"]
    require(result["schema"] == "local-kb.result.v1" and io.EXIT.get(status) == code)
    require(result["command"] == request["command"] and result["request"] == request)
    scope = result["searched_scope"]
    require(result["snapshot_id"] == scope["snapshot_id"] and result["catalog_version"] == scope["catalog_version"])
    if status in ("snapshot_missing", "no_catalog"):
        require(result["snapshot_id"] is None and result["catalog_version"] is None)
        require(result["reason"] in (status, "snapshot_corrupt"))
        return result
    require(result["snapshot_id"] == request["snapshot"] and result["catalog_version"])
    if result["snapshot_id"] == SNAPSHOT:
        require(result["catalog_version"] == io.CATALOG)
    require(scope["kind"] == request["kind"])
    if request["command"] == "query":
        require(status in io.QUERY or status == "invalid_request")
        require(scope["scope"] == "public" and scope["include_retired"] is False and scope["filters"] == {})
        if status in io.QUERY:
            for row in io.check_hits(result, request["limit"]):
                require(row["kind"] in request["kind"] and _REF.fullmatch(row["ref"]) and row["reasons"])
                require(row["ref"] == row["id"]+"@"+row["version"] and row["lifecycle"] != "retired")
    elif status == "ok":
        entry = result["entry"]
        require(entry["ref"] == request["ref"] and entry["kind"] in request["kind"])
        require(entry["retired"] is (entry["lifecycle"] == "retired") and isinstance(entry["retired_dependencies"], list))
        require(entry["provenance"]["revision"] and entry["provenance"]["source"])
        require(all(re.fullmatch("[a-f0-9]{64}", digest) for digest in
                    [entry["entry_sha256"], *entry["files"].values()]))
    else:
        require(status in ("id_missing", "version_missing", "unavailable", "invalid_request"))
        require(status != "unavailable" or result["missing"])
    return result


def _read(kind, text, ref, snapshot, cancel):
    require(kind in ("visual-ref", "capability") and (text is None) != (ref is None), "invalid_request")
    require(isinstance(snapshot, str) and re.fullmatch("kbs-[a-f0-9]{16}", snapshot), "invalid_request")
    request = dict(kind=[kind], snapshot=snapshot)
    if ref is not None:
        require(isinstance(ref, str) and len(ref) <= 256 and _REF.fullmatch(ref), "invalid_request")
        request.update(command="open", ref=ref)
    else:
        require(isinstance(text, str) and text.strip() and len(text) <= 1024, "invalid_request")
        request.update(command="query", text=text, scope="public", include_retired=False, limit=20, filters={})
    kb = io.root() / "kb"
    require(not io._linked(kb.lstat()), "invalid_configuration")
    with TemporaryDirectory(prefix="local01-kb-") as directory:
        _stage(kb, Path(directory))
        args = ["-c", _LAUNCH, request["command"], "--request", "-", "--kb-root", str(kb)]
        result, code = io.call(directory, args, dict(schema="local-kb.request.v1", **request), cancel)
    return _verify(result, code, request)


def v1(*, kind="visual-ref", text=None, ref=None, snapshot=SNAPSHOT, cancel=None):
    return io.safe(lambda: _read(kind, text, ref, snapshot, cancel))



def gdd(item, *, evaluation=False, root=None, cancel=None):
    """Read a single query, open or batch. No release selectors in the caller's item."""
    from .kb_reader_gdd import read

    return io.safe(lambda: read(item, evaluation, root, cancel))
