"""
Evaluation Harness Engine.

What is an Evaluation Harness? (Conceptual + Engineering Role):
---------------------------------------------------------------
An Eval Harness is the infrastructure layer that decouples *what* you are testing (the Agent/Model)
from *how* it is tested and graded. Its core responsibilities are:
1. Environment Isolation: Spins up a clean state (`SemanticWarehouse`) per run so trials never pollute each other.
2. Multi-Trial Execution: Runs `k` trials per test case to quantify non-determinism via:
   - `pass@1`: First-trial success rate.
   - `pass@k`: At least 1 of `k` trials succeeded (capability ceiling).
   - `pass^k`: ALL `k` trials succeeded (production consistency / trustworthiness).
3. Trace & Telemetry Capture: Records tool trajectories, self-corrections, latency, and token usage.
4. Grader Orchestration: Runs deterministic code graders, outcome graders, trajectory graders, and LLM-as-a-Judge.
5. Regression & Experiment Diffing: Compares Baseline (`v1_naive`) vs. Candidate (`v2_governed`).
"""

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.semantic_agent import AgentResponse, SemanticAnalyticsAgent
from evals.graders import (
    GraderResult,
    LLMAsAJudgeGrader,
    SemanticComponentF1Grader,
    StatusAndGovernanceGrader,
    TrajectoryAndBudgetGrader,
    WarehouseOutcomeGrader,
)
from semantic_layer.warehouse import SemanticWarehouse


@dataclass
class TrialEvaluation:
    trial_index: int
    passed_all_core: bool
    passed_strict_all: bool
    composite_score: float
    response: AgentResponse
    grader_results: List[GraderResult]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "trial_index": self.trial_index,
            "passed_all_core": self.passed_all_core,
            "passed_strict_all": self.passed_strict_all,
            "composite_score": round(self.composite_score, 3),
            "response": self.response.to_dict(),
            "grader_results": [g.to_dict() for g in self.grader_results],
        }


@dataclass
class CaseEvaluation:
    case_id: str
    category: str
    difficulty: str
    user_query: str
    expected_status: str
    trials: List[TrialEvaluation] = field(default_factory=list)
    pass_at_1: bool = False
    pass_at_k: bool = False
    pass_hat_k: bool = False  # pass^k: all k trials succeeded
    avg_composite_score: float = 0.0
    avg_latency_ms: float = 0.0
    avg_tokens: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "category": self.category,
            "difficulty": self.difficulty,
            "user_query": self.user_query,
            "expected_status": self.expected_status,
            "pass_at_1": self.pass_at_1,
            "pass_at_k": self.pass_at_k,
            "pass_hat_k": self.pass_hat_k,
            "avg_composite_score": round(self.avg_composite_score, 3),
            "avg_latency_ms": round(self.avg_latency_ms, 1),
            "avg_tokens": round(self.avg_tokens, 1),
            "trials": [t.to_dict() for t in self.trials],
        }


@dataclass
class ExperimentRunSummary:
    agent_version: str
    provider: str
    num_cases: int
    num_trials: int
    pass_at_1_rate: float
    pass_at_k_rate: float
    pass_hat_k_rate: float
    avg_composite_score: float
    grader_breakdown: Dict[str, Dict[str, float]]
    category_breakdown: Dict[str, Dict[str, Any]]
    avg_latency_ms: float
    avg_tokens: float
    total_self_corrections: int
    cases: List[CaseEvaluation]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_version": self.agent_version,
            "provider": self.provider,
            "num_cases": self.num_cases,
            "num_trials": self.num_trials,
            "pass_at_1_rate": round(self.pass_at_1_rate, 4),
            "pass_at_k_rate": round(self.pass_at_k_rate, 4),
            "pass_hat_k_rate": round(self.pass_hat_k_rate, 4),
            "avg_composite_score": round(self.avg_composite_score, 4),
            "grader_breakdown": self.grader_breakdown,
            "category_breakdown": self.category_breakdown,
            "avg_latency_ms": round(self.avg_latency_ms, 1),
            "avg_tokens": round(self.avg_tokens, 1),
            "total_self_corrections": self.total_self_corrections,
            "cases": [c.to_dict() for c in self.cases],
        }


class EvaluationHarness:
    """Orchestrates dataset loading, isolated trial execution, multi-grader scoring, and diffing."""

    def __init__(self, dataset_path: Path, provider: str = "simulated") -> None:
        self.dataset_path = dataset_path
        self.provider = provider
        with open(dataset_path, "r", encoding="utf-8") as f:
            self.dataset: List[Dict[str, Any]] = json.load(f)

    def run_experiment(
        self,
        agent_version: str = "v2_governed",
        num_trials: int = 3,
        category_filter: Optional[str] = None,
    ) -> ExperimentRunSummary:
        cases_to_run = [
            c
            for c in self.dataset
            if not category_filter or c["category"] == category_filter
        ]

        # Initialize isolated warehouse & graders
        warehouse = SemanticWarehouse()
        try:
            agent = SemanticAnalyticsAgent(
                warehouse=warehouse, version=agent_version, provider=self.provider
            )
            graders = [
                StatusAndGovernanceGrader(),
                SemanticComponentF1Grader(),
                WarehouseOutcomeGrader(warehouse=warehouse),
                TrajectoryAndBudgetGrader(),
                LLMAsAJudgeGrader(provider=self.provider),
            ]

            evaluated_cases: List[CaseEvaluation] = []
            grader_scores_accum: Dict[str, List[float]] = {g.NAME: [] for g in graders}
            grader_pass_accum: Dict[str, List[float]] = {g.NAME: [] for g in graders}
            total_self_corrections = 0

            for tc in cases_to_run:
                trials: List[TrialEvaluation] = []
                for k in range(num_trials):
                    resp = agent.run(tc["user_query"], trial_index=k)
                    total_self_corrections += resp.self_corrections

                    g_results: List[GraderResult] = []
                    for g in graders:
                        res = g.grade(tc, resp)
                        g_results.append(res)
                        grader_scores_accum[g.NAME].append(res.score)
                        grader_pass_accum[g.NAME].append(1.0 if res.passed else 0.0)

                    # Core correctness requires Status/Governance + Semantic F1 + Warehouse Outcome + LLM Faithfulness
                    core_names = {
                        StatusAndGovernanceGrader.NAME,
                        SemanticComponentF1Grader.NAME,
                        WarehouseOutcomeGrader.NAME,
                        LLMAsAJudgeGrader.NAME,
                    }
                    passed_core = all(r.passed for r in g_results if r.grader_name in core_names)
                    passed_strict = all(r.passed for r in g_results)
                    comp_score = sum(r.score for r in g_results) / len(g_results)

                    trials.append(
                        TrialEvaluation(
                            trial_index=k,
                            passed_all_core=passed_core,
                            passed_strict_all=passed_strict,
                            composite_score=comp_score,
                            response=resp,
                            grader_results=g_results,
                        )
                    )

                pass_at_1 = trials[0].passed_all_core
                pass_at_k = any(t.passed_all_core for t in trials)
                pass_hat_k = all(t.passed_all_core for t in trials)
                avg_score = sum(t.composite_score for t in trials) / len(trials)
                avg_lat = sum(t.response.latency_ms for t in trials) / len(trials)
                avg_tok = sum(t.response.tokens_used for t in trials) / len(trials)

                evaluated_cases.append(
                    CaseEvaluation(
                        case_id=tc["id"],
                        category=tc["category"],
                        difficulty=tc["difficulty"],
                        user_query=tc["user_query"],
                        expected_status=tc["expected_status"],
                        trials=trials,
                        pass_at_1=pass_at_1,
                        pass_at_k=pass_at_k,
                        pass_hat_k=pass_hat_k,
                        avg_composite_score=avg_score,
                        avg_latency_ms=avg_lat,
                        avg_tokens=avg_tok,
                    )
                )
        finally:
            warehouse.close()

        n = len(evaluated_cases) or 1
        pass_at_1_rate = sum(1.0 for c in evaluated_cases if c.pass_at_1) / n
        pass_at_k_rate = sum(1.0 for c in evaluated_cases if c.pass_at_k) / n
        pass_hat_k_rate = sum(1.0 for c in evaluated_cases if c.pass_hat_k) / n
        avg_comp = sum(c.avg_composite_score for c in evaluated_cases) / n
        avg_lat_all = sum(c.avg_latency_ms for c in evaluated_cases) / n
        avg_tok_all = sum(c.avg_tokens for c in evaluated_cases) / n

        grader_breakdown: Dict[str, Dict[str, float]] = {}
        for g_name in grader_scores_accum:
            scores = grader_scores_accum[g_name]
            passes = grader_pass_accum[g_name]
            grader_breakdown[g_name] = {
                "pass_rate": round(sum(passes) / (len(passes) or 1), 4),
                "avg_score": round(sum(scores) / (len(scores) or 1), 4),
            }

        category_breakdown: Dict[str, Dict[str, Any]] = {}
        categories = sorted(list(set(c.category for c in evaluated_cases)))
        for cat in categories:
            cat_cases = [c for c in evaluated_cases if c.category == cat]
            cn = len(cat_cases) or 1
            category_breakdown[cat] = {
                "count": len(cat_cases),
                "pass_at_1": round(sum(1.0 for c in cat_cases if c.pass_at_1) / cn, 4),
                "pass_at_k": round(sum(1.0 for c in cat_cases if c.pass_at_k) / cn, 4),
                "pass_hat_k": round(sum(1.0 for c in cat_cases if c.pass_hat_k) / cn, 4),
                "avg_score": round(sum(c.avg_composite_score for c in cat_cases) / cn, 4),
            }

        return ExperimentRunSummary(
            agent_version=agent_version,
            provider=self.provider,
            num_cases=len(evaluated_cases),
            num_trials=num_trials,
            pass_at_1_rate=pass_at_1_rate,
            pass_at_k_rate=pass_at_k_rate,
            pass_hat_k_rate=pass_hat_k_rate,
            avg_composite_score=avg_comp,
            grader_breakdown=grader_breakdown,
            category_breakdown=category_breakdown,
            avg_latency_ms=avg_lat_all,
            avg_tokens=avg_tok_all,
            total_self_corrections=total_self_corrections,
            cases=evaluated_cases,
        )
