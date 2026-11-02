# Governed Semantic Layer Agent & Evaluation Harness

[![Semantic Agent Evals CI](https://github.com/yashas-gcs/semantic-agent-evals-poc/actions/workflows/evals_ci.yml/badge.svg)](https://github.com/yashas-gcs/semantic-agent-evals-poc/actions/workflows/evals_ci.yml)

End-to-end Python evaluation system connecting **Semantic Models**, **Multi-Layered AI Agent Evals**, and **CI/CD Evaluation Harnesses**.

---

## System Architecture

```mermaid
flowchart LR
    DS["Stratified Golden Dataset<br/>(5 Categories)"] --> H["Evaluation Harness<br/>(k-Trial Runner)"]
    H --> A["Semantic Analytics Agent<br/>(v1_naive vs v2_governed)"]
    A <--> C["Semantic Catalog &<br/>SQLite Query Compiler"]
    A --> G["5-Layer Grader Suite"]
    G --> G1["1. Code Unit & Governance"]
    G --> G2["2. Semantic Component F1"]
    G --> G3["3. Warehouse Outcome Match"]
    G --> G4["4. Tool Trajectory & Budgets"]
    G --> G5["5. CoT LLM-as-a-Judge"]
    G1 & G2 & G3 & G4 & G5 --> R["CI Regression Gate &<br/>HTML Scorecard Artifact"]
```

---

## Core Pillars

| Pillar | Modules | Engineering Purpose |
| :--- | :--- | :--- |
| **1. Semantic Models** | [`semantic_layer/catalog.py`](semantic_layer/catalog.py), [`semantic_layer/warehouse.py`](semantic_layer/warehouse.py) | Defines a governed analytics catalog and deterministic SQL compiler over an in-memory SQLite warehouse. Prevents metric drift (such as accidentally including sandbox accounts or omitting credit adjustments), enforces PII guardrails, and resolves business synonyms. |
| **2. Multi-Layer Evals** | [`evals/dataset.json`](evals/dataset.json), [`evals/graders.py`](evals/graders.py), [`tests/test_graders.py`](tests/test_graders.py) | Evaluates stratified test cases across **5 orthogonal graders** (Code Unit & Governance, Component Set F1, SQLite Execution Outcome equivalence, Tool Trajectory & Budgets, and Chain-of-Thought LLM-as-a-Judge rubrics), backed by unit tests verifying the graders themselves. |
| **3. Eval Harness & CI/CD** | [`harness/runner.py`](harness/runner.py), [`harness/report.py`](harness/report.py), [`.github/workflows/evals_ci.yml`](.github/workflows/evals_ci.yml) | Isolated multi-trial execution engine computing **`pass@1`**, **`pass@k`** (capability ceiling), and **`pass^k`** (all-trial production consistency), comparing baseline (`v1_naive`) vs. governed (`v2_governed`) runs, enforcing CI quality gates, and publishing interactive HTML scorecard artifacts. |

---

## Quickstart

### 1. Run Grader & Compiler Unit Tests (Meta-Evals)
```bash
python3 -m unittest discover -s tests -v
```

### 2. Run the Full Evaluation Harness
```bash
python3 run_evals.py
```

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

## Generated Scorecard Artifacts

Every local or GitHub Actions CI run generates three outputs in [`reports/`](reports/):
1. **Interactive HTML Dashboard**: [`reports/eval_scorecard.html`](reports/eval_scorecard.html) — Self-contained visual dashboard with category filters (`All`, `v1 Failed -> v2 Fixed`, `Adversarial`, `Ambiguous`, `Synonyms`) to inspect compiled SQL, tool trajectories, and per-grader reasoning.
2. **Markdown Scorecard**: [`reports/eval_scorecard.md`](reports/eval_scorecard.md) — Summary tables automatically rendered in GitHub Actions job summaries.
3. **Full JSON Trace Log**: [`reports/latest_run.json`](reports/latest_run.json) — Complete structured telemetry across all trials.
