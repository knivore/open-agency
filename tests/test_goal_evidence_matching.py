"""Criterion-scoped evidence is progress, not proof of every setup outcome."""
import unittest

from app.domain import GoalDefinition
from app.services.goals import GoalEvaluator


class GoalEvidenceMatchingTests(unittest.TestCase):
    def test_criterion_refs_link_only_the_named_criterion(self):
        goal = GoalDefinition(objective="Verify Agency feature setup", success_criteria=[
            {"id": "assessment"}, {"id": "browser_reuse"}])
        result = GoalEvaluator.evaluate(goal, [{"id": "status-read", "criterion_refs": ["assessment"]}])
        self.assertFalse(result["sufficient"])
        self.assertEqual([item["satisfied"] for item in result["criteria_results"]], [True, False])
        self.assertEqual(result["criteria_results"][0]["evidence_ids"], ["status-read"])

    def test_explicit_reference_does_not_satisfy_unrelated_same_kind(self):
        goal = GoalDefinition(objective="Verify separate live checks", success_criteria=[
            {"id": "persona", "kind": "live_check"}, {"id": "workflow", "kind": "live_check"}])
        result = GoalEvaluator.evaluate(goal,
                                        [{"id": "persona-check", "type": "live_check", "criterion_id": "persona"}])
        self.assertFalse(result["sufficient"])
        self.assertEqual([item["satisfied"] for item in result["criteria_results"]], [True, False])

    def test_kind_only_evidence_remains_compatible(self):
        goal = GoalDefinition(objective="Verify an artifact", success_criteria=[{"id": "artifact", "kind": "artifact"}])
        self.assertTrue(GoalEvaluator.evaluate(goal, [{"id": "document", "type": "artifact"}])["sufficient"])

    def test_aliases_and_malformed_json_references(self):
        goal = GoalDefinition(objective="Verify referenced evidence", success_criteria=[{"id": "expected"}])
        for key in ("criterion_id", "success_criterion_id", "satisfies_criterion_id", "satisfies", "criteria_ids",
                    "criterion_refs"):
            with self.subTest(key=key):
                value = ["expected"] if key in {"satisfies", "criteria_ids", "criterion_refs"} else "expected"
                self.assertTrue(GoalEvaluator.evaluate(goal, [{key: value}])["sufficient"])
        self.assertFalse(
            GoalEvaluator.evaluate(goal, [{"criterion_id": {}, "criterion_refs": [{}, [], None]}])["sufficient"])

    def test_capability_trial_cannot_complete_the_full_harness_goal(self):
        required = ["capability_assessment", "persona_setup_automation", "browser_reuse_and_view",
                    "durable_goal_pursuit"]
        goal = GoalDefinition(objective="Complete full Agency harness",
                              success_criteria=[{"id": key} for key in required])
        result = GoalEvaluator.evaluate(goal, [
            {"id": "synthetic-persona", "criterion_refs": ["capability_assessment"]},
            {"id": "chrome-not-paired", "criterion_refs": ["capability_assessment"]}])
        self.assertFalse(result["sufficient"])
        self.assertEqual([item["criterion_id"] for item in result["missing_evidence"]], required[1:])
