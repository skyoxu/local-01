"""ADR-0053. Coverage, provenance and cross-segment ranking."""
from unittest import TestCase
from workbench.kb_group import chunks, verified, combine
from workbench.kb_reader_io import Failure


def ref(quote, line=1):
    return dict(excerpt=quote, line=line)


class GroupTests(TestCase):
    def test_spill_and_repeat(self):
        self.assertEqual(chunks("Jump", [[ref("Space")], [ref("Jump")]])[0]["text"], "Jump Space")
        a, b, c = "甲"*700, "文"*500, "标记"
        self.assertEqual(chunks("机制", [[ref(a), ref(c,3)], [ref(b,2)], [ref(c,4)]]),
                         [dict(text="机制 "+a+"\n"+c, lines=[1,3,4]), dict(text=b, lines=[2])])
        self.assertEqual(chunks("标题", [[ref("a"*1024)]]), [dict(text="a"*1024, lines=[1])])
        with self.assertRaises(Failure):
            chunks("", [[ref("a"*1025)]])

    def test_same_line_qualifier_stays_with_its_effect(self):
        data = chunks("group",[[ref("Do not")],[ref("run")],[ref("Other rule",3)]])
        self.assertEqual(data,[dict(text="group Do not run\nOther rule",lines=[1,3])])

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
