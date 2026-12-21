"""Only distinct, independently anchored clauses can overlap in a broad citation."""

from unittest import TestCase
from workbench.mechanics_evidence import verify_distinct_claims


class IndependentResults(TestCase):
    def check_pair(self, *, broad="获得木材 4 件、将燃料补至 2 点", second="燃料补充值", scope="每轮",
                   unit="点", value="2", authority="权威", evidence=True, same=False, origin="生产站"):
        narrow = "获得木材 4 件"
        lines = [(0, broad, 1), (100, "| 木材收入 | 每轮 | 权威 | 4 | 件 | 生产站 |", 2),
                 (200, f"| {second} | {scope} | {authority} | {value} | {unit} | {origin} |", 3)]

        def group(i, quote):
            sources = [dict(source_id="one", line=1, start=0, end=len(quote), excerpt=quote, line_text=broad)]
            if evidence:
                line = lines[i][1]
                sources.append(dict(source_id="one", line=i+1, start=100*i, end=100*i+len(line),
                                    excerpt=line, line_text=line))
            return dict(id=str(i), facts=[dict(id=str(i), kind="result", status="explicit", sources=sources,
                                              quantity_id="1" if same else str(i))])
        pair = [group(1,narrow),group(2,broad)]
        labels = {"1":"木材收入","2":"燃料补充值"}
        verify_distinct_claims(pair, lines, labels=labels)
        verify_distinct_claims(pair[::-1], lines, labels=labels)

    def test_two_proven_values(self):
        self.check_pair()

    def test_overlap_still_rejected_when_shared_or_unproven(self):
        for case in [dict(second="水量"),dict(scope="每局"),dict(unit="件"),dict(evidence=False),dict(same=True),
                     dict(authority="消费"),dict(value="3"),dict(origin="其他站"),
                     dict(broad="获得木材 4 件、失去石材 2 点"),dict(broad="获得木材 4 件"),
                     dict(broad="获得木材 4 件、将燃料补至 2 点、其他")]:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, "Overlapping"):
                self.check_pair(**case)
