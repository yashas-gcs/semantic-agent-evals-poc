# Governed Semantic Layer Agent & Evaluation Harness

[![Semantic Agent Evals CI](https://github.com/yashas-gcs/semantic-agent-evals-poc/actions/workflows/evals_ci.yml/badge.svg)](https://github.com/yashas-gcs/semantic-agent-evals-poc/actions/workflows/evals_ci.yml)

End-to-end, zero-dependency Python evaluation platform connecting **Semantic Models**, **Multi-Layered AI Agent Evals**, an **Interactive HTML Eval Dashboard**, and **CI/CD Regression Gates**.

---

## System Architecture

```mermaid
flowchart TB
    subgraph CI["CI/CD Trigger & Compute"]
        T["GitHub Actions (Push / PR / Manual Dispatch)"] --> RUN["Self-Hosted Linux Runner"]
        RUN --> MT["Meta-Eval Unit & Integration Tests (tests/)"]
    end

    subgraph CORE["Semantic Agent & Evaluation Harness"]
        DS["Stratified Golden Dataset (16 Cases · 5 Categories)"] --> H["Evaluation Harness (k-Trial Runner: pass@1, pass@k, pass^k)"]
        MT --> H
        H --> A["Semantic Analytics Agent (v1_naive vs v2_governed)"]
        LLM["Model Provider (Simulated / Gemini API)"] -.-> A
        A <--> C["Governed Semantic Catalog & SQLite Query Compiler"]
    end

    subgraph GRADERS["5-Layer Grader Pyramid"]
        A --> G1["1. Status & Governance Unit Checks"]
        A --> G2["2. Semantic Component F1"]
        A --> G3["3. SQLite Warehouse Outcome Match"]
        A --> G4["4. Tool Trajectory & Budgets"]
        A --> G5["5. CoT LLM-as-a-Judge Rubric"]
        LLM -.-> G5
    end

    subgraph OUT["Quality Gates & Outputs"]
        G1 & G2 & G3 & G4 & G5 --> GATE["CI Regression Gate (Governance 100%, pass^k >= 90%)"]
        G1 & G2 & G3 & G4 & G5 --> DASH["Interactive HTML Dashboard (--serve / CI Artifact)"]
        G1 & G2 & G3 & G4 & G5 --> SUM["GitHub Step Summary (MD) & JSON Traces"]
    end
```

---

## Core Pillars

| Pillar | Modules | Engineering Purpose |
| :--- | :--- | :--- |
| **1. Semantic Models** | [`semantic_layer/catalog.py`](semantic_layer/catalog.py), [`semantic_layer/warehouse.py`](semantic_layer/warehouse.py) | Defines a governed analytics catalog and deterministic SQL compiler over an in-memory SQLite warehouse. Prevents metric drift (such as accidentally including sandbox accounts or omitting credit adjustments), enforces PII guardrails, and resolves business synonyms. |
| **2. Multi-Layer Evals** | [`evals/dataset.json`](evals/dataset.json), [`evals/graders.py`](evals/graders.py), [`tests/test_graders.py`](tests/test_graders.py) | Evaluates stratified test cases across **5 orthogonal graders** (Code Unit & Governance, Component Set F1, SQLite Execution Outcome equivalence, Tool Trajectory & Budgets, and Chain-of-Thought LLM-as-a-Judge rubrics), backed by unit tests verifying the graders themselves. |
| **3. Eval Harness & CI/CD** | [`harness/runner.py`](harness/runner.py), [`harness/report.py`](harness/report.py), [`tests/test_harness.py`](tests/test_harness.py), [`.github/workflows/evals_ci.yml`](.github/workflows/evals_ci.yml) | Isolated multi-trial execution engine computing **`pass@1`**, **`pass@k`** (capability ceiling), and **`pass^k`** (all-trial production consistency), comparing baseline (`v1_naive`) vs. governed (`v2_governed`) runs, enforcing CI quality gates, and publishing interactive HTML dashboard artifacts. |

---

## Quickstart

### 1. Run Unit & Integration Tests (Meta-Evals)
```bash
python3 -m unittest discover -s tests -v
```

### 2. Run Evals & Launch the Interactive Dashboard (One Command)
```bash
python3 run_evals.py --serve
```
Open **`http://localhost:8080/eval_scorecard.html`** in your browser to explore:
- **Executive KPI Progress Rings** (`pass@1`, `pass@k`, `pass^k`, Governance Safety, Self-Corrections) & CI Gate badge
- **5-Layer Grader & Stratified Category Comparison Charts** (`v1_naive` vs. `v2_governed`)
- **Clickable Reliability Heatmap** (jump directly to any case & trial dot)
- **Interactive Trace Explorer** with live search, filter pills, **per-trial switcher tabs**, visual tool-call timelines, rendered SQLite output tables, Light/Dark mode toggle, and one-click JSON trace export

### Optional CLI Flags
```bash
# Enforce CI/CD quality gates (exits non-zero if consistency or safety thresholds fail)
python3 run_evals.py --enforce-gate

# Filter to a specific dataset category
python3 run_evals.py --category adversarial_and_governance_guardrails

# Run with a custom number of trials per test case
python3 run_evals.py --trials 5

# Run with live Gemini API (falls back to simulated mode if unset)
GEMINI_API_KEY="your-key" python3 run_evals.py --provider gemini
```

---

## Generated Artifacts

Every local or GitHub Actions CI run generates three outputs in [`reports/`](reports/):
1. **Interactive HTML Dashboard**: [`reports/eval_scorecard.html`](reports/eval_scorecard.html) — Zero-CDN, self-contained evaluation dashboard ready for offline inspection from CI artifacts.
2. **Markdown Scorecard**: [`reports/eval_scorecard.md`](reports/eval_scorecard.md) — Summary tables automatically rendered in GitHub Actions job summaries.
3. **Full JSON Trace Log**: [`reports/latest_run.json`](reports/latest_run.json) — Structured telemetry across all trials.
