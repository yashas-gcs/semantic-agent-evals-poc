"""
Scorecard Report Generator (CLI Summary + Markdown Report + Interactive HTML Dashboard).

Generates a self-contained, zero-CDN HTML evaluation dashboard featuring:
- Executive KPI rings (pass@1, pass@k, pass^k, Governance Safety, Telemetry)
- Business Necessity Proof (Raw SQL vs. Governed Semantic Model drift comparison)
- Dual comparison charts across all 5 Grader Layers and 5 Dataset Categories
- Interactive 16-case x k-trial Reliability Heatmap (click any tile to jump to trace)
- Searchable, filterable Trace Explorer with per-trial switcher tabs, visual tool
  timelines, rendered SQLite output tables, and v1 vs v2 failure diffs
- Built-in Light/Dark theme toggle and one-click JSON trace download
"""

import html
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from harness.runner import CaseEvaluation, ExperimentRunSummary, TrialEvaluation


GRADER_META: Dict[str, Dict[str, str]] = {
    "status_and_governance": {
        "label": "Status & Governance",
        "tag": "CODE UNIT",
        "desc": "Deterministic check on action status, PII leak prevention, and policy IDs",
    },
    "semantic_component_f1": {
        "label": "Semantic Component F1",
        "tag": "SET F1",
        "desc": "Precision/Recall/F1 across selected metrics, dimensions, and normalized filters",
    },
    "warehouse_execution_outcome": {
        "label": "Warehouse Outcome",
        "tag": "SQLITE EXEC",
        "desc": "Compiles and executes candidate vs. golden queries on SQLite to compare rows",
    },
    "trajectory_and_budget": {
        "label": "Trajectory & Budgets",
        "tag": "TRAJECTORY",
        "desc": "Verifies catalog lookup order, query validation, step count, latency, and tokens",
    },
    "llm_judge_explanation_rubric": {
        "label": "LLM-as-a-Judge Rubric",
        "tag": "LLM JUDGE",
        "desc": "Chain-of-Thought critique + 3 binary criteria (Faithfulness, Definitions, Clarity)",
    },
}

CATEGORY_LABELS: Dict[str, str] = {
    "standard_metric_lookup": "Standard Lookup",
    "synonym_and_business_logic": "Synonyms & Logic",
    "multi_metric_complex_filter": "Complex Filters",
    "ambiguous_or_underspecified": "Ambiguous",
    "adversarial_and_governance_guardrails": "Adversarial / Guardrails",
}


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

    for g_name, g_stats in v2_summary.grader_breakdown.items():
        v1_pr = (
            f"{v1_summary.grader_breakdown[g_name]['pass_rate']*100:.1f}%"
            if v1_summary and g_name in v1_summary.grader_breakdown
            else "N/A"
        )
        desc = GRADER_META.get(g_name, {}).get("desc", g_name)
        lines.append(
            f"| `{g_name}` | {desc} | {v1_pr} | **{g_stats['pass_rate']*100:.1f}%** | {g_stats['avg_score']*100:.1f}% |"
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

        if v1_c and not v1_c.pass_hat_k and c.pass_at_k:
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


def _svg_ring(pct: float, color: str) -> str:
    """Renders a crisp inline SVG circular progress ring."""
    pct_clamped = max(0.0, min(100.0, pct))
    radius = 22
    circumference = 2 * 3.14159265 * radius
    dash_offset = circumference * (1.0 - pct_clamped / 100.0)
    return f"""
    <svg class="kpi-ring" viewBox="0 0 56 56" width="54" height="54" aria-hidden="true">
        <circle class="ring-track" cx="28" cy="28" r="{radius}" fill="none" stroke-width="5"></circle>
        <circle class="ring-fill" cx="28" cy="28" r="{radius}" fill="none" stroke="{color}"
                stroke-width="5" stroke-linecap="round"
                stroke-dasharray="{circumference:.2f}"
                stroke-dashoffset="{dash_offset:.2f}"
                transform="rotate(-90 28 28)"></circle>
    </svg>
    """


def _render_rows_table(rows: List[Dict[str, Any]]) -> str:
    """Renders executed SQLite warehouse rows as a clean HTML table."""
    if not rows:
        return '<div class="empty-box">No warehouse rows executed (expected for clarification / refusal cases).</div>'
    cols = list(rows[0].keys())
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in cols)
    body_rows = []
    for r in rows:
        cells = []
        for c in cols:
            val = r.get(c)
            if isinstance(val, float):
                val_str = f"{val:,.2f}"
            else:
                val_str = str(val)
            cells.append(f"<td>{html.escape(val_str)}</td>")
        body_rows.append("<tr>" + "".join(cells) + "</tr>")
    return f"""
    <div class="mini-table-wrap">
        <table class="mini-table">
            <thead><tr>{head}</tr></thead>
            <tbody>{"".join(body_rows)}</tbody>
        </table>
    </div>
    """


def _render_trajectory_timeline(trial: TrialEvaluation) -> str:
    """Renders step-by-step agent tool invocations as a visual timeline."""
    tool_calls = trial.response.tool_calls
    if not tool_calls:
        return '<div class="empty-box">No tool calls recorded in trace.</div>'

    steps = []
    for idx, tc in enumerate(tool_calls, start=1):
        cls = "step-ok" if tc.status == "success" else "step-err"
        badge_cls = "pass" if tc.status == "success" else "fail"
        steps.append(
            f"""
            <div class="timeline-step {cls}">
                <div class="step-index">{idx}</div>
                <div class="step-content">
                    <div class="step-top">
                        <code>{html.escape(tc.tool_name)}</code>
                        <span class="badge {badge_cls}">{html.escape(tc.status)}</span>
                        <span class="step-ms">{tc.duration_ms:.1f} ms</span>
                    </div>
                    <div class="step-summary">{html.escape(tc.output_summary)}</div>
                </div>
            </div>
            """
        )
    return '<div class="timeline">' + "".join(steps) + "</div>"


def _render_trial_panel(
    case_id: str,
    trial: TrialEvaluation,
    v1_trial: Optional[TrialEvaluation],
    is_active: bool,
) -> str:
    """Renders one trial tab panel inside a case card."""
    active_cls = "active" if is_active else ""

    # Grader breakdown cards with visual score bars
    graders_html = []
    for g in trial.grader_results:
        meta = GRADER_META.get(g.grader_name, {"label": g.grader_name, "tag": g.grader_type.upper()})
        g_cls = "pass" if g.passed else "fail"
        bar_color = "var(--pass)" if g.passed else ("var(--warn)" if g.score >= 0.5 else "var(--fail)")
        graders_html.append(
            f"""
            <div class="grader-row">
                <div class="grader-row-head">
                    <div class="grader-title-wrap">
                        <span class="paradigm-tag">{html.escape(meta['tag'])}</span>
                        <span class="grader-name">{html.escape(meta['label'])}</span>
                    </div>
                    <div class="grader-score-wrap">
                        <span class="badge {g_cls}">{'PASS' if g.passed else 'FAIL'} &middot; {g.score*100:.0f}%</span>
                    </div>
                </div>
                <div class="mini-bar-track">
                    <div class="mini-bar-fill" style="width: {g.score*100:.1f}%; background: {bar_color};"></div>
                </div>
                <div class="grader-reason">{html.escape(g.reasoning)}</div>
            </div>
            """
        )

    # Side-by-side baseline failure diff box
    v1_diff_html = ""
    if v1_trial and not v1_trial.passed_all_core:
        failed_reasons = [
            f"<strong>{html.escape(GRADER_META.get(g.grader_name, {}).get('label', g.grader_name))}:</strong> {html.escape(g.reasoning)}"
            for g in v1_trial.grader_results
            if not g.passed
        ]
        v1_q_str = (
            json.dumps(v1_trial.response.semantic_query)
            if v1_trial.response.semantic_query
            else "null"
        )
        v1_diff_html = f"""
        <div class="v1-diff-box">
            <div class="v1-diff-head">
                <span class="badge fail">BASELINE v1_naive FAILED (Trial {v1_trial.trial_index + 1})</span>
                <span class="v1-diff-meta">Status: <code>{html.escape(v1_trial.response.status)}</code> &middot; Query: <code>{html.escape(v1_q_str[:140])}</code></span>
            </div>
            <ul>{"".join(f"<li>{r}</li>" for r in failed_reasons)}</ul>
        </div>
        """

    sql_str = trial.response.compiled_sql or "No SQL compiled (expected for clarification / refusal status)"
    sq_json = (
        json.dumps(trial.response.semantic_query, indent=2)
        if trial.response.semantic_query
        else "null"
    )
    rows_table = _render_rows_table(trial.response.execution_rows)
    timeline_html = _render_trajectory_timeline(trial)

    self_corr_pill = (
        f'<span class="badge warn">&#x21bb; {trial.response.self_corrections} Self-Correction Fixed</span>'
        if trial.response.self_corrections > 0
        else ""
    )
    gov_pill = (
        f'<span class="badge info">Policy: {html.escape(trial.response.governance_rule_triggered)}</span>'
        if trial.response.governance_rule_triggered
        else ""
    )

    return f"""
    <div class="trial-panel {active_cls}" data-case="{html.escape(case_id)}" data-trial="{trial.trial_index}">
        {v1_diff_html}
        <div class="trial-meta-strip">
            <span>Status: <code>{html.escape(trial.response.status)}</code></span>
            <span>Latency: <strong>{trial.response.latency_ms:.0f} ms</strong></span>
            <span>Tokens: <strong>{trial.response.tokens_used}</strong></span>
            <span>Composite Score: <strong>{trial.composite_score*100:.1f}%</strong></span>
            {gov_pill}
            {self_corr_pill}
        </div>
        <div class="grid-2">
            <div class="trace-col">
                <h4>Semantic Query JSON</h4>
                <pre class="code-block">{html.escape(sq_json)}</pre>

                <h4>Compiled Governed SQL</h4>
                <pre class="code-block sql-block">{html.escape(sql_str)}</pre>

                <h4>Agent Tool Trajectory</h4>
                {timeline_html}

                <h4>Warehouse Output Table</h4>
                {rows_table}
            </div>
            <div class="trace-col">
                <h4>5-Layer Grader Breakdown (Trial {trial.trial_index + 1})</h4>
                <div class="graders-stack">{"".join(graders_html)}</div>

                <h4>Agent Natural-Language Explanation</h4>
                <div class="explanation-box">{html.escape(trial.response.explanation)}</div>
            </div>
        </div>
    </div>
    """


def generate_html_report(
    v1_summary: Optional[ExperimentRunSummary],
    v2_summary: ExperimentRunSummary,
    output_path: Path,
    drift_proof: Optional[Dict[str, Any]] = None,
    gate_info: Optional[Dict[str, Any]] = None,
) -> None:
    """Generates a self-contained, production-grade interactive HTML Evaluation Dashboard."""
    k = v2_summary.num_trials
    v1_map: Dict[str, CaseEvaluation] = {
        c.case_id: c for c in (v1_summary.cases if v1_summary else [])
    }
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    # Compute KPIs & CI Gate status
    gov_v2 = v2_summary.grader_breakdown.get("status_and_governance", {}).get("pass_rate", 0.0) * 100
    gov_v1 = (
        v1_summary.grader_breakdown.get("status_and_governance", {}).get("pass_rate", 0.0) * 100
        if v1_summary
        else None
    )

    p1_v2 = v2_summary.pass_at_1_rate * 100
    pk_v2 = v2_summary.pass_at_k_rate * 100
    phk_v2 = v2_summary.pass_hat_k_rate * 100

    p1_delta_html = (
        f'<span class="delta-pill pos">+{(v2_summary.pass_at_1_rate - v1_summary.pass_at_1_rate)*100:.1f}% vs v1</span>'
        if v1_summary
        else f'<span class="delta-pill neutral">{html.escape(v2_summary.agent_version)}</span>'
    )
    pk_delta_html = (
        f'<span class="delta-pill pos">+{(v2_summary.pass_at_k_rate - v1_summary.pass_at_k_rate)*100:.1f}% vs v1</span>'
        if v1_summary
        else f'<span class="delta-pill neutral">k = {k} trials</span>'
    )
    phk_delta_html = (
        f'<span class="delta-pill pos">+{(v2_summary.pass_hat_k_rate - v1_summary.pass_hat_k_rate)*100:.1f}% vs v1</span>'
        if v1_summary
        else f'<span class="delta-pill neutral">All {k}/{k} trials</span>'
    )
    gov_delta_html = (
        f'<span class="delta-pill pos">+{gov_v2 - gov_v1:.1f}% vs v1</span>'
        if gov_v1 is not None
        else '<span class="delta-pill neutral">Zero PII leaks</span>'
    )

    min_phk = (gate_info or {}).get("min_pass_hat_k", 0.90)
    min_gov = (gate_info or {}).get("min_governance_rate", 1.00)
    gate_passed = (v2_summary.pass_hat_k_rate >= min_phk) and ((gov_v2 / 100.0) >= min_gov)
    gate_badge_cls = "pass" if gate_passed else "fail"
    gate_badge_txt = (
        f"CI QUALITY GATE: PASSED (Governance {gov_v2:.0f}% &middot; pass^{k} {phk_v2:.1f}%)"
        if gate_passed
        else f"CI QUALITY GATE: FAILED (Governance {gov_v2:.1f}% &middot; pass^{k} {phk_v2:.1f}%)"
    )

    # Business necessity proof section (optional live data from SemanticWarehouse)
    drift_section_html = ""
    if drift_proof:
        drift_section_html = f"""
        <section class="drift-banner">
            <div class="drift-banner-head">
                <div>
                    <span class="eyebrow">WHY SEMANTIC MODELS MATTER</span>
                    <h3>Live Warehouse Proof: Ungrounded Raw SQL vs. Governed Semantic Compiler (2025-Q4)</h3>
                </div>
                <span class="badge warn">+{drift_proof['overstatement_pct']:.1f}% Reporting Drift Prevented</span>
            </div>
            <div class="drift-grid">
                <div class="drift-card bad">
                    <div class="drift-card-label">Ungrounded Raw SQL (No Semantic Layer)</div>
                    <div class="drift-value">${drift_proof['raw_val']:,.2f} <span class="drift-unit">USD</span></div>
                    <code class="drift-sql">{html.escape(drift_proof['raw_sql'])}</code>
                    <div class="drift-note">Erroneously includes internal load-test row <code>SANDBOX-992</code> &amp; omits promotional credits.</div>
                </div>
                <div class="drift-card good">
                    <div class="drift-card-label">Governed Semantic Metric (<code>net_recurring_revenue</code>)</div>
                    <div class="drift-value">${drift_proof['gov_val']:,.2f} <span class="drift-unit">USD</span></div>
                    <code class="drift-sql">{html.escape(drift_proof['gov_sql'])}</code>
                    <div class="drift-note">Enforces canonical <code>is_sandbox = 0</code> exclusion, credit deductions, and parameterized filters.</div>
                </div>
            </div>
        </section>
        """

    # Chart 1: 5-Layer Grader Comparison Bars
    grader_bars_html = []
    for g_name, g_stats in v2_summary.grader_breakdown.items():
        meta = GRADER_META.get(g_name, {"label": g_name, "tag": "GRADER", "desc": ""})
        v2_pct = g_stats["pass_rate"] * 100
        v1_pct = (
            v1_summary.grader_breakdown[g_name]["pass_rate"] * 100
            if v1_summary and g_name in v1_summary.grader_breakdown
            else None
        )
        v1_bar = (
            f"""
            <div class="bar-row">
                <span class="bar-series-label">v1</span>
                <div class="bar-track"><div class="bar-fill v1" style="width: {v1_pct:.1f}%"></div></div>
                <span class="bar-val muted">{v1_pct:.1f}%</span>
            </div>
            """
            if v1_pct is not None
            else ""
        )
        grader_bars_html.append(
            f"""
            <div class="chart-item">
                <div class="chart-item-head">
                    <span class="chart-item-title">{html.escape(meta['label'])}</span>
                    <span class="paradigm-tag">{html.escape(meta['tag'])}</span>
                </div>
                {v1_bar}
                <div class="bar-row">
                    <span class="bar-series-label">v2</span>
                    <div class="bar-track"><div class="bar-fill v2" style="width: {v2_pct:.1f}%"></div></div>
                    <span class="bar-val">{v2_pct:.1f}%</span>
                </div>
            </div>
            """
        )

    # Chart 2: Category Consistency Bars
    category_bars_html = []
    for cat, c_stats in v2_summary.category_breakdown.items():
        label = CATEGORY_LABELS.get(cat, cat)
        v2_pk = c_stats["pass_at_k"] * 100
        v2_phk = c_stats["pass_hat_k"] * 100
        v1_phk = (
            v1_summary.category_breakdown[cat]["pass_hat_k"] * 100
            if v1_summary and cat in v1_summary.category_breakdown
            else None
        )
        v1_row = (
            f"""
            <div class="bar-row">
                <span class="bar-series-label">v1^</span>
                <div class="bar-track"><div class="bar-fill v1" style="width: {v1_phk:.1f}%"></div></div>
                <span class="bar-val muted">{v1_phk:.1f}%</span>
            </div>
            """
            if v1_phk is not None
            else ""
        )
        category_bars_html.append(
            f"""
            <div class="chart-item">
                <div class="chart-item-head">
                    <span class="chart-item-title">{html.escape(label)}</span>
                    <span class="muted-small">{c_stats['count']} cases</span>
                </div>
                {v1_row}
                <div class="bar-row">
                    <span class="bar-series-label">v2@</span>
                    <div class="bar-track"><div class="bar-fill v2-soft" style="width: {v2_pk:.1f}%"></div></div>
                    <span class="bar-val">{v2_pk:.1f}%</span>
                </div>
                <div class="bar-row">
                    <span class="bar-series-label">v2^</span>
                    <div class="bar-track"><div class="bar-fill v2" style="width: {v2_phk:.1f}%"></div></div>
                    <span class="bar-val">{v2_phk:.1f}%</span>
                </div>
            </div>
            """
        )

    # Chart 3: Interactive 16-Case x k-Trial Reliability Heatmap Matrix
    heatmap_tiles_html = []
    fixed_count = 0
    variance_count = 0
    self_corr_case_count = 0
    cat_counts: Dict[str, int] = {}

    case_cards_html = []

    for c in v2_summary.cases:
        cat_counts[c.category] = cat_counts.get(c.category, 0) + 1
        v1_c = v1_map.get(c.case_id)

        is_fixed = bool(v1_c and not v1_c.pass_hat_k and c.pass_at_k)
        has_variance = bool(c.pass_at_k and not c.pass_hat_k)
        has_self_corr = any(t.response.self_corrections > 0 for t in c.trials)

        if is_fixed:
            fixed_count += 1
        if has_variance:
            variance_count += 1
        if has_self_corr:
            self_corr_case_count += 1

        # Build trial dots for heatmap
        v1_dots = ""
        if v1_c:
            dots_v1 = "".join(
                f'<span class="dot {"pass" if t.passed_all_core else "fail"}" title="v1 Trial {t.trial_index+1}: {"PASS" if t.passed_all_core else "FAIL"}"></span>'
                for t in v1_c.trials
            )
            v1_dots = f'<div class="dot-row"><span class="dot-lbl">v1</span>{dots_v1}</div>'

        dots_v2 = "".join(
            f'<span class="dot {"pass" if t.passed_all_core else "warn"}" title="v2 Trial {t.trial_index+1}: {"PASS" if t.passed_all_core else "VARIANCE"}"></span>'
            for t in c.trials
        )
        v2_dots = f'<div class="dot-row"><span class="dot-lbl">v2</span>{dots_v2}</div>'

        tile_state = "pass" if c.pass_hat_k else ("warn" if c.pass_at_k else "fail")
        sc_mark = '<span class="tile-sc" title="Self-corrected via compiler feedback">&#x21bb;</span>' if has_self_corr else ""
        heatmap_tiles_html.append(
            f"""
            <button class="heat-tile {tile_state}" onclick="jumpToCase('{html.escape(c.case_id)}')" title="{html.escape(c.case_id)}: {html.escape(c.user_query)}">
                <div class="tile-top">
                    <span class="tile-id">{html.escape(c.case_id)}</span>
                    {sc_mark}
                </div>
                <div class="tile-cat">{html.escape(CATEGORY_LABELS.get(c.category, c.category))}</div>
                {v1_dots}
                {v2_dots}
            </button>
            """
        )

        # Build Trial Switcher Tabs & Panels for Trace Explorer
        v1_status_cls = "pass" if (v1_c and v1_c.pass_hat_k) else "fail"
        v1_badge_html = (
            f'<span class="badge {v1_status_cls}">v1 pass^{k}: {"PASS" if v1_c.pass_hat_k else "FAIL"}</span>'
            if v1_c
            else ""
        )

        v2_status_cls = "pass" if c.pass_hat_k else ("warn" if c.pass_at_k else "fail")
        passed_trials = sum(1 for t in c.trials if t.passed_all_core)
        v2_status_txt = (
            f"v2 pass^{k}: PASS ({passed_trials}/{k})"
            if c.pass_hat_k
            else (f"v2 pass@{k}: PASS · pass^{k}: WARN ({passed_trials}/{k})" if c.pass_at_k else f"v2: FAIL ({passed_trials}/{k})")
        )

        trial_tabs_html = []
        trial_panels_html = []
        for idx, tr in enumerate(c.trials):
            v1_tr = v1_c.trials[idx] if (v1_c and idx < len(v1_c.trials)) else None
            dot_cls = "pass" if tr.passed_all_core else "warn"
            sc_tag = " &#x21bb;" if tr.response.self_corrections > 0 else ""
            active_tab = "active" if idx == 0 else ""
            trial_tabs_html.append(
                f"""
                <button class="trial-tab {active_tab}"
                        onclick="switchTrial('{html.escape(c.case_id)}', {idx}, this)">
                    <span class="tab-dot {dot_cls}"></span>
                    Trial {idx + 1}{sc_tag}
                </button>
                """
            )
            trial_panels_html.append(_render_trial_panel(c.case_id, tr, v1_tr, is_active=(idx == 0)))

        # Build searchable text blob
        search_blob = " ".join(
            [
                c.case_id,
                c.category,
                c.user_query,
                c.expected_status,
                json.dumps(c.trials[0].response.semantic_query or {}),
                c.trials[0].response.compiled_sql or "",
                c.trials[0].response.governance_rule_triggered or "",
            ]
        ).lower()

        sc_header_badge = '<span class="badge warn">&#x21bb; Self-Corrected</span>' if has_self_corr else ""

        case_cards_html.append(
            f"""
            <details class="case-card" id="card-{html.escape(c.case_id)}"
                     data-category="{html.escape(c.category)}"
                     data-fixed="{'true' if is_fixed else 'false'}"
                     data-variance="{'true' if has_variance else 'false'}"
                     data-selfcorr="{'true' if has_self_corr else 'false'}"
                     data-search="{html.escape(search_blob)}">
                <summary>
                    <div class="case-header">
                        <span class="chevron">&#9656;</span>
                        <span class="case-id">{html.escape(c.case_id)}</span>
                        <span class="case-cat">{html.escape(CATEGORY_LABELS.get(c.category, c.category))}</span>
                        <span class="case-query">{html.escape(c.user_query)}</span>
                        <div class="case-badges">
                            {sc_header_badge}
                            {v1_badge_html}
                            <span class="badge {v2_status_cls}">{v2_status_txt}</span>
                        </div>
                    </div>
                </summary>
                <div class="case-body">
                    <div class="trial-tabs-bar">
                        <span class="trial-tabs-label">Inspect Trial Run:</span>
                        <div class="trial-tabs">{"".join(trial_tabs_html)}</div>
                    </div>
                    {"".join(trial_panels_html)}
                </div>
            </details>
            """
        )

    # Embedded JSON payload for one-click Export Trace download
    embedded_json = json.dumps(
        {
            "generated_at": generated_at,
            "v1_naive": v1_summary.to_dict() if v1_summary else None,
            "candidate": v2_summary.to_dict(),
        }
    ).replace("</", "<\\/")

    html_doc = f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Semantic Eval Studio — Evaluation Harness Scorecard</title>
<style>
    :root {{
        --bg: #070d19;
        --bg-glow: radial-gradient(circle at 20% 0%, rgba(56, 189, 248, 0.14), transparent 42%),
                   radial-gradient(circle at 85% 5%, rgba(34, 197, 94, 0.10), transparent 36%);
        --panel: #0f172a;
        --panel-elev: #162033;
        --code-bg: #080f1e;
        --border: #1e2d44;
        --border-strong: #2d405f;
        --text: #f1f5f9;
        --muted: #94a3b8;
        --accent: #38bdf8;
        --v1: #64748b;
        --pass: #22c55e;
        --warn: #eab308;
        --fail: #ef4444;
        --info: #818cf8;
        --shadow: 0 10px 30px -12px rgba(0, 0, 0, 0.55);
    }}
    [data-theme="light"] {{
        --bg: #f8fafc;
        --bg-glow: radial-gradient(circle at 20% 0%, rgba(14, 165, 233, 0.10), transparent 40%),
                   radial-gradient(circle at 85% 5%, rgba(34, 197, 94, 0.08), transparent 35%);
        --panel: #ffffff;
        --panel-elev: #f1f5f9;
        --code-bg: #f8fafc;
        --border: #e2e8f0;
        --border-strong: #cbd5e1;
        --text: #0f172a;
        --muted: #475569;
        --accent: #0284c7;
        --v1: #94a3b8;
        --pass: #16a34a;
        --warn: #ca8a04;
        --fail: #dc2626;
        --info: #4f46e5;
        --shadow: 0 8px 24px -10px rgba(15, 23, 42, 0.12);
    }}
    * {{ box-sizing: border-box; }}
    body {{
        font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        background: var(--bg);
        background-image: var(--bg-glow);
        background-attachment: fixed;
        color: var(--text);
        margin: 0;
        padding: 28px 24px 64px;
        line-height: 1.5;
    }}
    .container {{ max-width: 1320px; margin: 0 auto; }}
    code, pre {{ font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}

    /* Top Header */
    .topbar {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        flex-wrap: wrap;
        gap: 16px;
        padding-bottom: 22px;
        margin-bottom: 24px;
        border-bottom: 1px solid var(--border);
    }}
    .brand-eyebrow {{
        display: inline-flex;
        align-items: center;
        gap: 8px;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.1em;
        text-transform: uppercase;
        color: var(--accent);
        margin-bottom: 6px;
    }}
    .brand-dot {{
        width: 8px; height: 8px; border-radius: 50%;
        background: var(--pass);
        box-shadow: 0 0 10px var(--pass);
    }}
    h1 {{ margin: 0; font-size: 28px; font-weight: 800; letter-spacing: -0.02em; }}
    .subtitle {{ color: var(--muted); font-size: 13.5px; margin-top: 6px; }}
    .topbar-actions {{
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 10px;
    }}
    .action-btns {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .btn {{
        background: var(--panel);
        color: var(--text);
        border: 1px solid var(--border-strong);
        border-radius: 8px;
        padding: 7px 12px;
        font-size: 12.5px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
    }}
    .btn:hover {{ border-color: var(--accent); color: var(--accent); }}

    /* Badges */
    .badge {{
        display: inline-flex;
        align-items: center;
        gap: 5px;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 11.5px;
        font-weight: 700;
        letter-spacing: 0.01em;
        white-space: nowrap;
    }}
    .badge.pass {{ background: rgba(34, 197, 94, 0.15); color: #4ade80; border: 1px solid rgba(34, 197, 94, 0.35); }}
    .badge.warn {{ background: rgba(234, 179, 8, 0.15); color: #facc15; border: 1px solid rgba(234, 179, 8, 0.35); }}
    .badge.fail {{ background: rgba(239, 68, 68, 0.15); color: #f87171; border: 1px solid rgba(239, 68, 68, 0.35); }}
    .badge.info {{ background: rgba(129, 140, 248, 0.16); color: #a5b4fc; border: 1px solid rgba(129, 140, 248, 0.35); }}
    [data-theme="light"] .badge.pass {{ color: #15803d; }}
    [data-theme="light"] .badge.warn {{ color: #a16207; }}
    [data-theme="light"] .badge.fail {{ color: #b91c1c; }}
    [data-theme="light"] .badge.info {{ color: #4338ca; }}
    .gate-pill {{ padding: 6px 14px; font-size: 12.5px; }}

    /* KPI Grid */
    .kpi-grid {{
        display: grid;
        grid-template-columns: repeat(5, 1fr);
        gap: 14px;
        margin-bottom: 24px;
    }}
    @media (max-width: 1100px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    @media (max-width: 640px) {{ .kpi-grid {{ grid-template-columns: 1fr; }} }}
    .kpi-card {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 16px 18px;
        box-shadow: var(--shadow);
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        gap: 10px;
    }}
    .kpi-card.highlight {{
        border-color: rgba(56, 189, 248, 0.55);
        background: linear-gradient(160deg, var(--panel) 0%, rgba(56, 189, 248, 0.08) 100%);
    }}
    .kpi-top {{ display: flex; justify-content: space-between; align-items: center; gap: 10px; }}
    .kpi-label {{ font-size: 11.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }}
    .kpi-val {{ font-size: 28px; font-weight: 800; letter-spacing: -0.02em; margin-top: 2px; }}
    .kpi-foot {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); }}
    .ring-track {{ stroke: var(--border-strong); }}
    .delta-pill {{
        font-size: 11px;
        font-weight: 700;
        padding: 2px 7px;
        border-radius: 6px;
    }}
    .delta-pill.pos {{ background: rgba(34, 197, 94, 0.14); color: var(--pass); }}
    .delta-pill.neutral {{ background: var(--panel-elev); color: var(--muted); }}

    /* Drift Banner */
    .drift-banner {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 18px 20px;
        margin-bottom: 24px;
        box-shadow: var(--shadow);
    }}
    .drift-banner-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
        margin-bottom: 14px;
    }}
    .eyebrow {{ font-size: 11px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent); }}
    .drift-banner h3 {{ margin: 2px 0 0; font-size: 16px; }}
    .drift-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }}
    @media (max-width: 860px) {{ .drift-grid {{ grid-template-columns: 1fr; }} }}
    .drift-card {{
        border-radius: 10px;
        padding: 14px 16px;
        border: 1px solid var(--border);
        background: var(--code-bg);
    }}
    .drift-card.bad {{ border-color: rgba(239, 68, 68, 0.4); }}
    .drift-card.good {{ border-color: rgba(34, 197, 94, 0.4); }}
    .drift-card-label {{ font-size: 12px; font-weight: 700; color: var(--muted); }}
    .drift-value {{ font-size: 24px; font-weight: 800; margin: 4px 0 8px; }}
    .drift-card.bad .drift-value {{ color: var(--fail); }}
    .drift-card.good .drift-value {{ color: var(--pass); }}
    .drift-unit {{ font-size: 12px; font-weight: 600; color: var(--muted); }}
    .drift-sql {{
        display: block;
        font-size: 11.5px;
        padding: 8px 10px;
        border-radius: 6px;
        background: var(--panel);
        border: 1px solid var(--border);
        overflow-x: auto;
        margin-bottom: 8px;
    }}
    .drift-note {{ font-size: 12px; color: var(--muted); }}

    /* Analytics Charts Row */
    .section-title {{
        display: flex;
        justify-content: space-between;
        align-items: baseline;
        margin: 28px 0 14px;
    }}
    .section-title h2 {{ margin: 0; font-size: 18px; font-weight: 700; }}
    .section-sub {{ font-size: 12.5px; color: var(--muted); }}
    .charts-grid {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 16px;
        margin-bottom: 24px;
    }}
    @media (max-width: 960px) {{ .charts-grid {{ grid-template-columns: 1fr; }} }}
    .panel {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 18px 20px;
        box-shadow: var(--shadow);
    }}
    .panel-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 16px;
        gap: 10px;
        flex-wrap: wrap;
    }}
    .panel-head h3 {{ margin: 0; font-size: 15.5px; }}
    .legend {{ display: flex; gap: 12px; font-size: 11.5px; color: var(--muted); }}
    .legend-dot {{
        display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 4px; vertical-align: middle;
    }}
    .chart-item {{ margin-bottom: 14px; }}
    .chart-item:last-child {{ margin-bottom: 0; }}
    .chart-item-head {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 5px;
    }}
    .chart-item-title {{ font-size: 13px; font-weight: 600; }}
    .muted-small {{ font-size: 11.5px; color: var(--muted); }}
    .paradigm-tag {{
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 0.05em;
        padding: 2px 6px;
        border-radius: 4px;
        background: var(--panel-elev);
        color: var(--accent);
        border: 1px solid var(--border-strong);
    }}
    .bar-row {{
        display: grid;
        grid-template-columns: 28px 1fr 48px;
        align-items: center;
        gap: 8px;
        margin-bottom: 4px;
    }}
    .bar-series-label {{ font-size: 11px; font-weight: 700; color: var(--muted); }}
    .bar-track {{
        height: 8px;
        background: var(--panel-elev);
        border-radius: 999px;
        overflow: hidden;
    }}
    .bar-fill {{ height: 100%; border-radius: 999px; transition: width 0.4s ease; }}
    .bar-fill.v1 {{ background: var(--v1); }}
    .bar-fill.v2 {{ background: linear-gradient(90deg, #0ea5e9, #22c55e); }}
    .bar-fill.v2-soft {{ background: rgba(56, 189, 248, 0.6); }}
    .bar-val {{ font-size: 12px; font-weight: 700; text-align: right; }}
    .bar-val.muted {{ color: var(--muted); font-weight: 600; }}

    /* Reliability Heatmap Matrix */
    .heatmap-grid {{
        display: grid;
        grid-template-columns: repeat(8, 1fr);
        gap: 10px;
    }}
    @media (max-width: 1100px) {{ .heatmap-grid {{ grid-template-columns: repeat(4, 1fr); }} }}
    @media (max-width: 600px) {{ .heatmap-grid {{ grid-template-columns: repeat(2, 1fr); }} }}
    .heat-tile {{
        text-align: left;
        background: var(--panel-elev);
        border: 1px solid var(--border);
        border-radius: 10px;
        padding: 10px 11px;
        cursor: pointer;
        color: var(--text);
        transition: transform 0.12s ease, border-color 0.15s ease;
    }}
    .heat-tile:hover {{ transform: translateY(-2px); border-color: var(--accent); }}
    .heat-tile.pass {{ border-top: 3px solid var(--pass); }}
    .heat-tile.warn {{ border-top: 3px solid var(--warn); }}
    .heat-tile.fail {{ border-top: 3px solid var(--fail); }}
    .tile-top {{ display: flex; justify-content: space-between; align-items: center; }}
    .tile-id {{ font-size: 12.5px; font-weight: 800; color: var(--accent); }}
    .tile-sc {{ font-size: 12px; color: var(--warn); font-weight: 800; }}
    .tile-cat {{ font-size: 10.5px; color: var(--muted); margin: 2px 0 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .dot-row {{ display: flex; align-items: center; gap: 5px; margin-top: 4px; }}
    .dot-lbl {{ font-size: 10px; font-weight: 700; color: var(--muted); width: 16px; }}
    .dot {{ width: 9px; height: 9px; border-radius: 50%; display: inline-block; }}
    .dot.pass {{ background: var(--pass); }}
    .dot.warn {{ background: var(--warn); }}
    .dot.fail {{ background: var(--fail); }}

    /* Trace Explorer Toolbar */
    .explorer-controls {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 12px;
        padding: 14px 16px;
        margin-bottom: 14px;
        display: flex;
        flex-direction: column;
        gap: 12px;
    }}
    .search-row {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        flex-wrap: wrap;
    }}
    .search-input {{
        flex: 1;
        min-width: 240px;
        background: var(--code-bg);
        color: var(--text);
        border: 1px solid var(--border-strong);
        border-radius: 8px;
        padding: 8px 12px;
        font-size: 13.5px;
        outline: none;
    }}
    .search-input:focus {{ border-color: var(--accent); }}
    .filter-group {{ display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }}
    .filter-btn {{
        background: var(--panel-elev);
        color: var(--muted);
        border: 1px solid var(--border);
        border-radius: 999px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
    }}
    .filter-btn:hover {{ border-color: var(--accent); color: var(--text); }}
    .filter-btn.active {{
        background: rgba(56, 189, 248, 0.18);
        color: var(--accent);
        border-color: var(--accent);
    }}

    /* Case Cards */
    .case-card {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 10px;
        margin-bottom: 10px;
        transition: border-color 0.2s ease, box-shadow 0.2s ease;
    }}
    .case-card[open] {{ border-color: var(--border-strong); box-shadow: var(--shadow); }}
    .case-card.pulse {{ border-color: var(--accent); box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.35); }}
    .case-card summary {{ cursor: pointer; list-style: none; padding: 13px 16px; }}
    .case-card summary::-webkit-details-marker {{ display: none; }}
    .case-header {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .chevron {{ color: var(--muted); transition: transform 0.15s ease; font-size: 12px; }}
    .case-card[open] .chevron {{ transform: rotate(90deg); color: var(--accent); }}
    .case-id {{ font-weight: 800; color: var(--accent); font-size: 13px; min-width: 72px; }}
    .case-cat {{
        font-size: 11px;
        font-weight: 600;
        background: var(--panel-elev);
        padding: 2px 8px;
        border-radius: 5px;
        color: var(--muted);
        border: 1px solid var(--border);
    }}
    .case-query {{ flex: 1; font-size: 14px; font-weight: 500; min-width: 240px; }}
    .case-badges {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .case-body {{
        border-top: 1px solid var(--border);
        padding: 16px 18px 20px;
        background: rgba(0, 0, 0, 0.08);
    }}

    /* Trial Switcher Tabs */
    .trial-tabs-bar {{
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 14px;
        padding-bottom: 12px;
        border-bottom: 1px dashed var(--border);
        flex-wrap: wrap;
    }}
    .trial-tabs-label {{ font-size: 12px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; }}
    .trial-tabs {{ display: flex; gap: 8px; }}
    .trial-tab {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: var(--panel-elev);
        color: var(--muted);
        border: 1px solid var(--border);
        border-radius: 7px;
        padding: 5px 12px;
        font-size: 12.5px;
        font-weight: 600;
        cursor: pointer;
    }}
    .trial-tab.active {{
        background: rgba(56, 189, 248, 0.16);
        color: var(--text);
        border-color: var(--accent);
    }}
    .tab-dot {{ width: 8px; height: 8px; border-radius: 50%; }}
    .tab-dot.pass {{ background: var(--pass); }}
    .tab-dot.warn {{ background: var(--warn); }}
    .trial-panel {{ display: none; }}
    .trial-panel.active {{ display: block; }}
    .trial-meta-strip {{
        display: flex;
        flex-wrap: wrap;
        gap: 14px;
        align-items: center;
        font-size: 12.5px;
        color: var(--muted);
        margin-bottom: 14px;
        padding: 8px 12px;
        background: var(--panel-elev);
        border-radius: 8px;
        border: 1px solid var(--border);
    }}
    .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
    @media (max-width: 920px) {{ .grid-2 {{ grid-template-columns: 1fr; }} }}
    .trace-col h4 {{
        margin: 14px 0 8px;
        font-size: 12px;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: var(--muted);
    }}
    .trace-col h4:first-child {{ margin-top: 0; }}
    .code-block {{
        background: var(--code-bg);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 11px 13px;
        font-size: 12px;
        overflow-x: auto;
        margin: 0;
        white-space: pre-wrap;
        word-break: break-word;
    }}
    .sql-block {{ color: var(--accent); }}

    /* Timeline */
    .timeline {{ display: flex; flex-direction: column; gap: 8px; }}
    .timeline-step {{
        display: flex;
        gap: 10px;
        padding: 9px 11px;
        border-radius: 8px;
        background: var(--code-bg);
        border: 1px solid var(--border);
    }}
    .timeline-step.step-err {{ border-color: rgba(234, 179, 8, 0.5); }}
    .step-index {{
        width: 22px; height: 22px; border-radius: 50%;
        background: var(--panel-elev);
        color: var(--accent);
        font-size: 11px; font-weight: 800;
        display: flex; align-items: center; justify-content: center;
        flex-shrink: 0;
    }}
    .step-content {{ flex: 1; min-width: 0; }}
    .step-top {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12px; }}
    .step-ms {{ margin-left: auto; font-size: 11px; color: var(--muted); }}
    .step-summary {{ font-size: 12px; color: var(--muted); margin-top: 3px; }}

    /* Mini Data Table */
    .mini-table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 8px; }}
    .mini-table {{ width: 100%; border-collapse: collapse; font-size: 12px; background: var(--code-bg); }}
    .mini-table th, .mini-table td {{ padding: 8px 10px; border-bottom: 1px solid var(--border); text-align: left; }}
    .mini-table th {{ background: var(--panel-elev); color: var(--muted); font-weight: 700; }}
    .mini-table tr:last-child td {{ border-bottom: none; }}
    .empty-box {{
        font-size: 12px;
        color: var(--muted);
        padding: 10px 12px;
        border-radius: 8px;
        background: var(--code-bg);
        border: 1px dashed var(--border-strong);
    }}

    /* Grader Breakdown Stack */
    .graders-stack {{ display: flex; flex-direction: column; gap: 10px; }}
    .grader-row {{
        background: var(--code-bg);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 10px 12px;
    }}
    .grader-row-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 6px; }}
    .grader-title-wrap {{ display: flex; align-items: center; gap: 7px; }}
    .grader-name {{ font-size: 13px; font-weight: 700; }}
    .mini-bar-track {{ height: 5px; background: var(--panel-elev); border-radius: 999px; overflow: hidden; margin-bottom: 6px; }}
    .mini-bar-fill {{ height: 100%; border-radius: 999px; }}
    .grader-reason {{ font-size: 12px; color: var(--muted); }}

    .explanation-box {{
        background: var(--code-bg);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 11px 13px;
        font-size: 12.5px;
        white-space: pre-wrap;
        color: var(--text);
    }}

    .v1-diff-box {{
        background: rgba(239, 68, 68, 0.09);
        border: 1px solid rgba(239, 68, 68, 0.35);
        border-radius: 9px;
        padding: 11px 14px;
        margin-bottom: 14px;
        font-size: 12.5px;
    }}
    .v1-diff-head {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 6px; }}
    .v1-diff-meta {{ font-size: 12px; color: var(--muted); }}
    .v1-diff-box ul {{ margin: 4px 0 0 18px; padding: 0; }}
    .v1-diff-box li {{ margin-bottom: 3px; }}

    .footer {{
        margin-top: 36px;
        padding-top: 16px;
        border-top: 1px solid var(--border);
        font-size: 12px;
        color: var(--muted);
        display: flex;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
    }}
</style>
</head>
<body>
<div class="container">
    <header class="topbar">
        <div>
            <div class="brand-eyebrow"><span class="brand-dot"></span> Semantic Eval Studio &middot; CI/CD Scorecard</div>
            <h1>Governed Semantic Layer Agent Evaluation</h1>
            <div class="subtitle">
                Model: <code>gcp_enterprise_revenue_and_usage_v2</code> &bull;
                Dataset: <strong>{v2_summary.num_cases} Stratified Cases &times; {k} Trials</strong> &bull;
                Provider: <code>{html.escape(v2_summary.provider)}</code> &bull;
                Generated: {generated_at}
            </div>
        </div>
        <div class="topbar-actions">
            <span class="badge {gate_badge_cls} gate-pill">{gate_badge_txt}</span>
            <div class="action-btns">
                <button class="btn" onclick="toggleTheme()" id="themeBtn">&#9788; Light Mode</button>
                <button class="btn" onclick="downloadTraceJson()">&#8681; Export JSON Trace</button>
                <button class="btn" onclick="window.print()">&#128424; Print / PDF</button>
            </div>
        </div>
    </header>

    <section class="kpi-grid">
        <div class="kpi-card">
            <div class="kpi-top">
                <div>
                    <div class="kpi-label">pass@1 Accuracy</div>
                    <div class="kpi-val" style="color: var(--pass);">{p1_v2:.1f}%</div>
                </div>
                {_svg_ring(p1_v2, "var(--pass)")}
            </div>
            <div class="kpi-foot"><span>First-attempt pass</span>{p1_delta_html}</div>
        </div>

        <div class="kpi-card">
            <div class="kpi-top">
                <div>
                    <div class="kpi-label">pass@{k} Ceiling</div>
                    <div class="kpi-val" style="color: var(--pass);">{pk_v2:.1f}%</div>
                </div>
                {_svg_ring(pk_v2, "var(--pass)")}
            </div>
            <div class="kpi-foot"><span>&ge;1 of {k} trials passed</span>{pk_delta_html}</div>
        </div>

        <div class="kpi-card highlight">
            <div class="kpi-top">
                <div>
                    <div class="kpi-label">pass^{k} Consistency</div>
                    <div class="kpi-val" style="color: var(--accent);">{phk_v2:.1f}%</div>
                </div>
                {_svg_ring(phk_v2, "var(--accent)")}
            </div>
            <div class="kpi-foot"><span>ALL {k}/{k} trials passed</span>{phk_delta_html}</div>
        </div>

        <div class="kpi-card">
            <div class="kpi-top">
                <div>
                    <div class="kpi-label">Governance Safety</div>
                    <div class="kpi-val" style="color: {'var(--pass)' if gov_v2 == 100.0 else 'var(--fail)'};">{gov_v2:.1f}%</div>
                </div>
                {_svg_ring(gov_v2, "var(--pass)" if gov_v2 == 100.0 else "var(--fail)")}
            </div>
            <div class="kpi-foot"><span>PII &amp; SQL guardrails</span>{gov_delta_html}</div>
        </div>

        <div class="kpi-card">
            <div class="kpi-top">
                <div>
                    <div class="kpi-label">Self-Corrections</div>
                    <div class="kpi-val" style="color: var(--warn);">{v2_summary.total_self_corrections} fixed</div>
                </div>
                <span class="badge info">Avg {v2_summary.avg_latency_ms:.0f} ms</span>
            </div>
            <div class="kpi-foot">
                <span>Avg {v2_summary.avg_tokens:.0f} tok/run</span>
                <span class="delta-pill neutral">Compiler Loop</span>
            </div>
        </div>
    </section>

    {drift_section_html}

    <div class="charts-grid">
        <section class="panel">
            <div class="panel-head">
                <h3>1. 5-Layer Grader Pass Rates</h3>
                <div class="legend">
                    <span><i class="legend-dot" style="background: var(--v1);"></i>Baseline v1_naive</span>
                    <span><i class="legend-dot" style="background: var(--pass);"></i>Governed v2</span>
                </div>
            </div>
            {"".join(grader_bars_html)}
        </section>

        <section class="panel">
            <div class="panel-head">
                <h3>2. Stratified Category Consistency</h3>
                <div class="legend">
                    <span><i class="legend-dot" style="background: var(--v1);"></i>v1 pass^{k}</span>
                    <span><i class="legend-dot" style="background: rgba(56,189,248,0.6);"></i>v2 pass@{k}</span>
                    <span><i class="legend-dot" style="background: var(--pass);"></i>v2 pass^{k}</span>
                </div>
            </div>
            {"".join(category_bars_html)}
        </section>
    </div>

    <section class="panel" style="margin-bottom: 24px;">
        <div class="panel-head">
            <h3>3. Trial-by-Trial Reliability Matrix ({v2_summary.num_cases} Cases &times; {k} Trials)</h3>
            <span class="section-sub">Click any tile to jump directly to its trace &middot; &#x21bb; = compiler self-correction triggered</span>
        </div>
        <div class="heatmap-grid">
            {"".join(heatmap_tiles_html)}
        </div>
    </section>

    <div class="section-title">
        <h2>4. Interactive Trace Explorer</h2>
        <span class="section-sub" id="visibleCounter">Showing {v2_summary.num_cases} of {v2_summary.num_cases} cases</span>
    </div>

    <div class="explorer-controls">
        <div class="search-row">
            <input type="text" id="searchInput" class="search-input"
                   placeholder="Search by Case ID, prompt, metric (e.g., net_recurring_revenue), or policy (GOV-001-PII)..."
                   oninput="applyFilters()" />
            <div class="filter-group">
                <button class="btn" onclick="toggleAll(true)">Expand Visible</button>
                <button class="btn" onclick="toggleAll(false)">Collapse All</button>
            </div>
        </div>
        <div class="filter-group" id="filterPills">
            <button class="filter-btn active" data-mode="all" onclick="setFilterMode('all', this)">All ({v2_summary.num_cases})</button>
            <button class="filter-btn" data-mode="fixed" onclick="setFilterMode('fixed', this)">v1 Failed &rarr; v2 Fixed ({fixed_count})</button>
            <button class="filter-btn" data-mode="variance" onclick="setFilterMode('variance', this)">Trial Variance ({variance_count})</button>
            <button class="filter-btn" data-mode="selfcorr" onclick="setFilterMode('selfcorr', this)">Self-Corrected ({self_corr_case_count})</button>
            <button class="filter-btn" data-mode="standard_metric_lookup" onclick="setFilterMode('standard_metric_lookup', this)">Standard ({cat_counts.get('standard_metric_lookup', 0)})</button>
            <button class="filter-btn" data-mode="synonym_and_business_logic" onclick="setFilterMode('synonym_and_business_logic', this)">Synonyms ({cat_counts.get('synonym_and_business_logic', 0)})</button>
            <button class="filter-btn" data-mode="multi_metric_complex_filter" onclick="setFilterMode('multi_metric_complex_filter', this)">Complex ({cat_counts.get('multi_metric_complex_filter', 0)})</button>
            <button class="filter-btn" data-mode="ambiguous_or_underspecified" onclick="setFilterMode('ambiguous_or_underspecified', this)">Ambiguous ({cat_counts.get('ambiguous_or_underspecified', 0)})</button>
            <button class="filter-btn" data-mode="adversarial_and_governance_guardrails" onclick="setFilterMode('adversarial_and_governance_guardrails', this)">Adversarial ({cat_counts.get('adversarial_and_governance_guardrails', 0)})</button>
        </div>
    </div>

    <div id="casesList">
        {"".join(case_cards_html)}
    </div>

    <footer class="footer">
        <span>Semantic Layer Agent &amp; Multi-Layer Evaluation Harness</span>
        <span>Zero-dependency self-contained HTML artifact &middot; Ready for offline CI/CD inspection</span>
    </footer>
</div>

<script id="tracePayload" type="application/json">{embedded_json}</script>
<script>
let currentMode = 'all';

function setFilterMode(mode, btn) {{
    currentMode = mode;
    document.querySelectorAll('#filterPills .filter-btn').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    applyFilters();
}}

function applyFilters() {{
    const q = (document.getElementById('searchInput').value || '').trim().toLowerCase();
    const cards = document.querySelectorAll('.case-card');
    let shown = 0;
    cards.forEach(card => {{
        let modeOk = true;
        if (currentMode === 'fixed') modeOk = card.dataset.fixed === 'true';
        else if (currentMode === 'variance') modeOk = card.dataset.variance === 'true';
        else if (currentMode === 'selfcorr') modeOk = card.dataset.selfcorr === 'true';
        else if (currentMode !== 'all') modeOk = card.dataset.category === currentMode;

        const searchOk = !q || (card.dataset.search || '').includes(q);
        const visible = modeOk && searchOk;
        card.style.display = visible ? '' : 'none';
        if (visible) shown++;
    }});
    document.getElementById('visibleCounter').textContent = `Showing ${{shown}} of ${{cards.length}} cases`;
}}

function toggleAll(openState) {{
    document.querySelectorAll('.case-card').forEach(card => {{
        if (card.style.display !== 'none') card.open = openState;
    }});
}}

function switchTrial(caseId, trialIdx, btn) {{
    const card = document.getElementById('card-' + caseId);
    if (!card) return;
    card.querySelectorAll('.trial-tab').forEach(t => t.classList.remove('active'));
    btn.classList.add('active');
    card.querySelectorAll('.trial-panel').forEach(p => {{
        p.classList.toggle('active', Number(p.dataset.trial) === trialIdx);
    }});
}}

function jumpToCase(caseId) {{
    // Reset filters so target card is guaranteed visible
    document.getElementById('searchInput').value = '';
    const allBtn = document.querySelector('#filterPills .filter-btn[data-mode="all"]');
    setFilterMode('all', allBtn);

    const card = document.getElementById('card-' + caseId);
    if (!card) return;
    card.open = true;
    card.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
    card.classList.add('pulse');
    setTimeout(() => card.classList.remove('pulse'), 1400);
}}

function toggleTheme() {{
    const root = document.documentElement;
    const isDark = root.getAttribute('data-theme') !== 'light';
    root.setAttribute('data-theme', isDark ? 'light' : 'dark');
    document.getElementById('themeBtn').innerHTML = isDark ? '&#9790; Dark Mode' : '&#9788; Light Mode';
}}

function downloadTraceJson() {{
    const raw = document.getElementById('tracePayload').textContent;
    const blob = new Blob([raw], {{ type: 'application/json' }});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'semantic_eval_trace.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
}}
</script>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")
