"""ADR-0053. Fixed Local 04 releases. No live index, scoring mode or shared query cache."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from . import kb_reader_io as io
from .kb_reader_io import Failure, require


_BASE = dict(catalog_version=io.CATALOG, snapshot_id=io.SNAPSHOT,
             sources_sha256="4c96466ea3268b21184fe89d329d7e29caae0c4d845b00a16668d9ea60f6a903")
AUTHOR = dict(_BASE, mode="author",
              filter_sha256="aca1442875f6f0b234bcdb945f8f09c7579494bde43366747ac1f18262304e98",
              index_sha256="0b436b6886f747cd5a08c297573d6716b61e844a049425c334944c73d978e683",
              view_sha256="2fc8e4a91c163838a9ec179a357ac2000f028f9e94a21988f3dd2efaa2499373",
              zip_sha256="47e5473d6ead4b3fb3f6372f2a205c4284a01b486a0c99dc0180665516d6af1f")
EVALUATION = dict(_BASE, mode="evaluation",
                  filter_sha256="030a1f9b803e960edee7378bf4711bf1066a7e12017dd9f05191829db32a7f5b",
                  index_sha256="dd44b8365c1c5215398bc6e48c440d3b04c7293c245a819cf85997e094906cb1",
                  view_sha256="da977e8e9a3111fa2617682b61ca1aa077eff2784b20f42beda49573633f057d",
                  zip_sha256="dd54886eef4b75e29a4326d3c78704f388d3d35a44573b2bc9d78d630eba98d0")
_READER = "4a7bdada2fc913c98383968361f4874b290a24d9fbb320656661c37a4869c9bc"
_RELEASE = "logs/kb/gdd-v1/a2z100/release/"
_EXIT = dict(io.EXIT, batch=0, snapshot_corrupt=3, isolation_failed=6, reader_error=7)
_META = ("mode", "snapshot_id", "catalog_version", "index_sha256", "filter_sha256", "sources_sha256")
_FIELDS = {"score", "matched", "comparison", "reasons"}


def _load(root, pin):
    if pin is EVALUATION:
        receipt, bundle = _RELEASE+"evaluation.receipt.json", _RELEASE+"evaluation.zip"
    else:
        receipt, bundle = "kb/gdd/frozen/author.receipt.json", "logs/kb/gdd-v1/bundles/author.zip"
    try:
        actual = io.parse(io.load(root, receipt, 4096, "isolation_failed"))
    except Failure as exc:
        raise Failure("isolation_failed") from exc
    require(actual == pin, "isolation_failed")
    data = io.load(root, bundle, 8*1024*1024, "snapshot_corrupt")
    require(sha256(data).hexdigest() == pin["zip_sha256"], "snapshot_corrupt")
    return data


def _id(item):
    name = item.get("id") if isinstance(item, dict) else None
    return name if isinstance(name, str) and 0 < len(name) <= 160 and name.strip() == name else None


def _request(item, pin):
    require(_id(item), "invalid_request")
    require(not set(item).intersection((*_META, "schema", "view_sha256", "zip_sha256")), "isolation_failed")
    command = item.get("command")
    if command == "batch":
        require(set(item) == {"command", "id", "items"}, "invalid_request")
        items = item["items"]
        require(isinstance(items, list) and 1 <= len(items) <= 32, "invalid_request")
        ids = [_id(sub) for sub in items if _id(sub)]
        require(len(ids) == len(set(ids)), "invalid_request")
        for sub in items:
            if isinstance(sub, dict):
                require(not set(sub).intersection((*_META, "schema", "view_sha256", "zip_sha256")),
                        "isolation_failed")
    else:
        require(command in ("open", "query"), "invalid_request")
    return dict(item, schema="local-gdd.request.v1", mode=pin["mode"], snapshot_id=pin["snapshot_id"],
                filter_sha256=pin["filter_sha256"])


def _single(item, result, rows):
    require(result["id"] == _id(item))
    status = result["status"]
    if status == "invalid_request":
        require(set(result) == {"id", "status"})
        return
    require(result["id"])
    if item.get("command") == "query":
        require(status in io.QUERY and type(result["searched"]) is int)
        require(set(result) == {"id", "status", "searched", "truncated", "candidates"})
        kind = item.get("kind", "all")
        require(kind in ("all", "material", "capability"))
        count = len(rows) if kind == "all" else sum(row["kind"] == kind for row in rows.values())
        require(result["searched"] == count and count > 0)
        candidates = io.check_hits(result, item.get("limit", 10))
        require(len({row["key"] for row in candidates}) == len(candidates))
        for row in candidates:
            require(item.get("kind", "all") in ("all", row["kind"]))
            require({k: v for k, v in row.items() if k not in _FIELDS} == rows.get(row["key"]))
            require(row["comparison"] in ("equivalent", "different_effect", "related", "insufficient"))
            require(type(row["score"]) is int and isinstance(row["matched"], list))
            require(isinstance(row["reasons"], list) and row["reasons"])
    else:
        require(item.get("command") == "open")
        if status == "ok":
            require(set(result) == {"id", "status", "entry", "body"})
            entry = result["entry"]
            require(entry == rows.get(item["key"]) and entry["key"] == item["key"])
            require(sha256(result["body"].encode()).hexdigest() == entry["sha256"], "snapshot_corrupt")
        else:
            require(set(result) == {"id", "status"})
            require(status in ("id_missing", "version_missing", "unavailable", "snapshot_corrupt"))


def _verify(result, code, item, pin, rows):
    status = result["status"]
    require(result["schema"] == "local-gdd.result.v1" and _EXIT.get(status) == code)
    require(result["mode"] == pin["mode"], "isolation_failed")
    require(type(result["elapsed_us"]) is int and result["elapsed_us"] >= 0)
    minimal = set(result) == {"schema", "id", "mode", "status", "elapsed_us"}
    if status == "reader_error":
        require(minimal and result["id"] is None)
        raise Failure(status)
    require(result["id"] == item["id"])
    if minimal and status in ("unavailable", "no_catalog", "snapshot_corrupt", "isolation_failed"):
        raise Failure(status)
    require(all(result.get(k) == pin[k] for k in _META), "isolation_failed")
    row = {k: v for k, v in result.items() if k not in (*_META, "schema", "elapsed_us")}
    if status in ("snapshot_missing", "snapshot_corrupt", "isolation_failed"):
        require(set(row) == {"id", "status"})
        raise Failure(status)
    if item["command"] == "batch":
        require(status == "batch" and set(row) == {"id", "status", "items"})
        require(isinstance(row["items"], list) and len(row["items"]) == len(item["items"]))
        for sub, answer in zip(item["items"], row["items"], strict=True):
            _single(sub, answer, rows)
    else:
        _single(item, row, rows)
    return result


class _View:
    """Only materialize fixed names and content hashes from a verified package."""

    def __init__(self, archive, directory, pin):
        self.archive, self.directory, self.pin = archive, directory, pin
        reader, raw = archive.read("read_view.py"), archive.read("view.json")
        require(sha256(reader).hexdigest() == _READER, "reader_corrupt")
        require(sha256(raw).hexdigest() == pin["view_sha256"], "snapshot_corrupt")
        view = io.parse(raw)
        require(all(view.get(k) == pin[k] for k in _META), "isolation_failed")
        self.rows = {r["key"]: r for r in view["rows"]}
        allowed = {"gdi", "ogm", "glb", "genres"}
        if pin is AUTHOR:
            allowed.add("a2z")
        require(len(self.rows) == (2284 if pin is AUTHOR else 2183), "isolation_failed")
        require({r["source"] for r in self.rows.values()} == allowed, "isolation_failed")
        (directory / "read_view.py").write_bytes(reader)
        (directory / "view.json").write_bytes(raw)
        (directory / "objects").mkdir()
        self.argv = ["read_view.py", "--mode", pin["mode"], "--view-sha256", pin["view_sha256"]]

    def _prepare(self, item):
        if not isinstance(item, dict) or item.get("command") != "open" or not isinstance(item.get("key"), str):
            return
        entry = self.rows.get(item["key"])
        if entry:
            digest = entry["sha256"]
            name = "objects/"+digest
            data = self.archive.read(name)
            require(sha256(data).hexdigest() == digest, "snapshot_corrupt")
            target = self.directory / name
            if not target.exists():
                with target.open("xb") as stream:
                    stream.write(data)

    def __call__(self, item, *, cancel=None):
        request = _request(item, self.pin)
        for sub in (item["items"] if item["command"] == "batch" else [item]):
            self._prepare(sub)
        require(sha256(io.load(self.directory, "read_view.py", 65536, "reader_corrupt")).hexdigest() == _READER,
                "reader_corrupt")
        result, code = io.call(self.directory, self.argv, request, cancel)
        return _verify(result, code, item, self.pin, self.rows)


@contextmanager
def _view(root, pin):
    data = _load(io.root(root), pin)
    with TemporaryDirectory(prefix="local01-view-") as temp, ZipFile(BytesIO(data)) as archive:
        yield _View(archive, Path(temp), pin)


def evaluation_view(root):
    """Trusted coordinator only. Reuse the approved view, never results, across serial reads."""
    return _view(root, EVALUATION)


def read(item, evaluation, root, cancel):
    require(type(evaluation) is bool, "invalid_request")
    pin = EVALUATION if evaluation else AUTHOR
    _request(item, pin)
    try:
        with _view(root, pin) as view:
            return view(item, cancel=cancel)
    except BadZipFile as exc:
        raise Failure("snapshot_corrupt") from exc
