"""ADR-0053. Coverage, provenance and cross-segment ranking."""
from unittest import TestCase
from workbench.kb_group import chunks, verified, combine
from workbench.kb_reader_io import Failure


def ref(quote, line=1):
    return dict(excerpt=quote, line=line)


class GroupTests(TestCase):
    def test_spill_and_repeat(self):
        self.assertEqual(chunks("Jump", [[ref("Space")], [ref("Jump")]])[0]["text"], "Space Jump")
        a, b, c = "甲"*700, "文"*500, "标记"
        self.assertEqual(chunks("机制", [[ref(a), ref(c,3)], [ref(b,2)], [ref(c,4)]]),
                         [dict(text="机制 "+a, lines=[1]), dict(text=b+"\n"+c+"\n"+c, lines=[2,3,4])])
        self.assertEqual(chunks("标题", [[ref("a"*1024)]]), [dict(text="a"*1024, lines=[1])])
        with self.assertRaises(Failure):
            chunks("", [[ref("a"*1025)]])

    def test_same_line_qualifier_stays_with_its_effect(self):
        data = chunks("group",[[ref("Do not")],[ref("run")],[ref("Other rule",3)]])
        self.assertEqual(data,[dict(text="group Do not run",lines=[1]), dict(text="Other rule",lines=[3])])

    def test_only_explicit_and_verified(self):
        f = dict(evidence_status="verified", status="explicit", sources=[ref("go")])
        g = dict(title="T", facts=[f, dict(f,status="inferred",sources=[ref("NO")]),
                                  dict(f,evidence_status="open",sources=[ref("NO")])])
        self.assertEqual(verified(g, "go"), [dict(text="T go", lines=[1])])
        with self.assertRaises(Failure):
            verified(g, "stop")
        with self.assertRaises(Failure):
            verified(dict(g,facts=g["facts"][1:]), "go")

    def test_distinct_references_round_robin_and_no_game_alias(self):
        parts = [dict(text=t, lines=[i+1]) for i,t in enumerate(["inside on board", "move"])]
        def hit(key, word, rel="related"):
            return dict(ref=key, matched=word, entry=dict(title=key), relation=rel,
                        basis="work" if key.startswith("map.") else "alias")
        a = hit("A", "board")
        rows = [dict(id="0", text=parts[0]["text"], total=3,
                     matches=[hit("map.inside/story@1", "inside"),a,hit("B","on")]),
                dict(id="1",text="move",total=2,matches=[hit("C","move"),hit("A","move","different_effect")])]
        data = combine(parts, rows, 2)
        self.assertEqual([e["ref"] for e in data["candidates"]], ["A","C"])
        self.assertEqual(data["suppressed"], 1)
        self.assertTrue(data["truncated"])
        self.assertEqual([h["relation"] for h in data["candidates"][0]["hits"]], ["related","different_effect"])
        with self.assertRaises(Failure):
            combine(parts, rows[::-1])

    def test_native_author_group_preserves_source_boundaries(self):
        from pathlib import Path
        from unittest.mock import patch
        from workbench import kb_capabilities as kb, mechanic_grill
        root = Path(__file__).resolve().parents[3] / "local04"
        if not (root / kb.PACK / "bundle.zip").is_file():
            self.skipTest("requires v2.6 author")
        self.enterContext(patch.dict("os.environ", LOCAL01_KB_ROOT=str(root)))
        first, second = "Toxin damages the guard.", "This effect repeats every 250 ms."
        key = "definition.o:damage_over_time@0.1.0"

        def hit(parts):
            result = kb.lookup(parts)
            self.assertEqual(result.get("snapshot_id"), kb.SNAPSHOT, result.get("status"))
            return key in {i["ref"] for i in result["candidates"]}

        def check(lines, same, expected):
            text = "\n".join(lines)
            def fact(label, n, paragraph):
                quote = lines[n-1]
                r = dict(ref(quote, n), paragraph=paragraph, source_id="game", sha256="doc")
                return dict(id=label, evidence_status="verified", status="explicit", sources=[r])
            group = dict(id="g", title="", facts=[fact("a", 1, 1), fact("b", len(lines), 1 if same else 2)])
            focus = dict(group="g", fact="a", line=1)
            with patch.object(mechanic_grill, "_selection", return_value=(None, None, [group], text)):
                _, parts = mechanic_grill.verified_line(None, None, None, focus, grouped=True)
            self.assertEqual(hit(parts), expected, parts)
            self.assertEqual([p["lines"] for p in parts], [[1,2]] if expected else [[1],[len(lines)]])
        self.assertFalse(hit([dict(text=first+"\n\n"+second, lines=[1,3])]))
        check([first, "", second], False, False)
        check([first, "Unquoted sentence.", second], True, False)
        check([first, second], False, False)
        check([first, second], True, True)

    def test_pack_contiguous_fact_before_splitting_at_limit(self):
        pair = [ref("Toxin damages the guard.", 5), ref("This effect repeats every 250 ms.", 6)]
        for size in (1024, 1025):
            lead = [[ref(f"Entry {i}. ".ljust(240 if i < 4 else size-782, "."), i)] for i in range(1, 5)]
            parts = chunks("", lead + [pair])
            self.assertEqual([part["lines"] for part in parts],
                             [[1, 2, 3, 4, 5, 6]] if size == 1024 else [[1, 2, 3, 4], [5, 6]])
            self.assertTrue(all(len(part["text"]) <= 1024 for part in parts))
            self.assertEqual("\n".join(p["text"] for p in parts),
                             "\n".join(r["excerpt"] for fact in lead + [pair] for r in fact))
            split = chunks("", lead + [[pair[0], dict(pair[1], line=7)]])
            self.assertEqual(split[-1]["lines"], [7])
        self.assertEqual([r["lines"] for r in chunks("", [[ref("x"*1024), ref("z", 2)]])], [[1], [2]])

    def test_adjacent_partial_quotes_cannot_bridge_unquoted_content(self):
        for source, line in (("pay then stop\nwin", 2), ("pay\nmaybe win", 2), ("payXwin", 1)):
            fact = dict(evidence_status="verified", status="explicit", sources=[ref("pay"), ref("win", line)])
            self.assertEqual(len(verified(dict(title="", facts=[fact]), source)), 2)

    def test_scope_order_and_discontinuous_repetitions(self):
        for field in ("scope","range","source_id","revision","paragraph"):
            a = dict(ref("first",1), **{field:"A"})
            b = dict(ref("second",2), **{field:"B"})
            self.assertEqual(len(chunks("", [[a,b]])),2)
        out = chunks("", [[ref("last",4),ref("first",1)], [ref("middle",2),ref("first",1)]])
        self.assertEqual([p["lines"] for p in out], [[1,2],[4]])
        self.assertEqual(chunks("", [[ref("A",1),ref("A",3)]]),
                         [dict(text="A",lines=[1]),dict(text="A",lines=[3])])
