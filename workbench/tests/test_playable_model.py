"""ADR-0046. Counterexamples are confined to the modeled finite scope."""
import json
import unittest
from workbench.playable_model import inspect


def step(origin, event, destination, guard=None, update=None, alternative=False):
    return dict(origin=origin, event=event, destination=destination, facts=["trigger"],
                guards=[guard] if guard else [], updates=[update] if update else [], alternative=alternative)


def model(*steps, **options):
    return dict(dict(initial="begin", initial_fact="trigger", complete=True, values=["coin=0"],
                     resources=["coin"], targets=[dict(state="done", fact="trigger")],
                     exits=[dict(state="done", fact="trigger")], steps=list(steps)), **options)


class Playability(unittest.TestCase):
    def check(self, expected, *steps, **options):
        report = inspect(model(*steps, **options), {"trigger"})
        self.assertNotEqual(report["scope"], "unavailable")
        self.assertEqual({k for k,v in report["checks"].items() if v=="block"}, set(expected), report)
        return report

    def test_loop_with_legal_exit_and_restart(self):
        self.check([], step("begin","go","play"), step("play","try","play"), step("play","end","done"),
                   step("done","restart","begin"))

    def test_endless_and_undocumented_goals(self):
        report = self.check([], step("begin","go","begin"), targets=[], exits=[])
        self.assertEqual(report["checks"]["B4"],"not_applicable")

    def test_stuck_resource_and_target(self):
        self.check(["B1","B4","B6"], step("begin","go","done","coin>=1"))
        self.check([], step("begin","get","paid",update="coin+=1"), step("paid","go","done","coin>=1","coin-=1"))

    def test_alternate_path_traps_even_with_a_winning_route(self):
        report = self.check(["B2","B5"], step("begin","win","done"),step("begin","go","a"),
                            step("a","next","b"),step("b","back","a"),step("begin","stuck","pit"))
        loop = next(x for x in report["findings"] if x["code"]=="B2")
        self.assertEqual(loop["path"], ["begin","go","a","b","a"])

    def test_conflicting_alternatives_only_when_reachable_and_enabled(self):
        first = step("begin","go","done")
        other = step("begin","go","begin")
        self.check(["B3"], first, other)
        self.check([], first, dict(other, alternative=True))
        self.check([], first, dict(other, guards=["coin>0"]))
        self.check([], first, step("unused","go","a"),step("unused","go","b"))

    def test_ordered_rules_take_only_first_match_per_event_and_state(self):
        entry = dict(step("begin", "go", "begin", "coin>=0"), mode="ordered")
        fallback = dict(step("begin", "go", "done"), mode="ordered")
        self.check(["B2", "B4"], entry, fallback)
        self.check([], fallback, dict(entry, destination="pit"))
        self.check([], dict(entry, guards=["coin>0"]), fallback)
        self.check([], entry, fallback, step("begin", "escape", "done"))
        self.check([], dict(entry, guards=["coin=0"], updates=["coin+=1"]), fallback)

    def test_choice_random_and_ambiguous_legacy_rules(self):
        first = step("begin", "go", "done")
        other = step("begin", "go", "pit")
        for mode in ("random", "choice"):
            self.check(["B5"], dict(first, mode=mode), dict(other, mode=mode))
        for branch in (dict(other, alternative=True), dict(other, mode="unknown"),
                       dict(other, mode="ordered")):
            report = self.check([], first, branch)
            self.assertEqual(report["scope"], "partial")
            self.assertEqual(report["checks"]["B5"], "warning")

    def test_unrelated_uncertainty_never_suppresses_a_proven_conflict(self):
        fixed = [step("begin", "flip", "begin"), step("begin", "flip", "done")]
        for guard in ("coin<0", "coin=0"):
            unknown = dict(step("begin", "bonus", "done", guard), mode="unknown")
            report = self.check(["B3"], *fixed, unknown)
            self.assertEqual(report["scope"], "complete" if guard == "coin<0" else "partial")
            self.check([], *fixed, unknown, complete=False)

    def test_conflict_witness_must_have_a_known_path_even_after_an_unknown_shortcut(self):
        maybe = dict(step("begin", "shortcut", "room"), mode="unknown")
        clash = [step("room", "flip", "begin"), step("room", "flip", "done")]
        start = step("begin", "exit", "done")
        uncertain = self.check([], maybe, start, *clash)
        self.assertEqual(uncertain["checks"]["B3"], "warning")
        sure = self.check(["B3"], maybe, start, *clash, step("begin", "go", "hall"), step("hall", "in", "room"))
        proof = next(f for f in sure["findings"] if f["code"] == "B3")
        self.assertEqual(proof["path"], ["begin", "go", "hall", "in", "room", "flip"])

    def test_uncertain_region_cannot_hide_a_separate_dead_end_or_loop(self):
        uncertain = dict(step("begin", "perhaps", "x"), mode="unknown")
        side = [uncertain, step("x", "lost", "x"), step("x", "fall", "maybe"), step("begin", "exit", "done")]
        self.check([], *side)
        report = self.check(["B2", "B5"], *side, step("begin", "walk", "pit"),
                            step("begin", "trap", "loop"), step("loop", "again", "loop"))
        self.assertTrue(all("perhaps" not in f["path"] for f in report["findings"] if f["status"] == "block"))

    def test_partial_and_budget_never_prove_failure(self):
        self.assertEqual(self.check([],step("begin","spin","begin"),complete=False)["scope"],"partial")
        self.assertEqual(self.check([],step("begin","spin","begin",update="coin+=1"))["scope"],"limit")
        self.assertEqual(inspect(model(step("begin","go","done")),set())["scope"],"unavailable")
        self.assertEqual(inspect(None,set())["scope"],"unavailable")

    def test_runtime_assignment_and_simultaneous_arithmetic(self):
        start = dict(step("begin","init","enemy"),updates=["block=2","incoming=5"])
        attack = dict(step("enemy","hit","after","block<incoming"),
                      updates=["block=0","hp-=incoming-block"])
        done = step("after","check","done","hp=7")
        result = self.check([],start,attack,done,values=["hp=10"],resources=["hp","block"])
        self.assertEqual(result["scope"],"complete")
        self.check([],start,step("enemy","hit","done","incoming>=block","incoming-=block"),
                   values=[],resources=["block"])

    def test_partial_path_survives_invalid_step_and_uninitialized_guard(self):
        for broken in [step("begin","try","pit","cost>0"),step("begin","try","pit",update="coin+=f()"),
                       dict(step("begin","try","pit"),facts=["withdrawn"])]:
            result = self.check([],broken,step("begin","go","done"))
            self.assertEqual(result["scope"],"partial")
            self.assertEqual(result["checks"]["B1"],"observed")
            self.assertEqual(result["checks"]["B4"],"observed")
            self.assertEqual(result["checks"]["B5"],"warning")
            self.assertTrue(result["omitted"])
            self.assertFalse(any(f["reason"]=="stuck" for f in result["findings"]))

    def test_absent_variable_does_not_mean_zero_or_enable_ordered_fallback(self):
        first = dict(step("begin","choose","pit","energy=0"),mode="ordered")
        other = dict(step("begin","choose","done"),mode="ordered")
        report = self.check([],first,other,resources=["energy"])
        self.assertEqual(report["checks"]["B1"],"warning")
        self.assertEqual(report["checks"]["B4"],"warning")
        self.assertFalse(report["findings"])
        self.assertIn("energy", report["missing_values"])

    def test_partial_targets_and_limit_are_not_proof(self):
        report = self.check([],step("begin","go","done"),complete=False)
        self.assertEqual(report["checks"]["B4"],"observed")
        report = self.check([],step("begin","go","done"),step("begin","spin","begin",update="coin+=1"))
        self.assertEqual(report["scope"],"limit")
        self.assertEqual(report["checks"]["B4"],"observed")
        self.assertNotIn("pass",report["checks"].values())

    def test_unverified_target_cannot_be_used_or_erase_a_valid_start(self):
        targets = [dict(state="done",fact="trigger"),dict(state="unknown",fact="old")]
        report = self.check([],step("begin","go","done"),targets=targets)
        self.assertEqual(report["incomplete"],["targets"])
        self.assertEqual(report["checks"]["B1"],"observed")
        self.assertEqual(report["checks"]["B4"],"warning")

    def test_unassigned_resource_not_certified_by_an_unrelated_path(self):
        result = self.check([],step("begin","go","done"),resources=["energy"])
        self.assertEqual(result["checks"]["B6"],"warning")
        self.assertEqual(result["checks"]["B1"],"pass")
        self.assertEqual(result["missing_values"],["energy"])

    def test_source_projection(self):
        from test_mechanics_projection import MechanicsProjectionTests, SOURCE, TASK, native_result
        raw = native_result(SOURCE)
        source = MechanicsProjectionTests.source()
        raw["playability"] = model(step("begin","go","done"))
        self.assertEqual(source.project(TASK,json.dumps(raw))["playability"],raw["playability"])
        raw["playability"]["initial_fact"] = "overflow"
        self.assertNotIn("playability",source.project(TASK,json.dumps(raw)))
