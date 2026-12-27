"""ADR-0053. Graph candidates must remain scoped, non-authoritative and optional."""

from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from workbench import kb_capabilities as kb, kb_graph as graph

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

    @skipUnless((ROOT/kb.PACK/"bundle.zip").is_file(), "requires frozen author package")
    def test_native_batch(self):
        with patch.dict("os.environ", LOCAL01_KB_ROOT=str(ROOT)):
            result = graph.lookup(PARTS, 0)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["snapshot_id"], kb.SNAPSHOT)
        self.assertEqual(result["scanned"], 4)
        self.assertEqual({e["group"] for e in result["edges"]}, {"0","1"})
        self.assertIn("inventory.reject_full@0.1.0", [a["ref"] for e in result["edges"] for a in e["abilities"]])

    def test_localized_hints_require_direct_catalog_support_and_positive_evidence(self):
        ref = "definition.g:card-draw-hand-management@0.1.0"
        key = "card.hand@0.1.0"
        view = dict(nodes={ref: dict(level="L2", title="Draw", sha256="hash"),
                           key: dict(level="L1", title="Hand management")},
                    edges=[{"kind":"supports", "from":ref, "to":key}])

        def match(text):
            return graph._map(view, [dict(PARTS[0], text=text)], [dict(matches=[])], [dict(matches=[])])

        edge, = match("回合开始抽 5 张牌进入手牌")
        self.assertEqual(edge["abilities"], [dict(ref=key, title="Hand management")])
        self.assertTrue(edge["candidate_only"])
        self.assertEqual(edge["basis"], "localized")
        for text in ["本轮不能抽牌", "抽牌堆", "手牌", "选一张牌", "不采用抽牌"]:
            self.assertEqual(match(text), [])
        view["edges"].clear()
        self.assertEqual(match("抽牌"), [])

    def test_localized_hints_respect_line_boundaries(self):
        hints = graph.localized.hints
        draw = ("definition.g:card-draw-hand-management@0.1.0", "抽一张牌")
        for boundary in ("\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"):
            with self.subTest(boundary=repr(boundary)):
                self.assertEqual(list(hints("玩家抽" + boundary + "一张牌。")), [])
                self.assertEqual(list(hints("奖励" + boundary + "三选一")), [])
                self.assertEqual(list(hints("不能抽一张牌" + boundary + "玩家抽一张牌。")), [draw])
                self.assertEqual(list(hints("玩家抽一张牌" + boundary + "不能抽一张牌。")), [draw])
        self.assertEqual(list(hints("玩家抽\u2028\u2028一张牌。")), [])
        self.assertEqual(list(hints("玩家 **抽**\t_一_　张牌。")), [draw])
        self.assertEqual(list(hints("玩家不 **能** 抽一张牌。")), [])

    def test_catalog_disagreement_and_shared_block_alias(self):
        texts = ["每次防御获得4点格挡", "在完美格挡窗口内招架"]
        self.assertEqual([graph.localized.ambiguous("Parry", "格挡", text) for text in texts], [True, False])
        self.assertFalse(graph.localized.ambiguous("Block", "格挡", texts[0]))
        self.assertTrue(graph.localized.ambiguous("Shield", "格挡", texts[0]))

    @skipUnless((ROOT/kb.PACK/"bundle.zip").is_file(), "requires frozen author package")
    def test_chinese_verbs_find_supported_english_candidates(self):
        parts = [dict(PARTS[0], group=str(i), text=t) for i,t in enumerate([
            "从抽牌堆抽五张牌进入手牌", "选一张加入牌组", "敌方生命值降至0", "三选一奖励", "格挡"])]
        with patch.dict("os.environ", LOCAL01_KB_ROOT=str(ROOT)):
            result = graph.lookup(parts, 0)
        self.assertEqual(result["status"], "ok")
        for i,title in enumerate(["Hand management","Deck building","Health management","Upgrade choice","Block"]):
            names = {a["title"] for e in result["edges"] if e["group"]==str(i) for a in e["abilities"]}
            self.assertIn(title, names)
            self.assertNotIn("Parry", names)
