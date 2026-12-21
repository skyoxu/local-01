"""ADR-0053. No caller-selected files or evaluation modes."""
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from workbench import kb_capabilities as kb

ROOT = Path(__file__).resolve().parents[3]/"local04"
QUERIES = [dict(text=t,lines=[n]) for n,t in enumerate(
    ["背包满时不入包", "Each turret recovers independently", "zxunseen477123"],1)]


class ReaderTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ",LOCAL01_KB_ROOT=str(ROOT)))

    def test_author_catalog_is_pinned_to_v26(self):
        self.assertEqual(kb.PACK, "kb/releases/v2.6/author/")
        self.assertEqual(kb.SNAPSHOT, "kbc-365d668d7e98551589fe43b8")
        self.assertEqual(kb.VERSION, "2026.12.6")

    def test_reject_evaluation_receipt_before_opening_bundle(self):
        with patch.object(kb.io, "load", return_value=b'{"mode":"evaluation"}') as load, \
                patch.object(kb.io, "call") as child:
            self.assertEqual(kb.lookup(QUERIES), dict(status="isolation_failed"))
            load.assert_called_once_with(ROOT, "kb/releases/v2.6/author/receipt.json", 32768, "isolation_failed")
            child.assert_not_called()

    def test_no_fallback_or_truncation(self):
        with patch.object(kb.io,"call") as child:
            with patch.dict("os.environ",LOCAL01_KB_ROOT=""):
                self.assertEqual(kb.lookup(QUERIES),dict(status="not_configured"))
            self.assertEqual(kb.lookup(QUERIES*11),dict(status="group_limit"))
            child.assert_not_called()

    @skipUnless((ROOT/kb.PACK/"bundle.zip").is_file(),"requires author package")
    def test_author_pins_and_native_result(self):
        with patch.object(kb.io,"call", wraps=kb.io.call) as native:
            r = kb.lookup(QUERIES)
            self.assertIn(r["status"], ("hit","multiple"),r)
            self.assertEqual(native.call_count,1)
            self.assertEqual(r["snapshot_id"],kb.SNAPSHOT)
            self.assertEqual(r["catalog_version"],kb.VERSION)
            self.assertEqual(r["segments"],QUERIES)
            self.assertTrue(any(a["ref"]=="inventory.reject_full@0.1.0"
                                for m in r["candidates"] for a in m["abilities"]))
            self.assertTrue(any(h["relation"]=="equivalent" and h["segment"]==1
                                for m in r["candidates"] for h in m["hits"]))
            self.assertTrue(all(h["segment"]!=2 for m in r["candidates"] for h in m["hits"]))
            self.assertTrue(all(m["sources"][0]["revision"] for m in r["candidates"]))

    @skipUnless((ROOT/kb.PACK/"bundle.zip").is_file(),"requires author package")
    def test_body_is_not_an_explicit_game_lookup(self):
        result = kb.lookup([dict(text=t,lines=[i]) for i,t in enumerate(
            ["work:Inside","Keep the control inside the panel.","Run the ledger check when a run ends.",
             "Draw a dot at the center of each icon."],1)])
        self.assertEqual(result["status"],"zero_hit",result)
        self.assertGreater(result["suppressed"],0)
        self.assertEqual(result["candidates"],[])

    @skipUnless((ROOT/kb.PACK/"bundle.zip").is_file(),"requires author package")
    def test_independent_lines_retain_polarity(self):
        from workbench.kb_group import chunks
        parts = chunks("",[[dict(line=1,excerpt="No bonus is granted")],
                           [dict(line=2,excerpt="Poison inflicts damage over time, removing health every second.")]])
        self.assertEqual(len(parts),1)
        self.assertIn("\n",parts[0]["text"])
        data = kb.lookup(parts)
        self.assertIn("definition.o:damage_over_time@0.1.0",[x["ref"] for x in data["candidates"]])

    def test_reject_wrong_scope_and_missing_rows(self):
        view = dict(mode="author",snapshot_id="s",filter_sha256="z",catalog_version="v")
        for changed in [dict(mode="evaluation"),dict(snapshot_id="x"),dict(filter_sha256="x"),{}]:
            with self.assertRaises(kb.io.Failure):
                kb._validate(view,QUERIES,dict(view,**changed,status="batch",items=[],
                                               schema="local-capability.result.v2"),0)
