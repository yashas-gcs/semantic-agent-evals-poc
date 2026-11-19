"""
End-to-End Evaluation Harness & Dashboard Generation Tests.
"""

import tempfile
import unittest
from pathlib import Path

from harness.report import generate_html_report, generate_markdown_report
from harness.runner import EvaluationHarness


class TestEvaluationHarnessAndReport(unittest.TestCase):
    def setUp(self) -> None:
        self.dataset_path = Path(__file__).resolve().parent.parent / "evals" / "dataset.json"
        self.harness = EvaluationHarness(dataset_path=self.dataset_path, provider="simulated")

    def test_v2_governed_outperforms_v1_baseline(self) -> None:
        v1 = self.harness.run_experiment(agent_version="v1_naive", num_trials=3)
        v2 = self.harness.run_experiment(agent_version="v2_governed", num_trials=3)

        self.assertEqual(v1.num_cases, 16)
        self.assertEqual(v2.num_cases, 16)
        self.assertGreater(v2.pass_hat_k_rate, v1.pass_hat_k_rate)
        self.assertEqual(v2.grader_breakdown["status_and_governance"]["pass_rate"], 1.0)
        self.assertGreaterEqual(v2.total_self_corrections, 1)

    def test_interactive_html_and_markdown_generation(self) -> None:
        v1 = self.harness.run_experiment(agent_version="v1_naive", num_trials=3)
        v2 = self.harness.run_experiment(agent_version="v2_governed", num_trials=3)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            md_path = tmp / "scorecard.md"
            html_path = tmp / "scorecard.html"
            generate_markdown_report(v1, v2, md_path)
            generate_html_report(
                v1,
                v2,
                html_path,
                drift_proof={
                    "raw_sql": "SELECT SUM(gross_revenue_usd) ...",
                    "raw_val": 1447000.0,
                    "gov_sql": "SELECT ROUND(SUM(...))",
                    "gov_val": 747000.0,
                    "overstatement_pct": 93.7,
                },
                gate_info={"min_pass_hat_k": 0.90, "min_governance_rate": 1.00},
            )

            md_text = md_path.read_text(encoding="utf-8")
            html_text = html_path.read_text(encoding="utf-8")

            self.assertIn("Executive Summary", md_text)
            self.assertIn("Semantic Eval Studio", html_text)
            self.assertIn("switchTrial", html_text)
            self.assertIn("jumpToCase", html_text)
            self.assertIn("downloadTraceJson", html_text)
            self.assertIn("CI QUALITY GATE: PASSED", html_text)


if __name__ == "__main__":
    unittest.main()
