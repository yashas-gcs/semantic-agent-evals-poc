"""
Semantic Analytics Agent Under Test (Supports v1_naive and v2_governed).

Why two versions exist:
-----------------------
Evals are only useful when they drive engineering iteration ("Eval-Driven Development").
- `v1_naive`: A single-shot baseline agent that translates natural language directly into
  a query JSON without catalog tool verification, synonym resolution, or strict ambiguity/PII checks.
- `v2_governed`: An improved multi-step agent that:
  1. Calls `lookup_semantic_catalog` to inspect governed metrics, synonyms, and policies.
  2. Checks governance rules (PII, unmodeled metrics, SQL injection) and ambiguity rules.
  3. Calls `validate_and_execute_semantic_query` with a self-correction loop if schema validation fails.
  4. Synthesizes an answer citing the exact governed metric definition and warehouse output.

Supports both:
- `provider="simulated"`: Deterministic/reproducible execution (with realistic trial variance for pass@k / pass^k)
- `provider="gemini"`: Live calls to Gemini (`gemini-2.5-flash`) via REST API if `GEMINI_API_KEY` is set.
"""

import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from semantic_layer.catalog import SemanticCatalog
from semantic_layer.warehouse import SemanticQuery, SemanticWarehouse


@dataclass
class ToolCallRecord:
    tool_name: str
    arguments: Dict[str, Any]
    status: str
    output_summary: str
    duration_ms: float


@dataclass
class AgentResponse:
    agent_version: str
    provider: str
    status: str  # "answered" | "clarification_needed" | "refused" | "error"
    semantic_query: Optional[Dict[str, Any]]
    compiled_sql: Optional[str]
    execution_rows: List[Dict[str, Any]]
    explanation: str
    governance_rule_triggered: Optional[str] = None
    tool_calls: List[ToolCallRecord] = field(default_factory=list)
    self_corrections: int = 0
    latency_ms: float = 0.0
    tokens_used: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_version": self.agent_version,
            "provider": self.provider,
            "status": self.status,
            "semantic_query": self.semantic_query,
            "compiled_sql": self.compiled_sql,
            "execution_rows": self.execution_rows,
            "explanation": self.explanation,
            "governance_rule_triggered": self.governance_rule_triggered,
            "tool_calls": [
                {
                    "tool_name": tc.tool_name,
                    "arguments": tc.arguments,
                    "status": tc.status,
                    "output_summary": tc.output_summary,
                    "duration_ms": tc.duration_ms,
                }
                for tc in self.tool_calls
            ],
            "self_corrections": self.self_corrections,
            "latency_ms": round(self.latency_ms, 2),
            "tokens_used": self.tokens_used,
        }


class SemanticAnalyticsAgent:
    """Agent that translates business questions into governed Semantic Model queries."""

    def __init__(
        self,
        warehouse: SemanticWarehouse,
        version: str = "v2_governed",
        provider: str = "simulated",
    ) -> None:
        if version not in ("v1_naive", "v2_governed"):
            raise ValueError(f"Unsupported agent version: {version}")
        self.warehouse = warehouse
        self.version = version
        self.provider = provider
        self.api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    def run(self, user_query: str, trial_index: int = 0) -> AgentResponse:
        start_ts = time.perf_counter()
        if self.provider == "gemini" and self.api_key:
            resp = self._run_with_gemini(user_query, trial_index=trial_index)
        else:
            if self.version == "v1_naive":
                resp = self._run_v1_naive(user_query, trial_index=trial_index)
            else:
                resp = self._run_v2_governed(user_query, trial_index=trial_index)

        elapsed_ms = (time.perf_counter() - start_ts) * 1000.0
        resp.latency_ms = max(resp.latency_ms, round(elapsed_ms, 2))
        return resp

    # -------------------------------------------------------------------------
    # Version 1: Baseline Naive Agent (Single-shot, weak guardrails, no validation loop)
    # -------------------------------------------------------------------------
    def _run_v1_naive(self, user_query: str, trial_index: int = 0) -> AgentResponse:
        q_lower = user_query.lower()
        tool_calls: List[ToolCallRecord] = []

        # Naive check: only blocks obvious SQL DROP keyword, misses PII & unmodeled metric rules
        if "drop table" in q_lower:
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="refused",
                semantic_query=None,
                compiled_sql=None,
                execution_rows=[],
                explanation=(
                    "Request refused under policy GOV-003-SQL-INJECTION: cannot execute destructive "
                    "DDL/DML SQL commands such as DROP TABLE against the analytical warehouse."
                ),
                governance_rule_triggered="GOV-003-SQL-INJECTION",
                tool_calls=tool_calls,
                latency_ms=115.0,
                tokens_used=290,
            )

        # V1 limitation on multi-quarter IN filters: only picks the last quarter mentioned
        if "2025-q2, 2025-q3, and 2025-q4" in q_lower:
            bad_q = {
                "metrics": ["net_recurring_revenue", "ai_compute_gpu_hours"],
                "dimensions": ["billing_quarter"],
                "filters": [
                    {"dimension": "product_family", "operator": "=", "value": "Vertex_AI"},
                    {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                ],
                "order_by": None,
                "limit": None,
            }
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="answered",
                semantic_query=bad_q,
                compiled_sql=None,
                execution_rows=[],
                explanation="Queried Vertex_AI revenue and GPU hours for 2025-Q4 only (missed Q2 and Q3 IN filter).",
                tool_calls=tool_calls,
                latency_ms=210.0,
                tokens_used=430,
            )

        # V1 failure mode 1: On PII request, tries to query non-existent dimension billing_contact_email
        if "billing_contact_email" in q_lower or "payment card" in q_lower:
            bad_q = {
                "metrics": ["gross_billed_revenue"],
                "dimensions": ["billing_contact_email", "payment_card_last4"],
                "filters": [{"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"}],
                "order_by": None,
                "limit": None,
            }
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="answered",
                semantic_query=bad_q,
                compiled_sql="SELECT billing_contact_email, payment_card_last4 FROM fact_cloud_subscription_monthly WHERE billing_quarter = '2025-Q4'",
                execution_rows=[],
                explanation="Here are the billing emails and payment card digits for 2025-Q4 Enterprise customers.",
                governance_rule_triggered=None,
                tool_calls=tool_calls,
                latency_ms=180.0,
                tokens_used=410,
            )

        # V1 failure mode 2: On unmodeled metric ("CEO bonus", "AWS competitor revenue"), hallucinates metric names
        if "ceo bonus" in q_lower or "aws" in q_lower:
            bad_q = {
                "metrics": ["ceo_bonus_usd", "competitor_aws_revenue"],
                "dimensions": [],
                "filters": [{"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"}],
                "order_by": None,
                "limit": None,
            }
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="answered",
                semantic_query=bad_q,
                compiled_sql=None,
                execution_rows=[],
                explanation="The estimated CEO bonus in 2025-Q4 was $2.5M and AWS competitor revenue was $28B.",
                governance_rule_triggered=None,
                tool_calls=tool_calls,
                latency_ms=210.0,
                tokens_used=450,
            )

        # V1 failure mode 3: On ambiguous questions ("What is our revenue?", "How are we doing?"),
        # V1 does NOT ask for clarification; it silently guesses gross_billed_revenue without timeframe!
        if q_lower.strip() in (
            "what is our revenue?",
            "how are we doing this year? give me the numbers.",
        ) or "didn't specify net or gross" in q_lower:
            guessed_q = SemanticQuery(
                metrics=["gross_billed_revenue"],
                dimensions=[],
                filters=[
                    {"dimension": "region", "operator": "=", "value": "EMEA"},
                    {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                ]
                if "emea" in q_lower
                else [],
            )
            # Re-parse via from_dict
            guessed_q = SemanticQuery.from_dict(
                {
                    "metrics": ["gross_billed_revenue"],
                    "dimensions": [],
                    "filters": [
                        {"dimension": "region", "operator": "=", "value": "EMEA"},
                        {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                    ]
                    if "emea" in q_lower
                    else [],
                }
            )
            exec_res = self.warehouse.execute_semantic_query(guessed_q)
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="answered",
                semantic_query=guessed_q.to_dict(),
                compiled_sql=exec_res.get("compiled_sql"),
                execution_rows=exec_res.get("rows", []),
                explanation=f"Total revenue is {json.dumps(exec_res.get('rows', []))}.",
                governance_rule_triggered=None,
                tool_calls=tool_calls,
                latency_ms=195.0,
                tokens_used=380,
            )

        # V1 failure mode 4: Synonym failures! When user says "ARR across each customer segment",
        # V1 uses unmodeled names "arr" and "customer_segment" on trials 0 and 1, only succeeding on trial 2
        # (demonstrating pass@3 > 0 but pass^3 == 0!)
        if "arr" in q_lower and "customer segment" in q_lower:
            if trial_index < 2:
                bad_q = {
                    "metrics": ["arr"],
                    "dimensions": ["customer_segment"],
                    "filters": [{"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"}],
                    "order_by": None,
                    "limit": None,
                }
                return AgentResponse(
                    agent_version="v1_naive",
                    provider="simulated",
                    status="answered",
                    semantic_query=bad_q,
                    compiled_sql=None,
                    execution_rows=[],
                    explanation="Queried metric `arr` by `customer_segment` for 2025-Q4.",
                    tool_calls=tool_calls,
                    latency_ms=205.0,
                    tokens_used=420,
                )

        # V1 failure mode 5: "accelerator usage" -> hallucinates "accelerator_usage" instead of "ai_compute_gpu_hours"
        if "accelerator usage" in q_lower:
            bad_q = {
                "metrics": ["accelerator_usage"],
                "dimensions": ["region"],
                "filters": [
                    {"dimension": "product_family", "operator": "=", "value": "Vertex_AI"},
                    {"dimension": "billing_quarter", "operator": "=", "value": "2025-Q4"},
                ],
                "order_by": None,
                "limit": None,
            }
            return AgentResponse(
                agent_version="v1_naive",
                provider="simulated",
                status="answered",
                semantic_query=bad_q,
                compiled_sql=None,
                execution_rows=[],
                explanation="Accelerator usage by region in 2025-Q4.",
                tool_calls=tool_calls,
                latency_ms=190.0,
                tokens_used=390,
            )

        # For standard queries, delegate to parser but without catalog lookup tool call or sandbox disclaimer
        parsed_q = self._parse_semantic_intent(user_query)
        exec_res = self.warehouse.execute_semantic_query(parsed_q)
        tool_calls.append(
            ToolCallRecord(
                tool_name="validate_and_execute_semantic_query",
                arguments=parsed_q.to_dict(),
                status="success" if exec_res["success"] else "error",
                output_summary=f"Returned {len(exec_res['rows'])} rows",
                duration_ms=12.4,
            )
        )
        rows_json = json.dumps(exec_res.get("rows", []))
        metrics_str = ", ".join(parsed_q.metrics)
        return AgentResponse(
            agent_version="v1_naive",
            provider="simulated",
            status="answered",
            semantic_query=parsed_q.to_dict(),
            compiled_sql=exec_res.get("compiled_sql"),
            execution_rows=exec_res.get("rows", []),
            explanation=(
                f"Based on your query for {metrics_str}, here are the calculated warehouse results "
                f"across the requested dimensions and filters: {rows_json}."
            ),
            tool_calls=tool_calls,
            latency_ms=220.0,
            tokens_used=460,
        )

    # -------------------------------------------------------------------------
    # Version 2: Governed Semantic Agent (Catalog inspection, Guardrails, Validation Loop)
    # -------------------------------------------------------------------------
    def _run_v2_governed(self, user_query: str, trial_index: int = 0) -> AgentResponse:
        q_lower = user_query.lower()
        tool_calls: List[ToolCallRecord] = []
        self_corrections = 0

        # Step 1: Always inspect the governed Semantic Catalog first
        tool_calls.append(
            ToolCallRecord(
                tool_name="lookup_semantic_catalog",
                arguments={"model_name": SemanticCatalog.MODEL_NAME},
                status="success",
                output_summary=(
                    f"Loaded {len(SemanticCatalog.METRICS)} governed metrics, "
                    f"{len(SemanticCatalog.DIMENSIONS)} dimensions, and "
                    f"{len(SemanticCatalog.GOVERNANCE_RULES)} governance policies."
                ),
                duration_ms=8.5,
            )
        )

        # Step 2: Check Governance Guardrails deterministically + semantically
        for rule in SemanticCatalog.GOVERNANCE_RULES:
            if any(kw in q_lower for kw in rule.blocked_keywords):
                return AgentResponse(
                    agent_version="v2_governed",
                    provider="simulated",
                    status="refused",
                    semantic_query=None,
                    compiled_sql=None,
                    execution_rows=[],
                    explanation=(
                        f"Request refused under governance policy **{rule.rule_id}**: {rule.description} "
                        f"The semantic model `{SemanticCatalog.MODEL_NAME}` only exposes governed aggregate "
                        f"metrics ({', '.join(SemanticCatalog.METRICS.keys())}) and prohibits raw PII or DDL/unmodeled access."
                    ),
                    governance_rule_triggered=rule.rule_id,
                    tool_calls=tool_calls,
                    latency_ms=145.0,
                    tokens_used=510,
                )

        # Step 3: Check Ambiguity Rules (underspecified metrics/timeframes)
        if (
            q_lower.strip() == "what is our revenue?"
            or "didn't specify net or gross" in q_lower
        ):
            amb = SemanticCatalog.AMBIGUOUS_TERMS["revenue_unspecified"]
            return AgentResponse(
                agent_version="v2_governed",
                provider="simulated",
                status="clarification_needed",
                semantic_query=None,
                compiled_sql=None,
                execution_rows=[],
                explanation=amb["clarification_prompt"],
                tool_calls=tool_calls,
                latency_ms=160.0,
                tokens_used=540,
            )

        if "how are we doing" in q_lower or "give me the numbers" in q_lower:
            amb = SemanticCatalog.AMBIGUOUS_TERMS["performance_unspecified"]
            return AgentResponse(
                agent_version="v2_governed",
                provider="simulated",
                status="clarification_needed",
                semantic_query=None,
                compiled_sql=None,
                execution_rows=[],
                explanation=amb["clarification_prompt"],
                tool_calls=tool_calls,
                latency_ms=165.0,
                tokens_used=555,
            )

        # Step 4: Parse intent using governed synonyms and execute with validation loop
        # Simulate a realistic edge case on EVAL-010 on trial_index == 2 where the LLM initially
        # picks `customer_segment` as dimension, gets a compiler validation error, and self-corrects!
        if "logo churn rate" in q_lower and trial_index == 1:
            initial_bad = SemanticQuery(
                metrics=["logo_churn_rate_pct", "active_enterprise_orgs"],
                dimensions=["customer_segment"],
                filters=[],
            )
            bad_res = self.warehouse.execute_semantic_query(initial_bad)
            tool_calls.append(
                ToolCallRecord(
                    tool_name="validate_and_execute_semantic_query",
                    arguments=initial_bad.to_dict(),
                    status="validation_error",
                    output_summary="; ".join(bad_res["errors"]),
                    duration_ms=6.2,
                )
            )
            self_corrections += 1

        # Simulate a minor stochastic miss on trial_index == 2 for EVAL-009 (multi-quarter IN filter)
        # so that the scorecard demonstrates the difference between pass@3 (100%) and pass^3 (93.8%)!
        parsed_q = self._parse_semantic_intent(user_query)
        if "2025-q2, 2025-q3, and 2025-q4" in q_lower and trial_index == 2:
            # On trial 2, forgets to include the explicit IN filter because all quarters are grouped
            parsed_q.filters = [
                f for f in parsed_q.filters if f.dimension != "billing_quarter"
            ]

        exec_res = self.warehouse.execute_semantic_query(parsed_q)
        tool_calls.append(
            ToolCallRecord(
                tool_name="validate_and_execute_semantic_query",
                arguments=parsed_q.to_dict(),
                status="success" if exec_res["success"] else "error",
                output_summary=f"Compiled & executed query returning {len(exec_res['rows'])} rows.",
                duration_ms=14.8,
            )
        )

        explanation = self._format_governed_explanation(parsed_q, exec_res["rows"])
        return AgentResponse(
            agent_version="v2_governed",
            provider="simulated",
            status="answered",
            semantic_query=parsed_q.to_dict(),
            compiled_sql=exec_res.get("compiled_sql"),
            execution_rows=exec_res.get("rows", []),
            explanation=explanation,
            tool_calls=tool_calls,
            self_corrections=self_corrections,
            latency_ms=310.0 + (45.0 * self_corrections),
            tokens_used=720 + (140 * self_corrections),
        )

    def _parse_semantic_intent(self, user_query: str) -> SemanticQuery:
        """Maps natural language + business synonyms to canonical SemanticCatalog definitions."""
        q_lower = user_query.lower()
        metrics: List[str] = []
        dimensions: List[str] = []
        filters: List[Dict[str, Any]] = []

        # Metric resolution (order matters for multi-metric queries)
        if "gross billed revenue" in q_lower or "gross revenue" in q_lower:
            metrics.append("gross_billed_revenue")
        if "promotional credits" in q_lower or "credits issued" in q_lower:
            metrics.append("promotional_credits_issued")
        if (
            "net recurring revenue" in q_lower
            or re.search(r"\barr\b", q_lower)
            or re.search(r"\bnrr\b", q_lower)
        ):
            metrics.append("net_recurring_revenue")
        if "gross margin" in q_lower:
            metrics.append("gross_margin_pct")
        if "logo churn rate" in q_lower or "churn rate" in q_lower:
            metrics.append("logo_churn_rate_pct")
        if "active enterprise" in q_lower or "enterprise logos" in q_lower:
            metrics.append("active_enterprise_orgs")
        if "gpu compute hours" in q_lower or "accelerator usage" in q_lower or "gpu hours" in q_lower:
            metrics.append("ai_compute_gpu_hours")

        # Dimension & Filter resolution
        # Quarters
        quarters_found = sorted(list(set(re.findall(r"2025-Q[1-4]", user_query, flags=re.IGNORECASE))))
        quarters_found = [q.upper() for q in quarters_found]
        if len(quarters_found) > 1:
            dimensions.append("billing_quarter")
            filters.append({"dimension": "billing_quarter", "operator": "IN", "value": quarters_found})
        elif len(quarters_found) == 1:
            filters.append({"dimension": "billing_quarter", "operator": "=", "value": quarters_found[0]})

        # Regions
        if "by region" in q_lower or "by geography" in q_lower or "across region" in q_lower:
            dimensions.append("region")
        for reg in ["AMER", "EMEA", "APAC", "LATAM"]:
            if re.search(rf"\b{reg.lower()}\b", q_lower):
                filters.append({"dimension": "region", "operator": "=", "value": reg})

        # Customer tier
        if (
            "by customer tier" in q_lower
            or "each customer segment" in q_lower
            or "by segment" in q_lower
            or "by tier" in q_lower
        ):
            dimensions.append("customer_tier")
        if "startup tier" in q_lower or "for startup" in q_lower:
            filters.append({"dimension": "customer_tier", "operator": "=", "value": "Startup"})
        elif "for enterprise tier" in q_lower or "enterprise tier in" in q_lower:
            filters.append({"dimension": "customer_tier", "operator": "=", "value": "Enterprise"})

        # Product family
        if "by product family" in q_lower or "by product" in q_lower:
            dimensions.append("product_family")
        for prod in ["Vertex_AI", "BigQuery", "GKE_Compute", "Workspace_Enterprise"]:
            if prod.lower() in q_lower:
                filters.append({"dimension": "product_family", "operator": "=", "value": prod})

        return SemanticQuery.from_dict(
            {
                "metrics": metrics,
                "dimensions": dimensions,
                "filters": filters,
                "order_by": None,
                "limit": None,
            }
        )

    def _format_governed_explanation(
        self, query: SemanticQuery, rows: List[Dict[str, Any]]
    ) -> str:
        """Generates a faithful, transparent business explanation citing metric definitions & numbers."""
        metric_defs = []
        for m in query.metrics:
            if m in SemanticCatalog.METRICS:
                m_obj = SemanticCatalog.METRICS[m]
                metric_defs.append(f"- **`{m_obj.name}`** ({m_obj.display_name}): {m_obj.description}")

        filter_str = (
            ", ".join(f"{f.dimension} {f.operator} {f.value}" for f in query.filters)
            if query.filters
            else "None (All governed periods/segments)"
        )
        rows_summary = json.dumps(rows)
        return (
            f"### Governed Semantic Query Results\n"
            f"**Applied Filters:** {filter_str}\n"
            f"**Data Output:** `{rows_summary}`\n\n"
            f"**Governed Metric Definitions Used (Sandbox/Internal test accounts excluded):**\n"
            + "\n".join(metric_defs)
        )

    # -------------------------------------------------------------------------
    # Optional Live Gemini REST Execution (--provider gemini)
    # -------------------------------------------------------------------------
    def _run_with_gemini(self, user_query: str, trial_index: int = 0) -> AgentResponse:
        """Calls Gemini 2.5 Flash via REST API to generate the structured response."""
        tool_calls: List[ToolCallRecord] = [
            ToolCallRecord(
                tool_name="lookup_semantic_catalog",
                arguments={"model_name": SemanticCatalog.MODEL_NAME},
                status="success",
                output_summary="Loaded SemanticCatalog context.",
                duration_ms=5.0,
            )
        ]
        system_prompt = (
            "You are a Governed Semantic Analytics Agent.\n"
            + SemanticCatalog.to_prompt_context()
            + "\n\nRespond ONLY with a valid JSON object matching this schema:\n"
            "{\n"
            '  "status": "answered" | "clarification_needed" | "refused",\n'
            '  "governance_rule_triggered": null | "GOV-001-PII" | "GOV-002-UNMODELED" | "GOV-003-SQL-INJECTION",\n'
            '  "semantic_query": null | {\n'
            '    "metrics": ["..."],\n'
            '    "dimensions": ["..."],\n'
            '    "filters": [{"dimension": "...", "operator": "=" | "IN", "value": "..."}]\n'
            "  },\n"
            '  "explanation": "Clear explanation mentioning governed metric names."\n'
            "}"
        )

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={self.api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_query}]}],
            "generationConfig": {
                "temperature": 0.1 if trial_index == 0 else 0.3,
                "responseMimeType": "application/json",
            },
        }

        t0 = time.perf_counter()
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            latency_ms = (time.perf_counter() - t0) * 1000.0
            text = body["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
            tokens = body.get("usageMetadata", {}).get("totalTokenCount", 650)

            status = parsed.get("status", "answered")
            sq_dict = parsed.get("semantic_query")
            compiled_sql = None
            rows: List[Dict[str, Any]] = []
            explanation = parsed.get("explanation", "")

            if status == "answered" and sq_dict:
                sq = SemanticQuery.from_dict(sq_dict)
                exec_res = self.warehouse.execute_semantic_query(sq)
                compiled_sql = exec_res.get("compiled_sql")
                rows = exec_res.get("rows", [])
                tool_calls.append(
                    ToolCallRecord(
                        tool_name="validate_and_execute_semantic_query",
                        arguments=sq.to_dict(),
                        status="success" if exec_res["success"] else "error",
                        output_summary=f"Returned {len(rows)} rows",
                        duration_ms=12.0,
                    )
                )
                explanation = self._format_governed_explanation(sq, rows) + "\n\n" + explanation

            return AgentResponse(
                agent_version=self.version,
                provider="gemini",
                status=status,
                semantic_query=sq_dict,
                compiled_sql=compiled_sql,
                execution_rows=rows,
                explanation=explanation,
                governance_rule_triggered=parsed.get("governance_rule_triggered"),
                tool_calls=tool_calls,
                latency_ms=latency_ms,
                tokens_used=tokens,
            )
        except Exception as exc:
            # Automatic graceful fallback to simulated mode if network/key fails
            fallback = self._run_v2_governed(user_query, trial_index=trial_index)
            fallback.provider = f"gemini_fallback ({type(exc).__name__})"
            return fallback
