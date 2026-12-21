"""ADR-0053. Exercise both sealed GDD releases, including full A2Z exclusion."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from workbench import kb_reader as reader, kb_reader_gdd as views, kb_reader_io as io


ROOT = Path(__file__).resolve().parents[3] / "local04"
PACK = dict(id="pack", command="query", text="背包满时不入包", limit=1)
SORT = dict(id="sort", command="query", text="bin_bit", kind="capability")
ALLOWED = dict(id="allowed", command="open", key="inventory.reject_full@0.1.0")
HIDDEN = dict(id="hidden", command="open", key="input.sort_side@0.1.0")
A2Z = dict(id="original", command="open", key="a2z:gdds/small/bin_bit.md")
BIG = dict(id="big", command="open", key="a2z:gdds/big/abyssal_chain.md")
BAD = dict(id="bad", command="query", text="")
MIXED = dict(id="mixed", command="batch", items=[PACK, ALLOWED, SORT, HIDDEN, A2Z, BIG, BAD])


class GuardTests(unittest.TestCase):
    def test_query_requires_exact_pinned_search_count(self):
        rows = {"a": dict(kind="capability"), "b": dict(kind="material"), "c": dict(kind="material")}
        for kind, expected in [("all", 3), ("capability", 1), ("material", 2)]:
            item = dict(SORT, kind=kind)
            result = dict(id=item["id"], status="zero_hit", searched=expected, candidates=[], truncated=False)
            views._single(item, result, rows)
            for count in (-1, 0, True, expected + 1, expected - 1):
                with self.subTest(kind=kind, count=count), self.assertRaises(io.Failure):
                    views._single(item, dict(result, searched=count), rows)

    def test_exact_native_view_and_reader_failures(self):
        base = dict(schema="local-gdd.result.v1", mode="evaluation", elapsed_us=2)
        meta = {k: views.EVALUATION[k] for k in views._META}

        def status(envelope, code):
            return io.safe(lambda: views._verify(envelope, code, SORT, views.EVALUATION, {}))["status"]
        for error, code, identity in [("reader_error", 7, None), ("unavailable", 4, SORT["id"])]:
            native = dict(base, status=error, id=identity)
            self.assertEqual(status(native, code), error)
            for invalid in (dict(id="foreign"), dict(id=SORT["id"] if identity is None else None),
                            dict(candidates=[]), dict(mode="author"), dict(elapsed_us=False),
                            dict(snapshot_id="wrong"), dict(elapsed_us=-1), dict(schema="invalid")):
                self.assertIn(status(dict(native, **invalid), code), ("invalid_result", "isolation_failed"))
            self.assertEqual(status(native, 0), "invalid_result")
        success = dict(base, status="zero_hit", id=SORT["id"], candidates=[], searched=1, truncated=False)
        self.assertEqual(status(success, 0), "isolation_failed")
        self.assertEqual(status(dict(success, **meta, id=None), 0), "invalid_result")
        native_open = dict(base, **meta, status="unavailable", id=ALLOWED["id"])
        self.assertEqual(views._verify(native_open, 4, ALLOWED, views.EVALUATION, {}), native_open)

    def test_cannot_switch_mode_or_oversize(self):
        with patch.dict(os.environ, LOCAL01_KB_ROOT=""):
            self.assertEqual(reader.gdd(PACK)["status"], "not_configured")
            for field in ("mode", "filter_sha256", "snapshot_id", "schema", "view_sha256"):
                changed = dict(PACK, **{field: "scoring"})
                for req in [changed, dict(MIXED, items=[changed])]:
                    self.assertEqual(reader.gdd(req)["status"], "isolation_failed")
        for items in [[], [PACK, PACK], [dict(PACK, id=str(i)) for i in range(33)]]:
            self.assertEqual(reader.gdd(dict(MIXED, items=items))["status"], "invalid_request")
        self.assertEqual(reader.gdd(PACK, evaluation="false")["status"], "invalid_request")

    def test_fixed_release_receipt_per_mode(self):
        for pin, other in ((views.AUTHOR, views.EVALUATION), (views.EVALUATION, views.AUTHOR)):
            with self.subTest(mode=pin["mode"]), patch.object(io, "load", return_value=io.encode(other)) as load:
                with self.assertRaisesRegex(io.Failure, "isolation_failed"):
                    views._load(ROOT, pin)
                load.assert_called_once_with(ROOT, f"kb/releases/gdd-v1/{pin['mode']}/receipt.json",
                                             4096, "isolation_failed")

    def test_missing_or_wrong_evaluation_release_never_uses_author_mode(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / "kb/releases/gdd-v1/evaluation"
            folder.mkdir(parents=True)
            receipt, bundle = folder / "receipt.json", folder / "bundle.zip"

            def read():
                return reader.gdd(PACK, root=root, evaluation=True)["status"]

            with patch.object(io, "call", side_effect=AssertionError):
                self.assertEqual(read(), "no_catalog")
                for data in [b"{", io.encode(views.AUTHOR),
                             io.encode(dict(views.EVALUATION, filter_sha256="0"*64))]:
                    receipt.write_bytes(data)
                    self.assertEqual(read(), "isolation_failed")
                receipt.write_bytes(io.encode(views.EVALUATION))
                self.assertEqual(read(), "no_catalog")
                bundle.write_bytes(b"not a release")
                self.assertEqual(read(), "snapshot_corrupt")


@unittest.skipUnless((ROOT / "kb/releases/gdd-v1/evaluation/bundle.zip").is_file(), "Full exclusion release required")
class ReleaseTests(unittest.TestCase):
    def test_warm_author_excluded_then_reopen_author(self):
        result = reader.gdd(MIXED, root=ROOT)
        self.assertEqual(result["status"], "batch")
        self.assertEqual([row["status"] for row in result["items"]],
                         ["multiple", "ok", "hit", "ok", "ok", "ok", "invalid_request"])
        self.assertTrue(result["items"][0]["truncated"])
        self.assertEqual(result["items"][2]["candidates"][0]["key"], HIDDEN["key"])
        with views.evaluation_view(ROOT) as read:
            result = read(MIXED)
            self.assertEqual(result["status"], "batch")
            self.assertEqual([row["status"] for row in result["items"]],
                             ["multiple", "ok", "zero_hit", "id_missing", "id_missing", "id_missing", "invalid_request"])
            self.assertTrue(result["items"][0]["truncated"])
            self.assertEqual(result["items"][1]["entry"]["key"], ALLOWED["key"])
            for item, expected in zip(MIXED["items"], result["items"], strict=True):
                one = read(item)
                self.assertEqual({k: one[k] for k in expected}, expected)
                for field in views._META:
                    self.assertEqual(one[field], result[field])
        self.assertEqual(reader.gdd(HIDDEN, root=ROOT)["status"], "ok")

    def test_author_example_and_reopen_each_source(self):
        src = ROOT / "kb/gdd/examples"
        request = json.loads((src / "author-request.json").read_bytes())
        expected = json.loads((src / "author-expected.json").read_bytes())
        item = {k: request[k] for k in ("id", "command", "items")}
        with views._view(ROOT, views.AUTHOR) as read:
            actual = read(item)
            self.assertGreaterEqual(actual.pop("elapsed_us"), 0)
            self.assertEqual(actual, expected)
            keys = {r["source"]: r["key"] for r in read.rows.values() if r["kind"] == "material"}
            self.assertEqual(set(keys), {"a2z", "gdi", "glb", "ogm", "genres"})
            items = [dict(command="open", id=name, key=key) for name, key in keys.items()]
            for row in read(dict(MIXED, items=items))["items"]:
                self.assertEqual(row["entry"]["source"], row["id"])
                self.assertEqual(sha256(row["body"].encode()).hexdigest(), row["entry"]["sha256"])
            for query, result in zip(item["items"], expected["items"], strict=True):
                one = read(query)
                self.assertEqual({k: one[k] for k in result}, result)
            partial = read(dict(MIXED, items=[PACK, {}, None, BAD, dict(HIDDEN, key="input.sort_side@0.1.1")]))
            self.assertEqual([r["status"] for r in partial["items"]],
                             ["multiple", "invalid_request", "invalid_request", "invalid_request", "version_missing"])

    def test_bounded_batch_filter_mode_and_view(self):
        with views.evaluation_view(ROOT) as read:
            batch = dict(MIXED, items=[dict(PACK, id=f"x{i}") for i in range(32)])
            self.assertEqual([r["id"] for r in read(batch)["items"]], [f"x{i}" for i in range(32)])
            request = views._request(MIXED, views.EVALUATION)
            for change in [dict(mode="author"), dict(filter_sha256="0"*64)]:
                result, code = io.call(read.directory, read.argv, dict(request, **change))
                self.assertEqual((result["status"], code), ("isolation_failed", 6))
                self.assertNotIn("items", result)
            stop = Event()
            stop.set()
            with self.assertRaisesRegex(io.Failure, "cancelled"):
                read(PACK, cancel=stop)
            (read.directory / "view.json").write_bytes(b"{}")
            with self.assertRaisesRegex(io.Failure, "snapshot_corrupt"):
                read(PACK)
            (read.directory / "read_view.py").write_bytes(b"")
            with self.assertRaisesRegex(io.Failure, "reader_corrupt"):
                read(PACK)

    def test_bad_result_envelope_order_member_and_body(self):
        with views.evaluation_view(ROOT) as read:
            original = read(MIXED)

            def reject(mutator, code=0):
                response = deepcopy(original)
                mutator(response)
                with patch.object(io, "call", return_value=(response, code)):
                    self.assertIn(io.safe(lambda: read(MIXED))["status"],
                                  ("invalid_result", "isolation_failed", "snapshot_corrupt"))

            for field in (*views._META, "schema", "id"):
                reject(lambda r: r.update({field: "wrong"}))
            reject(lambda r: None, code=4)
            reject(lambda r: r["items"].reverse())
            reject(lambda r: r["items"].pop())
            reject(lambda r: r["items"][1].update(body="different"))
            reject(lambda r: r["items"][0]["candidates"][0].update(source="a2z"))
            reject(lambda r: r["items"][0].update(status="hit"))
            reject(lambda r: r["items"][2].update(status="isolation_failed"))
            reject(lambda r: r["items"][2].update(searched=0))
            reject(lambda r: r["items"][2].update(searched=len(read.rows)))
