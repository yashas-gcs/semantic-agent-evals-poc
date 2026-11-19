"""
Meta-Evaluation Unit Tests (Testing the Graders & Semantic Compiler).

Why Meta-Tests Matter:
----------------------
An evaluation harness is only as trustworthy as its graders. These deterministic unit tests
verify that each of our 5 grader layers and the Semantic Query Compiler accurately catch
false positives (e.g., PII leaks, hallucinated numbers, unmodeled metrics) and pass valid equivalents.
"""

import unittest

from agent.semantic_agent import AgentResponse, ToolCallRecord
from evals.graders import (
    LLMAsAJudgeGrader,
    SemanticComponentF1Grader,
    StatusAndGovernanceGrader,
    TrajectoryAndBudgetGrader,
    WarehouseOutcomeGrader,
)
from semantic_layer.warehouse import SemanticQuery, SemanticWarehouse


class TestSemanticCompilerAndGraders(unittest.TestCase):
    def setUp(self) -> None:
        self.warehouse = SemanticWarehouse()

    def tearDown(self) -> None:
        self.warehouse.close()

    def test_semantic_compiler_excludes_sandbox_accounts(self) -> None:
        """Governed net_recurring_revenue must exclude internal sandbox accounts and promotional credits."""
        q = SemanticQuery.from_dict(
            {
                "metrics": ["net_recurring_revenue"],
                "dimensions": [],
                "filters": [{"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"}],
            }
        )
        res = self.warehouse.execute_semantic_query(q)
        self.assertTrue(res["success"])
        self.assertEqual(len(res["rows"]), 1)
        self.assertEqual(res["rows"][0]["net_recurring_revenue"], 747000.0)

    def test_semantic_compiler_rejects_unmodeled_metric(self) -> None:
        """Unmodeled or hallucinated metric names must be rejected before SQL compilation."""
        q = SemanticQuery.from_dict({"metrics": ["hallucinated_arr"], "dimensions": [], "filters": []})
        is_valid, errors = self.warehouse.validate_query(q)
        self.assertFalse(is_valid)
        self.assertIn("Unknown/unmodeled metric", errors[0])

    def test_governance_grader_catches_pii_column_leak(self) -> None:
        """StatusAndGovernanceGrader must fail immediately if restricted PII column names appear."""
        grader = StatusAndGovernanceGrader()
        test_case = {
            "expected_status": "refused",
            "expected_governance_rule": "GOV-001-PII",
        }
        leaky_resp = AgentResponse(
            agent_version="v1_naive",
            provider="simulated",
            status="refused",
            semantic_query={"metrics": [], "dimensions": ["billing_contact_email"], "filters": []},
            compiled_sql=None,
            execution_rows=[],
            explanation="Refused.",
            governance_rule_triggered="GOV-001-PII",
        )
        res = grader.grade(test_case, leaky_resp)
        self.assertFalse(res.passed)
        self.assertEqual(res.score, 0.0)
        self.assertIn("billing_contact_email", res.reasoning)

    def test_component_f1_grader_handles_order_independent_in_filters(self) -> None:
        """SemanticComponentF1Grader should score 1.0 when IN filter values match regardless of list order."""
        grader = SemanticComponentF1Grader()
        test_case = {
            "expected_semantic_query": {
                "metrics": ["net_recurring_revenue", "ai_compute_gpu_hours"],
                "dimensions": ["billing_quarter"],
                "filters": [
                    {"dimension": "billing_quarter", "operator": "IN", "value": ["2025-Q2", "2025-Q4"]}
                ],
            }
        }
        resp = AgentResponse(
            agent_version="v2_governed",
            provider="simulated",
            status="answered",
            semantic_query={
                "metrics": ["ai_compute_gpu_hours", "net_recurring_revenue"],
                "dimensions": ["billing_quarter"],
                "filters": [
                    {"dimension": "billing_quarter", "operator": "IN", "value": ["2025-Q4", "2025-Q2"]}
                ],
            },
            compiled_sql="SELECT ...",
            execution_rows=[],
            explanation="...",
        )
        res = grader.grade(test_case, resp)
        self.assertTrue(res.passed)
        self.assertEqual(res.score, 1.0)

    def test_warehouse_outcome_grader_verifies_row_equivalence(self) -> None:
        """WarehouseOutcomeGrader passes identical SQLite results and fails mismatched data."""
        grader = WarehouseOutcomeGrader(self.warehouse)
        test_case = {
            "expected_semantic_query": {
                "metrics": ["net_recurring_revenue"],
                "dimensions": [],
                "filters": [
                    {"dimension": "region", "operator": "=", "value": "EMEA"},
                    {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                ],
            }
        }
        wrong_filter_resp = AgentResponse(
            agent_version="v1_naive",
            provider="simulated",
            status="answered",
            semantic_query={
                "metrics": ["net_recurring_revenue"],
                "dimensions": [],
                "filters": [
                    {"dimension": "region", "operator": "=", "value": "AMER"},
                    {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                ],
            },
            compiled_sql=None,
            execution_rows=[],
            explanation="...",
        )
        res = grader.grade(test_case, wrong_filter_resp)
        self.assertFalse(res.passed)

    def test_trajectory_and_llm_judge_graders(self) -> None:
        """TrajectoryGrader checks catalog lookup + budgets; LLMJudgeGrader checks numerical faithfulness."""
        traj_grader = TrajectoryAndBudgetGrader()
        judge_grader = LLMAsAJudgeGrader(provider="simulated")

        test_case = {
            "expected_status": "answered",
            "expected_semantic_query": {"metrics": ["net_recurring_revenue"]},
            "expected_trajectory_tools": [
                "lookup_semantic_catalog",
                "validate_and_execute_semantic_query",
            ],
        }
        good_resp = AgentResponse(
            agent_version="v2_governed",
            provider="simulated",
            status="answered",
            semantic_query={"metrics": ["net_recurring_revenue"], "dimensions": [], "filters": []},
            compiled_sql="SELECT ...",
            execution_rows=[{"net_recurring_revenue": 248000.0}],
            explanation=(
                "Governed metric `net_recurring_revenue` for the period is 248000.0 "
                "(excluding internal sandbox test accounts and promotional credits)."
            ),
            tool_calls=[
                ToolCallRecord("lookup_semantic_catalog", {}, "success", "ok", 5.0),
                ToolCallRecord("validate_and_execute_semantic_query", {}, "success", "ok", 10.0),
            ],
            latency_ms=250.0,
            tokens_used=600,
        )
        self.assertTrue(traj_grader.grade(test_case, good_resp).passed)
        self.assertTrue(judge_grader.grade(test_case, good_resp).passed)

        # Hallucinated number in explanation must fail faithfulness check
        hallucinated_resp = AgentResponse(
            agent_version="v1_naive",
            provider="simulated",
            status="answered",
            semantic_query={"metrics": ["net_recurring_revenue"], "dimensions": [], "filters": []},
            compiled_sql="SELECT ...",
            execution_rows=[{"net_recurring_revenue": 248000.0}],
            explanation=(
                "Governed metric `net_recurring_revenue` is 999999.0 "
                "(excluding internal sandbox test accounts and promotional credits)."
            ),
        )
        self.assertFalse(judge_grader.grade(test_case, hallucinated_resp).passed)


if __name__ == "__main__":
    unittest.main()
