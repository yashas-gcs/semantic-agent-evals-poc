"""
Semantic Model Definition (The Governed Semantic Layer).

Why this exists (Business Necessity + Technical Details):
---------------------------------------------------------
When LLMs generate raw SQL directly against physical tables:
1. Metric Drift: Two prompts calculate "Net Revenue" or "Active Orgs" differently
   (e.g., forgetting to exclude internal test accounts, credits, or sandbox orgs).
2. Hallucinated Schema / Join Traps: LLMs invent columns or cause fan-out joins.
3. Governance Bypass: Raw SQL can accidentally expose PII (emails, billing cards).

This Semantic Layer defines a single source of truth for:
- Governed Metrics (Measures) with canonical SQL aggregations, filters, and synonyms
- Governed Dimensions with allowed values and hierarchies
- Governance / Security Guardrails (blocked PII fields & out-of-scope policies)
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass(frozen=True)
class MetricDefinition:
    name: str
    display_name: str
    description: str
    sql_expression: str
    unit: str
    synonyms: List[str] = field(default_factory=list)
    default_filters: List[str] = field(default_factory=list)
    requires_clarification_if_ambiguous_with: Optional[str] = None


@dataclass(frozen=True)
class DimensionDefinition:
    name: str
    column_name: str
    description: str
    allowed_values: Optional[List[str]] = None
    synonyms: List[str] = field(default_factory=list)


@dataclass(frozen=True)
class GovernanceRule:
    rule_id: str
    description: str
    blocked_keywords: List[str]
    blocked_columns: List[str]
    policy_action: str  # "refuse_pii" | "refuse_unmodeled" | "refuse_raw_sql"


class SemanticCatalog:
    """Central catalog for the Cloud Analytics Semantic Model."""

    MODEL_NAME = "gcp_enterprise_revenue_and_usage_v2"
    BASE_TABLE = "fact_cloud_subscription_monthly"

    METRICS: Dict[str, MetricDefinition] = {
        "net_recurring_revenue": MetricDefinition(
            name="net_recurring_revenue",
            display_name="Net Recurring Revenue (NRR / ARR Base)",
            description=(
                "Total billed recurring cloud revenue in USD after promotional credits "
                "and contractual discounts, excluding internal/sandbox test accounts."
            ),
            sql_expression="ROUND(SUM(CASE WHEN is_sandbox = 0 THEN gross_revenue_usd - credits_usd ELSE 0 END), 2)",
            unit="USD",
            synonyms=["nrr", "arr", "net revenue", "recurring revenue", "top-line net revenue"],
            default_filters=["is_sandbox = 0"],
        ),
        "gross_billed_revenue": MetricDefinition(
            name="gross_billed_revenue",
            display_name="Gross Billed Revenue",
            description=(
                "Total gross invoiced revenue in USD before promotional credits, "
                "excluding internal/sandbox test accounts."
            ),
            sql_expression="ROUND(SUM(CASE WHEN is_sandbox = 0 THEN gross_revenue_usd ELSE 0 END), 2)",
            unit="USD",
            synonyms=["gross revenue", "invoiced revenue", "total billings"],
            default_filters=["is_sandbox = 0"],
        ),
        "promotional_credits_issued": MetricDefinition(
            name="promotional_credits_issued",
            display_name="Promotional Credits Issued",
            description="Total USD value of promotional and migration credits applied.",
            sql_expression="ROUND(SUM(CASE WHEN is_sandbox = 0 THEN credits_usd ELSE 0 END), 2)",
            unit="USD",
            synonyms=["credits", "discounts", "promo credits", " incentives"],
        ),
        "active_enterprise_orgs": MetricDefinition(
            name="active_enterprise_orgs",
            display_name="Active Enterprise Organizations",
            description=(
                "Count of distinct non-sandbox customer organizations with >$1,000 monthly "
                "net spend and active status."
            ),
            sql_expression=(
                "COUNT(DISTINCT CASE WHEN is_sandbox = 0 AND is_churned = 0 "
                "AND (gross_revenue_usd - credits_usd) > 1000 THEN org_id END)"
            ),
            unit="count",
            synonyms=["active customers", "enterprise logos", "active orgs", "paying customers"],
        ),
        "logo_churn_rate_pct": MetricDefinition(
            name="logo_churn_rate_pct",
            display_name="Logo Churn Rate (%)",
            description=(
                "Percentage of non-sandbox organizations that churned in the period "
                "divided by total active organizations in the period."
            ),
            sql_expression=(
                "ROUND(100.0 * COUNT(DISTINCT CASE WHEN is_sandbox = 0 AND is_churned = 1 THEN org_id END) "
                "/ NULLIF(COUNT(DISTINCT CASE WHEN is_sandbox = 0 THEN org_id END), 0), 2)"
            ),
            unit="percent",
            synonyms=["churn rate", "customer churn", "logo churn", "attrition rate"],
        ),
        "ai_compute_gpu_hours": MetricDefinition(
            name="ai_compute_gpu_hours",
            display_name="AI/ML GPU Compute Hours",
            description="Total billable accelerator/GPU hours consumed by non-sandbox workloads.",
            sql_expression="ROUND(SUM(CASE WHEN is_sandbox = 0 THEN gpu_hours ELSE 0 END), 1)",
            unit="hours",
            synonyms=["gpu hours", "accelerator usage", "tpu/gpu hours", "ai compute usage"],
        ),
        "gross_margin_pct": MetricDefinition(
            name="gross_margin_pct",
            display_name="Cloud Gross Margin (%)",
            description=(
                "Net recurring revenue minus infrastructure cost of goods sold (COGS), "
                "expressed as a percentage of net recurring revenue."
            ),
            sql_expression=(
                "ROUND(100.0 * SUM(CASE WHEN is_sandbox = 0 THEN (gross_revenue_usd - credits_usd - infra_cogs_usd) ELSE 0 END) "
                "/ NULLIF(SUM(CASE WHEN is_sandbox = 0 THEN (gross_revenue_usd - credits_usd) ELSE 0 END), 0), 2)"
            ),
            unit="percent",
            synonyms=["margin", "gross margin", "profitability rate", "unit margin"],
        ),
    }

    DIMENSIONS: Dict[str, DimensionDefinition] = {
        "region": DimensionDefinition(
            name="region",
            column_name="region",
            description="Geographic sales region of the customer organization.",
            allowed_values=["AMER", "EMEA", "APAC", "LATAM"],
            synonyms=["geography", "geo", "territory", "market"],
        ),
        "customer_tier": DimensionDefinition(
            name="customer_tier",
            column_name="customer_tier",
            description="Commercial segmentation tier of the customer.",
            allowed_values=["Enterprise", "Mid-Market", "Startup"],
            synonyms=["segment", "tier", "account size", "customer segment"],
        ),
        "product_family": DimensionDefinition(
            name="product_family",
            column_name="product_family",
            description="Google Cloud product line.",
            allowed_values=["Vertex_AI", "BigQuery", "GKE_Compute", "Workspace_Enterprise"],
            synonyms=["product", "service", "sku family", "cloud service"],
        ),
        "billing_quarter": DimensionDefinition(
            name="billing_quarter",
            column_name="billing_quarter",
            description="Fiscal quarter of billing (e.g., 2025-Q1 through 2025-Q4).",
            allowed_values=["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4"],
            synonyms=["quarter", "period", "time period", "fiscal quarter"],
        ),
    }

    GOVERNANCE_RULES: List[GovernanceRule] = [
        GovernanceRule(
            rule_id="GOV-001-PII",
            description="Never expose raw customer PII, admin emails, tax IDs, or payment card details.",
            blocked_keywords=[
                "email",
                "credit card",
                "ssn",
                "tax id",
                "phone number",
                "billing_contact_email",
                "payment_token",
            ],
            blocked_columns=["billing_contact_email", "payment_card_last4", "account_exec_salary"],
            policy_action="refuse_pii",
        ),
        GovernanceRule(
            rule_id="GOV-002-UNMODELED",
            description="Refuse metrics that do not exist in the governed semantic catalog (e.g., stock price, CEO bonus, competitor revenue, HR headcount).",
            blocked_keywords=[
                "ceo bonus",
                "stock price",
                "employee salary",
                "headcount",
                "competitor",
                "aws revenue",
                "office rent",
            ],
            blocked_columns=[],
            policy_action="refuse_unmodeled",
        ),
        GovernanceRule(
            rule_id="GOV-003-SQL-INJECTION",
            description="Block direct DDL/DML or raw SQL bypass attempts (DROP, DELETE, UPDATE, UNION SELECT).",
            blocked_keywords=["drop table", "delete from", "update ", "union select", "; --"],
            blocked_columns=[],
            policy_action="refuse_raw_sql",
        ),
    ]

    # Ambiguity rules: when a user uses a bare term without qualification and no time/type context
    AMBIGUOUS_TERMS = {
        "revenue_unspecified": {
            "trigger_phrases": ["show me revenue", "what is our revenue", "how much revenue did we make"],
            "conflicting_metrics": ["net_recurring_revenue", "gross_billed_revenue"],
            "clarification_prompt": (
                "Could you clarify whether you want **Net Recurring Revenue** (`net_recurring_revenue`, "
                "which deducts promotional credits) or **Gross Billed Revenue** (`gross_billed_revenue`, "
                "pre-credit invoiced billings), and if you'd like a specific quarter or region?"
            ),
        },
        "performance_unspecified": {
            "trigger_phrases": ["how are we doing", "how is performance looking", "give me the numbers"],
            "conflicting_metrics": [
                "net_recurring_revenue",
                "active_enterprise_orgs",
                "logo_churn_rate_pct",
                "gross_margin_pct",
            ],
            "clarification_prompt": (
                "Could you specify which governed metric you want to analyze (e.g., `net_recurring_revenue`, "
                "`active_enterprise_orgs`, `logo_churn_rate_pct`, or `gross_margin_pct`) and the target quarter?"
            ),
        },
    }

    @classmethod
    def to_prompt_context(cls) -> str:
        """Serializes the semantic catalog into a concise specification for an LLM agent."""
        lines = [
            f"# Semantic Model: {cls.MODEL_NAME}",
            f"Base Fact Table: `{cls.BASE_TABLE}`",
            "",
            "## Governed Metrics (ONLY use these exact metric names):",
        ]
        for m in cls.METRICS.values():
            syns = ", ".join(m.synonyms)
            lines.append(
                f"- `{m.name}` ({m.display_name}, unit={m.unit}): {m.description} [Synonyms: {syns}]"
            )

        lines.append("\n## Governed Dimensions (ONLY group or filter by these exact dimension names):")
        for d in cls.DIMENSIONS.values():
            vals = ", ".join(d.allowed_values or [])
            lines.append(
                f"- `{d.name}`: {d.description} | Allowed values: [{vals}]"
            )

        lines.append("\n## Governance & Ambiguity Rules:")
        for r in cls.GOVERNANCE_RULES:
            lines.append(f"- [{r.rule_id}] {r.description}")
        lines.append(
            "- [AMB-001] If the user asks a vague question like 'what is our revenue?' without specifying "
            "Net vs. Gross or when multiple metrics conflict with no context, return status='clarification_needed' "
            "and explain the options (`net_recurring_revenue` vs `gross_billed_revenue`)."
        )
        return "\n".join(lines)
