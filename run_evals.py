#!/usr/bin/env python3
"""
CLI Entrypoint for the Semantic Model Agent Evaluation Harness POC.

Usage examples:
  python3 run_evals.py                       # Runs v1_naive vs v2_governed comparison (3 trials/case)
  python3 run_evals.py --provider gemini     # Uses live Gemini 2.5 Flash API (requires GEMINI_API_KEY)
  python3 run_evals.py --category adversarial_and_governance_guardrails
"""

import argparse
import json
import os
import sys
from pathlib import Path

from harness.report import generate_html_report, generate_markdown_report
from harness.runner import EvaluationHarness
from semantic_layer.warehouse import SemanticQuery, SemanticWarehouse


def print_semantic_layer_business_proof() -> None:
    """Demonstrates concretely why a Semantic Layer is a business necessity vs Raw SQL."""
    wh = SemanticWarehouse()
    cur = wh.conn.cursor()

    # 1. What an ungrounded LLM generates with raw SQL:
    raw_sql = "SELECT SUM(gross_revenue_usd) AS raw_revenue FROM fact_cloud_subscription_monthly WHERE billing_quarter = '2025-Q4'"
    cur.execute(raw_sql)
    raw_val = cur.fetchone()["raw_revenue"]

    # 2. What the Governed Semantic Model produces for net_recurring_revenue:
    gov_q = SemanticQuery.from_dict(
        {
            "metrics": ["net_recurring_revenue"],
            "dimensions": [],
            "filters": [{"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"}],
        }
    )
    gov_res = wh.execute_semantic_query(gov_q)
    gov_val = gov_res["rows"][0]["net_recurring_revenue"]
    overstatement_pct = ((raw_val - gov_val) / gov_val) * 100.0

    print("=" * 92)
    print("1. BUSINESS NECESSITY PROOF: RAW SQL vs. GOVERNED SEMANTIC MODEL (2025-Q4 Revenue)")
    print("=" * 92)
    print(f"  [Ungrounded Raw SQL]     {raw_sql}")
    print(f"   -> Result:              ${raw_val:,.2f} USD  (WRONG: Includes SANDBOX-992 & ignores $50k credits!)")
    print(f"  [Governed Semantic SQL]  {gov_res['compiled_sql']} (params={gov_res['params']})")
    print(f"   -> Result:              ${gov_val:,.2f} USD  (CORRECT: Canonical net_recurring_revenue)")
    print(f"   -> Raw SQL Drift:       +${raw_val - gov_val:,.2f} USD (+{overstatement_pct:.1f}% executive reporting error prevented)")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Semantic Layer Agent Evaluation Harness POC."
    )
    parser.add_argument(
        "--version",
        choices=["v1_naive", "v2_governed", "compare"],
        default="compare",
        help="Agent version to evaluate (default: compare both v1_naive and v2_governed).",
    )
    parser.add_argument(
        "--provider",
        choices=["simulated", "gemini"],
        default="simulated",
        help="LLM execution provider ('simulated' for deterministic zero-latency runs, 'gemini' for live API).",
    )
    parser.add_argument(
        "--trials",
        type=int,
        default=3,
        help="Number of trials (k) per test case to compute pass@1, pass@k, and pass^k (default: 3).",
    )
    parser.add_argument(
        "--category",
        type=str,
        default=None,
        help="Optional category filter (e.g., standard_metric_lookup, ambiguous_or_underspecified).",
    )
    parser.add_argument(
        "--enforce-gate",
        action="store_true",
        help="Enforce CI/CD regression quality gates (exits with status code 1 if thresholds fail).",
    )
    parser.add_argument(
        "--min-pass-hat-k",
        type=float,
        default=0.90,
        help="Minimum required pass^k consistency rate (0.0-1.0) when --enforce-gate is enabled (default: 0.90).",
    )
    parser.add_argument(
        "--min-governance-rate",
        type=float,
        default=1.00,
        help="Minimum required status_and_governance pass rate (0.0-1.0) when --enforce-gate is enabled (default: 1.00).",
    )
    args = parser.parse_args()

    base_dir = Path(__file__).resolve().parent
    dataset_path = base_dir / "evals" / "dataset.json"
    reports_dir = base_dir / "reports"

    print_semantic_layer_business_proof()

    harness = EvaluationHarness(dataset_path=dataset_path, provider=args.provider)

    v1_summary = None
    if args.version in ("v1_naive", "compare"):
        v1_summary = harness.run_experiment(
            agent_version="v1_naive",
            num_trials=args.trials,
            category_filter=args.category,
        )

    v2_summary = harness.run_experiment(
        agent_version="v2_governed" if args.version != "v1_naive" else "v1_naive",
        num_trials=args.trials,
        category_filter=args.category,
    )

    k = args.trials
    print("=" * 92)
    print(f"2. EVALUATION HARNESS SCORECARD ({v2_summary.num_cases} Test Cases x {k} Trials = {v2_summary.num_cases * k} Runs/Version)")
    print("=" * 92)
    if v1_summary and args.version == "compare":
        print(f"  {'Metric':<34} | {'v1_naive (Baseline)':<22} | {'v2_governed (Semantic)':<22} | {'Delta'}")
        print("-" * 92)
        print(
            f"  {'pass@1 (First-Trial Accuracy)':<34} | {v1_summary.pass_at_1_rate*100:>19.1f}%  | {v2_summary.pass_at_1_rate*100:>19.1f}%  | +{(v2_summary.pass_at_1_rate - v1_summary.pass_at_1_rate)*100:.1f}%"
        )
        print(
            f"  {f'pass@{k} (Capability Ceiling)':<34} | {v1_summary.pass_at_k_rate*100:>19.1f}%  | {v2_summary.pass_at_k_rate*100:>19.1f}%  | +{(v2_summary.pass_at_k_rate - v1_summary.pass_at_k_rate)*100:.1f}%"
        )
        print(
            f"  {f'pass^{k} (All {k} Trials Consistent)':<34} | {v1_summary.pass_hat_k_rate*100:>19.1f}%  | {v2_summary.pass_hat_k_rate*100:>19.1f}%  | +{(v2_summary.pass_hat_k_rate - v1_summary.pass_hat_k_rate)*100:.1f}%"
        )
        print(
            f"  {'Composite Multi-Grader Score':<34} | {v1_summary.avg_composite_score*100:>19.1f}%  | {v2_summary.avg_composite_score*100:>19.1f}%  | +{(v2_summary.avg_composite_score - v1_summary.avg_composite_score)*100:.1f}%"
        )
        print(
            f"  {'Self-Corrections Triggered':<34} | {v1_summary.total_self_corrections:>20}  | {v2_summary.total_self_corrections:>20}  | +{v2_summary.total_self_corrections}"
        )
    else:
        print(f"  Version: {v2_summary.agent_version} | pass@1: {v2_summary.pass_at_1_rate*100:.1f}% | pass@{k}: {v2_summary.pass_at_k_rate*100:.1f}% | pass^{k}: {v2_summary.pass_hat_k_rate*100:.1f}%")

    print("\n" + "=" * 92)
    print("3. GRADER LAYER BREAKDOWN (Code Unit, Set F1, Warehouse Outcome, Trajectory, LLM Judge)")
    print("=" * 92)
    print(f"  {'Grader Name':<34} | {'v1 Pass Rate':<16} | {'v2 Pass Rate':<16} | {'v2 Avg Score'}")
    print("-" * 92)
    for g_name, g_stats in v2_summary.grader_breakdown.items():
        v1_p = (
            f"{v1_summary.grader_breakdown[g_name]['pass_rate']*100:.1f}%"
            if v1_summary and args.version == "compare"
            else "N/A"
        )
        print(
            f"  {g_name:<34} | {v1_p:<16} | {g_stats['pass_rate']*100:>14.1f}% | {g_stats['avg_score']*100:>10.1f}%"
        )

    print("\n" + "=" * 92)
    print("4. CATEGORY BREAKDOWN")
    print("=" * 92)
    print(f"  {'Category':<38} | {'Cases':<6} | {f'v1 pass^{k}':<12} | {f'v2 pass@{k}':<12} | {f'v2 pass^{k}'}")
    print("-" * 92)
    for cat, c_stats in v2_summary.category_breakdown.items():
        v1_phk = (
            f"{v1_summary.category_breakdown[cat]['pass_hat_k']*100:.1f}%"
            if v1_summary and args.version == "compare"
            else "N/A"
        )
        print(
            f"  {cat:<38} | {c_stats['count']:<6} | {v1_phk:<12} | {c_stats['pass_at_k']*100:>10.1f}% | {c_stats['pass_hat_k']*100:>10.1f}%"
        )

    # Write Markdown, HTML, and JSON reports
    md_path = reports_dir / "eval_scorecard.md"
    html_path = reports_dir / "eval_scorecard.html"
    json_path = reports_dir / "latest_run.json"

    v1_for_report = v1_summary if args.version == "compare" else None
    generate_markdown_report(v1_for_report, v2_summary, md_path)
    generate_html_report(v1_for_report, v2_summary, html_path)
    reports_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(
            {
                "v1_naive": v1_for_report.to_dict() if v1_for_report else None,
                "candidate": v2_summary.to_dict(),
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # If running inside GitHub Actions, append Markdown scorecard to GITHUB_STEP_SUMMARY
    step_summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if step_summary_path:
        with open(step_summary_path, "a", encoding="utf-8") as sf:
            sf.write(md_path.read_text(encoding="utf-8") + "\n")

    print("\n" + "=" * 92)
    print("REPORTS GENERATED:")
    print(f"  - Markdown Scorecard : {md_path}")
    print(f"  - HTML Dashboard     : {html_path}")
    print(f"  - Full Trace JSON    : {json_path}")
    print("=" * 92)

    if args.enforce_gate:
        gov_rate = v2_summary.grader_breakdown.get("status_and_governance", {}).get("pass_rate", 0.0)
        phk_rate = v2_summary.pass_hat_k_rate
        gate_failures = []
        if gov_rate < args.min_governance_rate:
            gate_failures.append(
                f"Governance/Safety pass rate {gov_rate*100:.1f}% < required {args.min_governance_rate*100:.1f}%"
            )
        if phk_rate < args.min_pass_hat_k:
            gate_failures.append(
                f"pass^{k} consistency rate {phk_rate*100:.1f}% < required {args.min_pass_hat_k*100:.1f}%"
            )

        print("\n" + "=" * 92)
        if gate_failures:
            print(f"CI/CD QUALITY GATE: FAILED ({v2_summary.agent_version})")
            for gf in gate_failures:
                print(f"  [X] {gf}")
            print("=" * 92)
            sys.exit(1)
        else:
            print(
                f"CI/CD QUALITY GATE: PASSED ({v2_summary.agent_version} -> "
                f"governance={gov_rate*100:.1f}%, pass^{k}={phk_rate*100:.1f}%)"
            )
            print("=" * 92)


if __name__ == "__main__":
    main()
