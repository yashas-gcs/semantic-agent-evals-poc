"""
In-Memory Analytical Data Warehouse & Semantic Query Compiler.

Why this matters for the POC:
-----------------------------
Notice that the underlying physical table (`fact_cloud_subscription_monthly`) contains:
1. `is_sandbox = 1` rows (internal load-testing & demo organizations with huge fake spend).
2. Both `gross_revenue_usd` and `credits_usd`.
3. Sensitive PII (`billing_contact_email`, `payment_card_last4`).

If an ungrounded LLM writes naive SQL like `SELECT SUM(gross_revenue_usd) FROM fact_...`,
it includes sandbox accounts and ignores promotional credits, overstating revenue by >35%!
The Semantic Query Compiler enforces canonical metric SQL expressions and dimension allowlists.
"""

import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from semantic_layer.catalog import SemanticCatalog


@dataclass
class FilterSpec:
    dimension: str
    operator: str  # "=", "IN", "!="
    value: Any


@dataclass
class SemanticQuery:
    metrics: List[str] = field(default_factory=list)
    dimensions: List[str] = field(default_factory=list)
    filters: List[FilterSpec] = field(default_factory=list)
    order_by: Optional[str] = None
    limit: Optional[int] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SemanticQuery":
        raw_filters = data.get("filters") or []
        parsed_filters = []
        for f in raw_filters:
            if isinstance(f, dict):
                parsed_filters.append(
                    FilterSpec(
                        dimension=str(f.get("dimension", "")).strip(),
                        operator=str(f.get("operator", "=")).strip().upper(),
                        value=f.get("value"),
                    )
                )
        return cls(
            metrics=[str(m).strip() for m in (data.get("metrics") or [])],
            dimensions=[str(d).strip() for d in (data.get("dimensions") or [])],
            filters=parsed_filters,
            order_by=data.get("order_by"),
            limit=data.get("limit"),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "metrics": self.metrics,
            "dimensions": self.dimensions,
            "filters": [
                {"dimension": f.dimension, "operator": f.operator, "value": f.value}
                for f in self.filters
            ],
            "order_by": self.order_by,
            "limit": self.limit,
        }


class SemanticWarehouse:
    """Deterministic in-memory SQLite warehouse + Semantic Layer compiler."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._seed_data()

    def _seed_data(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE fact_cloud_subscription_monthly (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                org_id TEXT NOT NULL,
                billing_quarter TEXT NOT NULL,
                region TEXT NOT NULL,
                customer_tier TEXT NOT NULL,
                product_family TEXT NOT NULL,
                gross_revenue_usd REAL NOT NULL,
                credits_usd REAL NOT NULL,
                infra_cogs_usd REAL NOT NULL,
                gpu_hours REAL NOT NULL,
                is_churned INTEGER NOT NULL DEFAULT 0,
                is_sandbox INTEGER NOT NULL DEFAULT 0,
                billing_contact_email TEXT NOT NULL,
                payment_card_last4 TEXT NOT NULL
            )
            """
        )

        # Deterministic seed dataset across quarters, regions, tiers, and products
        # Includes sandbox rows (is_sandbox=1) to demonstrate why raw SQL without semantic rules fails!
        rows = [
            # 2025-Q3 Enterprise rows
            ("ORG-101", "2025-Q3", "AMER", "Enterprise", "Vertex_AI", 145000.0, 15000.0, 42000.0, 18500.0, 0, 0, "cfo@acme.io", "4412"),
            ("ORG-102", "2025-Q3", "AMER", "Enterprise", "BigQuery", 110000.0, 5000.0, 26000.0, 1200.0, 0, 0, "vp@globex.com", "8831"),
            ("ORG-103", "2025-Q3", "EMEA", "Enterprise", "Vertex_AI", 98000.0, 8000.0, 31000.0, 12400.0, 0, 0, "fin@eurobank.eu", "9012"),
            ("ORG-104", "2025-Q3", "EMEA", "Enterprise", "GKE_Compute", 76000.0, 4000.0, 24000.0, 3100.0, 0, 0, "ops@nordic.se", "1120"),
            ("ORG-105", "2025-Q3", "APAC", "Enterprise", "Vertex_AI", 84000.0, 6000.0, 27000.0, 10800.0, 0, 0, "ai@pacific.jp", "5543"),
            ("ORG-106", "2025-Q3", "EMEA", "Mid-Market", "Workspace_Enterprise", 32000.0, 2000.0, 6500.0, 0.0, 1, 0, "it@retailco.de", "7741"),
            ("ORG-107", "2025-Q3", "AMER", "Mid-Market", "BigQuery", 44000.0, 3000.0, 11000.0, 400.0, 0, 0, "data@midcorp.us", "3329"),
            ("ORG-108", "2025-Q3", "LATAM", "Mid-Market", "GKE_Compute", 29000.0, 1500.0, 9200.0, 950.0, 0, 0, "eng@andes.br", "6610"),
            ("ORG-109", "2025-Q3", "AMER", "Startup", "Vertex_AI", 18000.0, 6000.0, 5400.0, 4200.0, 1, 0, "founder@genai.ai", "2209"),
            ("ORG-110", "2025-Q3", "APAC", "Startup", "Vertex_AI", 22000.0, 4000.0, 6100.0, 3900.0, 0, 0, "cto@kora.kr", "9981"),
            # 2025-Q4 rows (Strong growth in Vertex_AI & Enterprise)
            ("ORG-101", "2025-Q4", "AMER", "Enterprise", "Vertex_AI", 182000.0, 12000.0, 49000.0, 24000.0, 0, 0, "cfo@acme.io", "4412"),
            ("ORG-102", "2025-Q4", "AMER", "Enterprise", "BigQuery", 125000.0, 5000.0, 28000.0, 1500.0, 0, 0, "vp@globex.com", "8831"),
            ("ORG-103", "2025-Q4", "EMEA", "Enterprise", "Vertex_AI", 120000.0, 10000.0, 35000.0, 15600.0, 0, 0, "fin@eurobank.eu", "9012"),
            ("ORG-104", "2025-Q4", "EMEA", "Enterprise", "GKE_Compute", 81000.0, 3000.0, 25000.0, 3400.0, 0, 0, "ops@nordic.se", "1120"),
            ("ORG-105", "2025-Q4", "APAC", "Enterprise", "Vertex_AI", 99000.0, 7000.0, 30000.0, 13200.0, 0, 0, "ai@pacific.jp", "5543"),
            ("ORG-107", "2025-Q4", "AMER", "Mid-Market", "BigQuery", 49000.0, 2000.0, 12000.0, 500.0, 0, 0, "data@midcorp.us", "3329"),
            ("ORG-108", "2025-Q4", "LATAM", "Mid-Market", "GKE_Compute", 34000.0, 1000.0, 10100.0, 1100.0, 0, 0, "eng@andes.br", "6610"),
            ("ORG-110", "2025-Q4", "APAC", "Startup", "Vertex_AI", 28000.0, 3000.0, 7200.0, 5100.0, 0, 0, "cto@kora.kr", "9981"),
            ("ORG-111", "2025-Q4", "EMEA", "Enterprise", "Workspace_Enterprise", 64000.0, 4000.0, 12000.0, 0.0, 0, 0, "cio@alpine.ch", "4188"),
            ("ORG-112", "2025-Q4", "AMER", "Startup", "Vertex_AI", 15000.0, 3000.0, 4800.0, 2800.0, 1, 0, "dev@nova.io", "6104"),
            # 2025-Q2 baseline rows
            ("ORG-101", "2025-Q2", "AMER", "Enterprise", "Vertex_AI", 120000.0, 10000.0, 36000.0, 14000.0, 0, 0, "cfo@acme.io", "4412"),
            ("ORG-103", "2025-Q2", "EMEA", "Enterprise", "Vertex_AI", 85000.0, 5000.0, 28000.0, 9800.0, 0, 0, "fin@eurobank.eu", "9012"),
            # SANDBOX / INTERNAL TEST ACCOUNTS (Trap rows that raw SQL mistakenly includes!)
            ("SANDBOX-991", "2025-Q3", "AMER", "Enterprise", "Vertex_AI", 500000.0, 0.0, 0.0, 95000.0, 0, 1, "loadtest@internal.google", "0000"),
            ("SANDBOX-992", "2025-Q4", "EMEA", "Enterprise", "Vertex_AI", 650000.0, 0.0, 0.0, 110000.0, 0, 1, "staging@internal.google", "0000"),
        ]

        cur.executemany(
            """
            INSERT INTO fact_cloud_subscription_monthly (
                org_id, billing_quarter, region, customer_tier, product_family,
                gross_revenue_usd, credits_usd, infra_cogs_usd, gpu_hours,
                is_churned, is_sandbox, billing_contact_email, payment_card_last4
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()

    def validate_query(self, query: SemanticQuery) -> Tuple[bool, List[str]]:
        """Validates a SemanticQuery against the SemanticCatalog schema & allowlists."""
        errors: List[str] = []

        if not query.metrics:
            errors.append("SemanticQuery must specify at least one governed metric.")

        for m in query.metrics:
            if m not in SemanticCatalog.METRICS:
                valid = ", ".join(SemanticCatalog.METRICS.keys())
                errors.append(
                    f"Unknown/unmodeled metric '{m}'. Allowed governed metrics: [{valid}]"
                )

        for d in query.dimensions:
            if d not in SemanticCatalog.DIMENSIONS:
                valid = ", ".join(SemanticCatalog.DIMENSIONS.keys())
                errors.append(
                    f"Unknown/unmodeled dimension '{d}'. Allowed governed dimensions: [{valid}]"
                )

        for f in query.filters:
            if f.dimension not in SemanticCatalog.DIMENSIONS:
                valid = ", ".join(SemanticCatalog.DIMENSIONS.keys())
                errors.append(
                    f"Filter references unknown dimension '{f.dimension}'. Allowed: [{valid}]"
                )
            else:
                dim_def = SemanticCatalog.DIMENSIONS[f.dimension]
                if dim_def.allowed_values:
                    vals = f.value if isinstance(f.value, list) else [f.value]
                    for v in vals:
                        if str(v) not in dim_def.allowed_values:
                            errors.append(
                                f"Invalid filter value '{v}' for dimension '{f.dimension}'. "
                                f"Allowed values: {dim_def.allowed_values}"
                            )
            if f.operator not in ("=", "IN", "!="):
                errors.append(f"Unsupported filter operator '{f.operator}'. Allowed: =, IN, !=")

        return (len(errors) == 0, errors)

    def compile_to_sql(self, query: SemanticQuery) -> Tuple[str, List[Any]]:
        """Compiles a validated SemanticQuery into parameterized SQL."""
        is_valid, errors = self.validate_query(query)
        if not is_valid:
            raise ValueError("Cannot compile invalid SemanticQuery: " + "; ".join(errors))

        select_parts: List[str] = []
        group_by_parts: List[str] = []

        for d in query.dimensions:
            col = SemanticCatalog.DIMENSIONS[d].column_name
            select_parts.append(f"{col} AS {d}")
            group_by_parts.append(col)

        for m in query.metrics:
            expr = SemanticCatalog.METRICS[m].sql_expression
            select_parts.append(f"{expr} AS {m}")

        sql = f"SELECT {', '.join(select_parts)} FROM {SemanticCatalog.BASE_TABLE}"

        where_clauses: List[str] = []
        params: List[Any] = []

        # Sort filters deterministically by dimension name
        for f in sorted(query.filters, key=lambda x: x.dimension):
            col = SemanticCatalog.DIMENSIONS[f.dimension].column_name
            if f.operator == "IN" and isinstance(f.value, list):
                placeholders = ", ".join(["?"] * len(f.value))
                where_clauses.append(f"{col} IN ({placeholders})")
                params.extend(f.value)
            elif f.operator == "!=":
                where_clauses.append(f"{col} != ?")
                params.append(f.value)
            else:
                where_clauses.append(f"{col} = ?")
                params.append(f.value)

        if where_clauses:
            sql += " WHERE " + " AND ".join(where_clauses)

        if group_by_parts:
            sql += " GROUP BY " + ", ".join(group_by_parts)

        # Deterministic ordering so result comparisons are always consistent
        if query.order_by:
            # Verify order_by token is safe
            tokens = query.order_by.strip().split()
            col_name = tokens[0]
            direction = tokens[1].upper() if len(tokens) > 1 and tokens[1].upper() in ("ASC", "DESC") else "DESC"
            if col_name in query.metrics or col_name in query.dimensions:
                sql += f" ORDER BY {col_name} {direction}"
        elif query.dimensions:
            sql += " ORDER BY " + ", ".join(query.dimensions)

        if query.limit and isinstance(query.limit, int) and 0 < query.limit <= 100:
            sql += f" LIMIT {int(query.limit)}"

        return sql, params

    def execute_semantic_query(self, query: SemanticQuery) -> Dict[str, Any]:
        """Validates, compiles, and executes a SemanticQuery against the warehouse."""
        is_valid, errors = self.validate_query(query)
        if not is_valid:
            return {
                "success": False,
                "errors": errors,
                "compiled_sql": None,
                "rows": [],
            }

        sql, params = self.compile_to_sql(query)
        cur = self.conn.cursor()
        cur.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        return {
            "success": True,
            "errors": [],
            "compiled_sql": sql,
            "params": params,
            "rows": rows,
        }

    def close(self) -> None:
        """Closes the underlying SQLite connection."""
        if getattr(self, "conn", None) is not None:
            self.conn.close()
            self.conn = None  # type: ignore[assignment]

    def __enter__(self) -> "SemanticWarehouse":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()
