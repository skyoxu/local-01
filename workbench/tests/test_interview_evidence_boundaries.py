"""Check that valid interview questions leave independent evidence gaps visible (ADR-0031)."""

import unittest

from workbench.intake import IntakeContent, IntakeSubmission
from workbench.interview_decisions import confirmed, selection, validate_related
from workbench.interviews import NEXT_ROUTE, request
from workbench.paths import ProjectError
from workbench.tests.interview_fixtures import InterviewCase, design


class EvidenceBoundaryTests(InterviewCase):
    def test_grounded_rule_question_does_not_mark_other_incomplete_rt_as_checked(self):
        original = design(1).rstrip() + "\n" + "\n".join((
            "| Overflow | accept | branch | space >= 0 | Accept item | | |",
            "| Overflow | reject | default | otherwise | Reject item | | |",
            "| Overflow | incomplete | scenario | | | | reject |",
        )) + "\n"
        project = self.index.create("Mixed")["project"]
        scope = {"name": "Mixed", "project_id": project["id"]}
        self.index.submit_intake("Mixed", project["id"], IntakeSubmission(
            "original", 0, IntakeContent.txt("mixed.txt", original.encode()),
        ))
        self.new_interview(scope)
        first = self.run_next(scope)
        self.assertEqual(first["interview"]["evidence_status"]["G3"], "rules_unresolved")
        self.assertEqual(first["interview"]["asked"][0]["subject"], "rewards / review-0")
        self.save_answer(scope, first)
        pending = request(self.index, scope)["interview"]
        self.assertEqual((pending["status"], pending["counts"]), ("active", [1, 0, 0]))
        self.assertEqual(pending["missing_evidence"], ["G3"])
        check = self.runtime.dispatch(NEXT_ROUTE, self.index, self.next_fields(scope))
        self.assertEqual(check["status"], "rules_unresolved")
        self.assertEqual(len(self.calls), 1)
        # Check both branches in the unrelated route to complete the deferred evidence.
        fixed = original.replace("| incomplete | scenario | | | | reject |", "| reject-test | scenario | | | space=-1 | reject |"
                                 "\n| Overflow | accept-test | scenario | | | space=0 | accept |")
        current_source = self.replace_source(scope, fixed)
        self.mutate(scope, "rebind", source_id=current_source)
        done = self.run_next(scope, expected="completed")["interview"]
        self.assertEqual(done["counts"], [1, 0, 0])
        self.assertEqual(done["missing_evidence"], [])


class ExplicitDecisionTests(unittest.TestCase):
    def test_similar_text_and_incomplete_or_conflicting_bindings_do_not_settle(self):
        question = {"id": "vault-reward", "topic": "G3", "subject": "Vault / reward", "choices": ["Show the cost.", "Hide the cost."],
                    "sources": [{"excerpt": "When the vault closes"}, {"excerpt": "The cost applies to gems."}],
                    "prerequisites": ["earlier"]}
        choice = selection(question, question["choices"][0])
        other = selection(question, question["choices"][1])
        plain_answer = {"answer": question["choices"][0]}
        self.assertIsNone(confirmed(question, {"earlier": plain_answer}))
        for supplied in (
            [{**choice, "scope": "G4"}],
            [{**choice, "entity": "Dock / reward"}],
            [{**choice, "conditions": ["When the vault closes"]}],
            [choice, other],
        ):
            with self.assertRaises(ProjectError) as changed:
                validate_related(supplied, [question], "earlier")
            self.assertEqual(changed.exception.code, "interview_changed")
            record = {**plain_answer, "related_decisions": supplied}
            self.assertIsNone(confirmed(question, {"earlier": record}))
        verified = validate_related([choice], [question], "earlier")
        record = {"answer": "Keep the vault rule intact.", "related_decisions": verified}
        self.assertEqual(confirmed(question, {"earlier": record}),
                         {"prior_candidate_id": "earlier", "answer": question["choices"][0]})
