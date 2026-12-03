"""Delegated technical edit (India demo E2, 27 Nov 2026).

The project owner's executive lets ONE outside engineer work on the project's technical record: save
cost bases (form or the workbook's Cost Basis and TEA tabs) and run the TEA from them. Nothing else:
no financing, offtake, returns, sharing, review or publication, and the workbook it downloads carries no
financing or offtake data.

  · stored as a `finance_entitlements` row, capability TECHNICAL_EDIT (revocable, optional expiry), so it
    lists, expires and revokes like every other per-user project grant;
  · the delegate writes in the OWNER's tenant (the record is the owner's), under its own user id, so every
    version and run names who made it;
  · granted only to an ACTIVE account whose business function is ENGINEERING, of a registered company that
    is not the owner, not GEX staff, and holds no reviewer appointment on the project (whoever designs the
    plant does not also review it). Appointing a reviewer from a delegate's company is refused the same way
    (core/reviewer_appointments).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

CAPABILITY = "TECHNICAL_EDIT"
GRANTOR_FUNCTIONS = frozenset({"EXECUTIVE"})
DELEGATE_FUNCTIONS = frozenset({"ENGINEERING"})
BASIS = "technical_delegate"


class DelegateRefused(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Grantee:
    user_id: str
    company_id: str
    company_name: Optional[str]


def may_grant(*, owns_project: bool, business_function: Optional[str]) -> bool:
    return owns_project and business_function in GRANTOR_FUNCTIONS


def _rows(sql: str, params: dict) -> list[dict]:
    from app.core.projects_store import _rows_strict
    return _rows_strict(sql, params)


def validate_grantee(user_id: str, *, project_id: str, owner_tenant: str) -> Grantee:
    """The account the owner names, checked. Refusals carry a code the route returns as 422."""
    uid = (user_id or "").strip()
    if not uid:
        raise DelegateRefused("USER_REQUIRED", "Name the engineer's user id.")
    found = _rows("SELECT user_id, company_id, company_name, business_function, account_state, is_platform_admin "
                  "FROM auth_users WHERE user_id = :u", {"u": uid})
    if not found:
        raise DelegateRefused("UNKNOWN_USER", f"No account '{uid}'.")
    u = found[0]
    if u.get("account_state") != "ACTIVE":
        raise DelegateRefused("ACCOUNT_NOT_ACTIVE", f"The account is {u.get('account_state') or 'not active'}.")
    if u.get("is_platform_admin"):
        raise DelegateRefused("GEX_STAFF", "GEX staff do not edit a client's technical record.")
    if u.get("company_id") == owner_tenant:
        raise DelegateRefused("OWN_COMPANY", "Your own engineers edit the record already; a delegation is for "
                              "an outside company.")
    if u.get("business_function") not in DELEGATE_FUNCTIONS:
        raise DelegateRefused("NOT_ENGINEERING", "Only an engineering account can hold technical edit rights.")
    if not _rows("SELECT 1 FROM tenants WHERE company_id = :c", {"c": u["company_id"]}):
        raise DelegateRefused("COMPANY_NOT_REGISTERED", "The engineer's company is not registered.")
    if _company_reviews(u["company_id"], project_id):
        raise DelegateRefused("COMPANY_REVIEWS_PROJECT", "That company holds a reviewer appointment on this project: "
                              "it cannot also design the plant it reviews.")
    return Grantee(user_id=u["user_id"], company_id=u["company_id"], company_name=u.get("company_name"))


def _company_reviews(company_id: str, project_id: str) -> bool:
    return bool(_rows("SELECT 1 FROM project_access WHERE project_id = :p AND company_id = :c "
                      "AND access_role = 'REVIEWER'", {"p": project_id, "c": company_id}))


def is_delegate(user_id: Optional[str], project_id: str) -> bool:
    """An active (not revoked, not expired) TECHNICAL_EDIT grant for this user on this project."""
    if not user_id:
        return False
    from app.core import entitlements as ent
    return ent.has_active_project_entitlement(user_id, project_id, CAPABILITY)


def company_is_delegate(company_id: str, project_id: str) -> bool:
    """Whether any user of this company holds an active grant on the project (for reviewer independence)."""
    from app.core import entitlements as ent
    users = {r["user_id"] for r in _rows("SELECT user_id FROM auth_users WHERE company_id = :c", {"c": company_id})}
    return any(r["capability"] == CAPABILITY and r["status"] == "active" and r["user_id"] in users
               for r in ent.list_entitlements(project_id=project_id))
