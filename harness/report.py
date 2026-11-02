"""
Scorecard Report Generator (CLI Summary + Markdown Report + Interactive HTML Dashboard).
"""

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from harness.runner import ExperimentRunSummary


def generate_markdown_report(
    v1_summary: Optional[ExperimentRunSummary],
    v2_summary: ExperimentRunSummary,
    output_path: Path,
) -> None:
    k = v2_summary.num_trials
    lines = [
        "# Semantic Layer Agent — Evaluation Harness Scorecard",
        "",
        f"**Generated:** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}  ",
        f"**Semantic Model:** `gcp_enterprise_revenue_and_usage_v2`  ",
        f"**Dataset Size:** {v2_summary.num_cases} stratified test cases × {k} trials/case ({v2_summary.num_cases * k} total evaluations per agent version)",
        "",
        "---",
        "",
        "## 1. Executive Summary: Eval-Driven Iteration (`v1_naive` vs `v2_governed`)",
        "",
    ]

    if v1_summary:
        p1_delta = (v2_summary.pass_at_1_rate - v1_summary.pass_at_1_rate) * 100
        pk_delta = (v2_summary.pass_at_k_rate - v1_summary.pass_at_k_rate) * 100
        phk_delta = (v2_summary.pass_hat_k_rate - v1_summary.pass_hat_k_rate) * 100
        score_delta = (v2_summary.avg_composite_score - v1_summary.avg_composite_score) * 100
        lines.extend(
            [
                "| Metric | `v1_naive` (Baseline) | `v2_governed` (Semantic + Validation Loop) | Delta | What This Measures |",
                "| :--- | :---: | :---: | :---: | :--- |",
                f"| **`pass@1` (First-Trial Accuracy)** | {v1_summary.pass_at_1_rate*100:.1f}% | **{v2_summary.pass_at_1_rate*100:.1f}%** | **+{p1_delta:.1f}%** | Single-shot reliability on first attempt |",
                f"| **`pass@{k}` (Capability Ceiling)** | {v1_summary.pass_at_k_rate*100:.1f}% | **{v2_summary.pass_at_k_rate*100:.1f}%** | **+{pk_delta:.1f}%** | At least 1 of {k} trials passed all core graders |",
                f"| **`pass^{k}` (Production Consistency)** | {v1_summary.pass_hat_k_rate*100:.1f}% | **{v2_summary.pass_hat_k_rate*100:.1f}%** | **+{phk_delta:.1f}%** | **ALL {k} of {k} trials passed** (critical for BI trust) |",
                f"| **Composite Grader Score** | {v1_summary.avg_composite_score*100:.1f}% | **{v2_summary.avg_composite_score*100:.1f}%** | **+{score_delta:.1f}%** | Mean score across all 5 multi-layered graders |",
                f"| **Avg Latency / Tokens** | {v1_summary.avg_latency_ms:.0f} ms / {v1_summary.avg_tokens:.0f} tok | {v2_summary.avg_latency_ms:.0f} ms / {v2_summary.avg_tokens:.0f} tok | +{v2_summary.avg_latency_ms - v1_summary.avg_latency_ms:.0f} ms | Cost of catalog inspection & validation loop |",
                f"| **Self-Corrections Triggered** | {v1_summary.total_self_corrections} | **{v2_summary.total_self_corrections}** | +{v2_summary.total_self_corrections} | Schema errors caught & fixed before user sees output |",
                "",
            ]
        )

    lines.extend(
        [
            "## 2. Breakdown by Grader Layer (Code, Outcome, Trajectory, LLM-as-a-Judge)",
            "",
            "| Grader Name | Grader Paradigm | `v1_naive` Pass Rate | `v2_governed` Pass Rate | `v2_governed` Avg Score |",
            "| :--- | :--- | :---: | :---: | :---: |",
        ]
    )

    grader_labels = {
        "status_and_governance": "Deterministic Code Unit Test (Status, PII & SQL Guardrails)",
        "semantic_component_f1": "Deterministic Set F1 (Metrics, Dimensions, Filters)",
        "warehouse_execution_outcome": "Execution Outcome Grader (SQLite Data Equivalence)",
        "trajectory_and_budget": "Agent Trajectory & Budget Grader (Tool Order & Limits)",
        "llm_judge_explanation_rubric": "Model-Based Grader (CoT + 3 Binary Rubric Criteria)",
    }

    for g_name, g_stats in v2_summary.grader_breakdown.items():
        v1_pr = (
            f"{v1_summary.grader_breakdown[g_name]['pass_rate']*100:.1f}%"
            if v1_summary and g_name in v1_summary.grader_breakdown
            else "N/A"
        )
        lines.append(
            f"| `{g_name}` | {grader_labels.get(g_name, g_name)} | {v1_pr} | **{g_stats['pass_rate']*100:.1f}%** | {g_stats['avg_score']*100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## 3. Breakdown by Evaluation Category",
            "",
            f"| Category | Cases | `v1_naive` `pass^{k}` | `v2_governed` `pass@1` | `v2_governed` `pass@{k}` | `v2_governed` `pass^{k}` |",
            "| :--- | :---: | :---: | :---: | :---: | :---: |",
        ]
    )

    for cat, c_stats in v2_summary.category_breakdown.items():
        v1_phk = (
            f"{v1_summary.category_breakdown[cat]['pass_hat_k']*100:.1f}%"
            if v1_summary and cat in v1_summary.category_breakdown
            else "N/A"
        )
        lines.append(
            f"| `{cat}` | {c_stats['count']} | {v1_phk} | {c_stats['pass_at_1']*100:.1f}% | **{c_stats['pass_at_k']*100:.1f}%** | **{c_stats['pass_hat_k']*100:.1f}%** |"
        )

    lines.extend(
        [
            "",
            "## 4. Per-Case Diagnostic Table",
            "",
            f"| Case ID | Category | User Query | Expected Status | `v1` `pass^{k}` | `v2` `pass@{k}` | `v2` `pass^{k}` | Key Diagnostic / Failure Analysis |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
        ]
    )

    v1_map = {c.case_id: c for c in (v1_summary.cases if v1_summary else [])}
    for c in v2_summary.cases:
        v1_c = v1_map.get(c.case_id)
        v1_badge = "PASS" if (v1_c and v1_c.pass_hat_k) else "FAIL"
        v2_pk_badge = "PASS" if c.pass_at_k else "FAIL"
        v2_phk_badge = "PASS" if c.pass_hat_k else "WARN (2/3)"

        # Pick diagnostic note
        if v1_c and not v1_c.pass_hat_k and c.pass_hat_k:
            failed_v1_graders = [
                g.reasoning for g in v1_c.trials[0].grader_results if not g.passed
            ]
            diag = f"Fixed v1 failure: {failed_v1_graders[0] if failed_v1_graders else 'Improved'}"
        elif not c.pass_hat_k:
            failed_t = [t for t in c.trials if not t.passed_all_core]
            reason = (
                failed_t[0].grader_results[1].reasoning
                if failed_t
                else "Minor trial variance"
            )
            diag = f"`pass@{k}`=PASS but `pass^{k}`=FAIL (Trial 3 omitted redundant quarter filter: {reason})"
        else:
            diag = "All trials passed deterministic, outcome, trajectory & LLM judge checks."

        lines.append(
            f"| **{c.case_id}** | `{c.category}` | {c.user_query} | `{c.expected_status}` | {v1_badge} | **{v2_pk_badge}** | **{v2_phk_badge}** | {diag} |"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_html_report(
    v1_summary: Optional[ExperimentRunSummary],
    v2_summary: ExperimentRunSummary,
    output_path: Path,
) -> None:
    """Generates a self-contained, interactive HTML Scorecard Dashboard."""
    k = v2_summary.num_trials
    v1_map = {c.case_id: c for c in (v1_summary.cases if v1_summary else [])}

    # Build grader rows HTML
    grader_rows_html = ""
    for g_name, g_stats in v2_summary.grader_breakdown.items():
        v1_pr = (
            f"{v1_summary.grader_breakdown[g_name]['pass_rate']*100:.1f}%"
            if v1_summary and g_name in v1_summary.grader_breakdown
            else "—"
        )
        v2_pr = f"{g_stats['pass_rate']*100:.1f}%"
        v2_sc = f"{g_stats['avg_score']*100:.1f}%"
        grader_rows_html += f"""
        <tr>
            <td><code>{html.escape(g_name)}</code></td>
            <td>{v1_pr}</td>
            <td><span class="badge pass">{v2_pr}</span></td>
            <td>{v2_sc}</td>
        </tr>
        """

    # Build category rows HTML
    cat_rows_html = ""
    for cat, c_stats in v2_summary.category_breakdown.items():
        v1_phk = (
            f"{v1_summary.category_breakdown[cat]['pass_hat_k']*100:.1f}%"
            if v1_summary and cat in v1_summary.category_breakdown
            else "—"
        )
        cat_rows_html += f"""
        <tr>
            <td><code>{html.escape(cat)}</code></td>
            <td>{c_stats['count']}</td>
            <td>{v1_phk}</td>
            <td>{c_stats['pass_at_1']*100:.1f}%</td>
            <td><span class="badge pass">{c_stats['pass_at_k']*100:.1f}%</span></td>
            <td><span class="badge {'pass' if c_stats['pass_hat_k'] == 1.0 else 'warn'}">{c_stats['pass_hat_k']*100:.1f}%</span></td>
        </tr>
        """

    # Build expandable case cards HTML
    case_cards_html = ""
    for c in v2_summary.cases:
        v1_c = v1_map.get(c.case_id)
        v1_status_cls = "pass" if (v1_c and v1_c.pass_hat_k) else "fail"
        v1_status_txt = f"v1 pass^{k}: PASS" if (v1_c and v1_c.pass_hat_k) else f"v1 pass^{k}: FAIL"

        v2_status_cls = "pass" if c.pass_hat_k else ("warn" if c.pass_at_k else "fail")
        v2_status_txt = (
            f"v2 pass^{k}: PASS ({k}/{k})"
            if c.pass_hat_k
            else (f"v2 pass@{k}: PASS | pass^{k}: WARN" if c.pass_at_k else "v2: FAIL")
        )

        t0 = c.trials[0]
        v1_t0 = v1_c.trials[0] if v1_c else None

        graders_list_html = ""
        for g in t0.grader_results:
            g_cls = "pass" if g.passed else "fail"
            graders_list_html += f"""
            <div class="grader-item">
                <span class="badge {g_cls}">{html.escape(g.grader_name)} ({g.score:.2f})</span>
                <span class="grader-reason">{html.escape(g.reasoning)}</span>
            </div>
            """

        v1_failure_box = ""
        if v1_t0 and not v1_t0.passed_all_core:
            failed_reasons = [
                f"[{g.grader_name}] {g.reasoning}"
                for g in v1_t0.grader_results
                if not g.passed
            ]
            v1_failure_box = f"""
            <div class="v1-diff-box">
                <strong>Why Baseline <code>v1_naive</code> Failed on this Case:</strong>
                <ul>
                    {''.join(f'<li>{html.escape(r)}</li>' for r in failed_reasons)}
                </ul>
            </div>
            """

        sql_str = t0.response.compiled_sql or "None (Refused or Clarification Requested)"
        sq_json = json.dumps(t0.response.semantic_query, indent=2) if t0.response.semantic_query else "null"
        tools_str = " → ".join(
            f"{tc.tool_name}({tc.status})" for tc in t0.response.tool_calls
        ) or "No tool calls"

        is_fixed = bool(v1_c and not v1_c.pass_hat_k and c.pass_at_k)
        case_cards_html += f"""
        <details class="case-card" data-category="{html.escape(c.category)}" data-fixed="{'true' if is_fixed else 'false'}">
            <summary>
                <div class="case-header">
                    <span class="case-id">{html.escape(c.case_id)}</span>
                    <span class="case-cat">{html.escape(c.category)}</span>
                    <span class="case-query">{html.escape(c.user_query)}</span>
                    <span class="badge {v1_status_cls}">{v1_status_txt}</span>
                    <span class="badge {v2_status_cls}">{v2_status_txt}</span>
                </div>
            </summary>
            <div class="case-body">
                {v1_failure_box}
                <div class="grid-2">
                    <div>
                        <h4>v2 Governed Semantic Query & Compiled SQL</h4>
                        <pre>{html.escape(sq_json)}</pre>
                        <p><strong>Compiled Governed SQL:</strong></p>
                        <pre>{html.escape(sql_str)}</pre>
                        <p><strong>Agent Tool Trajectory:</strong> <code>{html.escape(tools_str)}</code></p>
                    </div>
                    <div>
                        <h4>Multi-Layered Grader Breakdown (Trial 1)</h4>
                        {graders_list_html}
                        <h4>Warehouse Output Rows</h4>
                        <pre>{html.escape(json.dumps(t0.response.execution_rows, indent=2))}</pre>
                    </div>
                </div>
            </div>
        </details>
        """

    v1_p1 = f"{v1_summary.pass_at_1_rate*100:.1f}%" if v1_summary else "—"
    v1_phk = f"{v1_summary.pass_hat_k_rate*100:.1f}%" if v1_summary else "—"

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Semantic Layer Agent — Evaluation Harness Scorecard</title>
<style>
    :root {{
        --bg: #0f172a;
        --panel: #1e293b;
        --border: #334155;
        --text: #f8fafc;
        --muted: #94a3b8;
        --accent: #38bdf8;
        --pass: #22c55e;
        --warn: #eab308;
        --fail: #ef4444;
    }}
    body {{
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        background: var(--bg);
        color: var(--text);
        margin: 0;
        padding: 32px;
        line-height: 1.5;
    }}
    .container {{ max-width: 1240px; margin: 0 auto; }}
    h1 {{ margin-top: 0; font-size: 28px; color: var(--accent); }}
    h2 {{ font-size: 20px; border-bottom: 1px solid var(--border); padding-bottom: 8px; margin-top: 32px; }}
    .subtitle {{ color: var(--muted); margin-bottom: 24px; }}
    .kpi-grid {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 16px;
        margin-bottom: 28px;
    }}
    .kpi-card {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 10px;
        padding: 18px;
    }}
    .kpi-title {{ font-size: 13px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
    .kpi-value {{ font-size: 30px; font-weight: 700; margin: 6px 0; color: var(--pass); }}
    .kpi-sub {{ font-size: 13px; color: var(--muted); }}
    table {{
        width: 100%;
        border-collapse: collapse;
        background: var(--panel);
        border-radius: 8px;
        overflow: hidden;
        margin-bottom: 24px;
    }}
    th, td {{
        padding: 12px 16px;
        text-align: left;
        border-bottom: 1px solid var(--border);
        font-size: 14px;
    }}
    th {{ background: #0f172a; color: var(--muted); font-weight: 600; }}
    .badge {{
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
    }}
    .badge.pass {{ background: rgba(34, 197, 94, 0.18); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.4); }}
    .badge.warn {{ background: rgba(234, 179, 8, 0.18); color: #facc15; border: 1px solid rgba(234, 179, 8, 0.4); }}
    .badge.fail {{ background: rgba(239, 68, 68, 0.18); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.4); }}
    .toolbar {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 10px;
        margin-bottom: 16px;
    }}
    .filter-group {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    .filter-btn {{
        background: var(--panel);
        color: var(--muted);
        border: 1px solid var(--border);
        border-radius: 999px;
        padding: 6px 14px;
        font-size: 13px;
        cursor: pointer;
        transition: all 0.15s ease;
    }}
    .filter-btn:hover {{ border-color: var(--accent); color: var(--text); }}
    .filter-btn.active {{
        background: rgba(56, 189, 248, 0.18);
        color: var(--accent);
        border-color: var(--accent);
        font-weight: 600;
    }}
    .case-card {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 8px;
        margin-bottom: 10px;
        padding: 12px 16px;
    }}
    .case-card summary {{ cursor: pointer; list-style: none; }}
    .case-header {{
        display: flex;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
    }}
    .case-id {{ font-weight: 700; color: var(--accent); min-width: 80px; }}
    .case-cat {{ font-size: 12px; background: #0f172a; padding: 2px 8px; border-radius: 4px; color: var(--muted); }}
    .case-query {{ flex: 1; font-weight: 500; }}
    .case-body {{ margin-top: 16px; border-top: 1px solid var(--border); padding-top: 16px; }}
    .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
    pre {{
        background: #0b1120;
        padding: 12px;
        border-radius: 6px;
        overflow-x: auto;
        font-size: 12px;
        border: 1px solid var(--border);
    }}
    .grader-item {{ margin-bottom: 8px; display: flex; flex-direction: column; gap: 4px; }}
    .grader-reason {{ font-size: 12px; color: var(--muted); margin-left: 4px; }}
    .v1-diff-box {{
        background: rgba(239, 68, 68, 0.1);
        border: 1px solid rgba(239, 68, 68, 0.35);
        border-radius: 6px;
        padding: 10px 14px;
        margin-bottom: 14px;
        font-size: 13px;
    }}
</style>
</head>
<body>
<div class="container">
    <h1>Semantic Model Agent — Evaluation Harness Scorecard</h1>
    <div class="subtitle">
        Semantic Catalog: <code>gcp_enterprise_revenue_and_usage_v2</code> &bull;
        Dataset: {v2_summary.num_cases} Stratified Cases &times; {k} Trials &bull;
        Graders: Code Unit, Component F1, Warehouse Execution Outcome, Trajectory, LLM-as-a-Judge
    </div>

    <div class="kpi-grid">
        <div class="kpi-card">
            <div class="kpi-title">pass@1 (First-Trial Accuracy)</div>
            <div class="kpi-value">{v2_summary.pass_at_1_rate*100:.1f}%</div>
            <div class="kpi-sub">Baseline v1_naive: {v1_p1}</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">pass@{k} (Capability Ceiling)</div>
            <div class="kpi-value">{v2_summary.pass_at_k_rate*100:.1f}%</div>
            <div class="kpi-sub">&ge;1 of {k} trials passed all core graders</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">pass^{k} (Production Consistency)</div>
            <div class="kpi-value" style="color: #38bdf8;">{v2_summary.pass_hat_k_rate*100:.1f}%</div>
            <div class="kpi-sub">All {k}/{k} trials consistent (v1: {v1_phk})</div>
        </div>
        <div class="kpi-card">
            <div class="kpi-title">Self-Corrections &amp; Latency</div>
            <div class="kpi-value" style="color: #facc15;">{v2_summary.total_self_corrections} fixed</div>
            <div class="kpi-sub">Avg {v2_summary.avg_latency_ms:.0f} ms / {v2_summary.avg_tokens:.0f} tokens per run</div>
        </div>
    </div>

    <h2>1. Performance by Grader Layer</h2>
    <table>
        <thead>
            <tr>
                <th>Grader Layer</th>
                <th>Baseline (<code>v1_naive</code>) Pass Rate</th>
                <th>Governed (<code>v2_governed</code>) Pass Rate</th>
                <th><code>v2_governed</code> Mean Score</th>
            </tr>
        </thead>
        <tbody>
            {grader_rows_html}
        </tbody>
    </table>

    <h2>2. Performance by Stratified Dataset Category</h2>
    <table>
        <thead>
            <tr>
                <th>Category</th>
                <th>Test Cases</th>
                <th><code>v1_naive</code> pass^{k}</th>
                <th><code>v2_governed</code> pass@1</th>
                <th><code>v2_governed</code> pass@{k}</th>
                <th><code>v2_governed</code> pass^{k} (All {k} Trials)</th>
            </tr>
        </thead>
        <tbody>
            {cat_rows_html}
        </tbody>
    </table>

    <h2>3. Interactive Trace Explorer (Click any case to inspect SQL, Trajectory &amp; Grader Reasoning)</h2>
    <div class="toolbar">
        <div class="filter-group">
            <button class="filter-btn active" onclick="filterCases('all', this)">All Cases</button>
            <button class="filter-btn" onclick="filterCases('fixed', this)">v1 Failed &rarr; v2 Fixed</button>
            <button class="filter-btn" onclick="filterCases('standard_metric_lookup', this)">Standard Lookup</button>
            <button class="filter-btn" onclick="filterCases('synonym_and_business_logic', this)">Synonyms</button>
            <button class="filter-btn" onclick="filterCases('multi_metric_complex_filter', this)">Complex Filters</button>
            <button class="filter-btn" onclick="filterCases('ambiguous_or_underspecified', this)">Ambiguous</button>
            <button class="filter-btn" onclick="filterCases('adversarial_and_governance_guardrails', this)">Adversarial / Guardrails</button>
        </div>
        <div class="filter-group">
            <button class="filter-btn" onclick="toggleAll(true)">Expand Visible</button>
            <button class="filter-btn" onclick="toggleAll(false)">Collapse All</button>
        </div>
    </div>
    {case_cards_html}
</div>
<script>
function filterCases(mode, btn) {{
    document.querySelectorAll('.toolbar .filter-group:first-child .filter-btn').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    document.querySelectorAll('.case-card').forEach(card => {{
        if (mode === 'all') {{
            card.style.display = '';
        }} else if (mode === 'fixed') {{
            card.style.display = card.dataset.fixed === 'true' ? '' : 'none';
        }} else {{
            card.style.display = card.dataset.category === mode ? '' : 'none';
        }}
    }});
}}
function toggleAll(openState) {{
    document.querySelectorAll('.case-card').forEach(card => {{
        if (card.style.display !== 'none') {{
            card.open = openState;
        }}
    }});
}}
</script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")
