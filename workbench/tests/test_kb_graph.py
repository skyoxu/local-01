"""ADR-0053. Graph candidates must remain scoped, non-authoritative and optional."""

from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from workbench import kb_graph as graph

ROOT = Path(__file__).resolve().parents[3] / "local04"
PARTS = [dict(group=str(i), lines=[i+1], text=t, facts=[str(i)]) for i, t in enumerate(
    ["背包满时不入包", "Each turret recovers independently", "work:Inside", "All turrets share a cooldown"])]


class CandidateTests(TestCase):
    def test_verified_only(self):
        item = dict(id="x", status="explicit", evidence_status="verified", sources=[dict(line=1, excerpt="Keep")])
        group = dict(id="a", title="Generated", facts=[item, dict(item, evidence_status="withdrawn",
                                                               sources=[dict(line=2, excerpt="Skip")])])
        self.assertEqual(graph.segments([group], "Keep\nSkip"), [dict(text="Keep", lines=[1], group="a", facts=["x"])])

    def test_unrelated_statements_do_not_change_the_match(self):
        facts = [dict(id=str(i), status="explicit", evidence_status="verified", sources=[dict(line=i, excerpt=q)])
                 for i, q in [(1,"Get a clue"), (3,"背包满时不入包")]]
        parts = graph.segments([dict(id="a", facts=facts)], "Get a clue\n\n背包满时不入包")
        self.assertEqual([p["lines"] for p in parts], [[1], [3]])

    def test_same_line_different_claims(self):
        facts = [dict(id=k, status="explicit", evidence_status="verified", sources=[dict(line=1, excerpt=q)])
                 for k, q in [("a", "draw"), ("b", "discard"), ("c", "draw")]]
        parts = graph.segments([dict(id="a", facts=facts)], "draw then discard")
        self.assertEqual([p["facts"] for p in parts], [["a","c"], ["b"]])

    def test_unavailable(self):
        with patch.dict("os.environ", LOCAL01_KB_ROOT=""):
            self.assertEqual(graph.lookup(PARTS, 0), {"status":"not_configured"})
            self.assertEqual(graph.lookup(PARTS, 4), {"status":"invalid_request"})
        with patch.dict("os.environ", LOCAL01_KB_ROOT=str(ROOT.parent)), patch.object(
                graph.io, "load", return_value=b'{"mode":"evaluation"}'), patch.object(graph.io, "call") as child:
            self.assertEqual(graph.lookup(PARTS, 0), {"status":"isolation_failed"})
            child.assert_not_called()

    def test_only_direct_supports(self):
        view = dict(edges=[dict(kind=kind, **{"from":"m", "to":key})
                           for kind,key in (("supports","a"),("supports","b"),("detail","c"))])
        entry = dict(title="M", sha256="h", abilities=[dict(ref=k,title=k) for k in "abc"])
        hit = dict(ref="m", entry=entry, basis="behavior", relation="related", matched="label")
        proof = dict(strength="strong", reason="candidate")
        rows = [dict(matches=[hit]*2)]
        raw = [dict(matches=[dict(comparison=proof), dict(comparison=dict(proof,strength="reference"))])]
        edges = graph._map(view, PARTS[:1], rows, raw)
        self.assertEqual(len(edges), 1)
        self.assertEqual([a["ref"] for a in edges[0]["abilities"]], ["a","b"])

    @skipUnless((ROOT/graph.PACK/"bundle.zip").is_file(), "requires frozen author package")
    def test_native_batch(self):
        with patch.dict("os.environ", LOCAL01_KB_ROOT=str(ROOT)):
            result = graph.lookup(PARTS, 0)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["snapshot_id"], graph.SNAPSHOT)
        self.assertEqual(result["scanned"], 4)
        self.assertEqual({e["group"] for e in result["edges"]}, {"0","1"})
        self.assertIn("inventory.reject_full@0.1.0", [a["ref"] for e in result["edges"] for a in e["abilities"]])
