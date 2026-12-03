"""Who in the owner reads its financial plans, and what an outsider is told (JML, 25 Nov 2026).

JML: "The CEO, CFO, COO can by default read financial plans." The accounts carry a business
function, not a title: CEO and COO are EXECUTIVE, the CFO is FINANCE_TREASURY. Financial plans
are the financing cases, the published returns versions and their sandbox seed, the financing
view (Capital Stack, Debt Waterfall), the DEVEX brief and the economics snapshot. Engineering
and commercial still read the cost bases and the TEA runs on the chain; a financial plan
reaches them only through a share the owner makes (RETURNS_SHARE / DEVEX_SHARE), as for any
other reader.

JML, same day: a refusal tells an outsider "Verify your rights and permissions status." and
nothing else, never that a record does not exist.
"""
from __future__ import annotations

from app.core.devex_share import PRODUCER_FUNCTIONS

FINANCIAL_PLAN_FUNCTIONS = PRODUCER_FUNCTIONS          # EXECUTIVE (CEO, COO) and FINANCE_TREASURY (CFO)
NO_RIGHTS = "Verify your rights and permissions status."


def reads_financial_plans(basis: str, payload: dict) -> bool:
    return basis == "owner" and (payload or {}).get("business_function") in FINANCIAL_PLAN_FUNCTIONS


def refusal(code: str = "NO_RIGHTS") -> dict:
    return {"code": code, "message": NO_RIGHTS}
