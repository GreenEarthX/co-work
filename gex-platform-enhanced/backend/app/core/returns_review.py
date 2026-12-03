"""A reader's review of a published returns version (alembic 132, India demo E4, 27 Nov 2026).

Who reviews: a reader the owner shared THAT version with (an active RETURNS share naming it, or its case),
from its own company, never the owner. What it records: CONDITIONS (what must be true before it goes
further), QUESTIONS (what it needs answered) or DECLINED (with a reason). There is no "approved": GEX
records a reader's position on a stated basis; a credit decision or a commitment is made elsewhere, by
the reader, and is not a GEX state.

A review names its version. When the owner publishes a later version of that case, or withdraws the
version, the review stays on record and is shown as resting on a superseded or withdrawn basis: it is
never carried over to the new figures.
"""
from __future__ import annotations

import uuid
from typing import Optional

DECISIONS = ("CONDITIONS", "QUESTIONS", "DECLINED")
MAX_ITEMS = 20
MAX_ITEM_CHARS = 500


class ReviewRefused(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def record(*, version: dict, reviewer_user_id: str, reviewer_company_id: Optional[str], decision: str,
           conditions: list, note: Optional[str]) -> dict:
    """The row to insert, validated. The reviewer is the token's user and company, never the body's."""
    decision = (decision or "").strip().upper()
    if decision not in DECISIONS:
        raise ReviewRefused("DECISION_INVALID", f"decision must be one of {list(DECISIONS)} (GEX records no approval).")
    if not reviewer_company_id:
        raise ReviewRefused("COMPANY_REQUIRED", "A review is made by a company; the caller has none.")
    if reviewer_company_id == version["owner_tenant_id"]:
        raise ReviewRefused("OWN_PROJECT", "The owner does not review its own published case.")
    items = [str(c).strip() for c in (conditions or []) if str(c).strip()]
    if len(items) > MAX_ITEMS or any(len(c) > MAX_ITEM_CHARS for c in items):
        raise ReviewRefused("TOO_LONG", f"At most {MAX_ITEMS} items of {MAX_ITEM_CHARS} characters each.")
    note = (note or "").strip() or None
    if decision in ("CONDITIONS", "QUESTIONS") and not items:
        raise ReviewRefused("ITEMS_REQUIRED", f"{decision.title()} need at least one item.")
    if decision == "DECLINED" and not note:
        raise ReviewRefused("REASON_REQUIRED", "Say why the case is declined.")
    return {"review_id": str(uuid.uuid4()), "version_id": version["version_id"], "project_id": version["project_id"],
            "owner_tenant_id": version["owner_tenant_id"], "reviewer_user_id": reviewer_user_id,
            "reviewer_company_id": reviewer_company_id, "decision": decision, "conditions": items, "note": note}


def basis_status(review: dict, versions: list[dict], withdrawn: dict) -> dict:
    """Whether the version a review rests on is still the current one of its case."""
    vid = review["version_id"]
    if vid in withdrawn:
        return {"basis": "WITHDRAWN", "detail": "The owner withdrew this version from reliance."}
    mine = next((v for v in versions if v["version_id"] == vid), None)
    if mine is None:
        return {"basis": "UNKNOWN", "detail": "The version is not readable here."}
    later = [v for v in versions if v["case_id"] == mine["case_id"] and v["version_number"] > mine["version_number"]
             and v["version_id"] not in withdrawn]
    if later:
        newest = max(later, key=lambda v: v["version_number"])
        return {"basis": "SUPERSEDED", "superseded_by": newest["version_id"],
                "superseded_by_number": newest["version_number"],
                "detail": f"A later version (v{newest['version_number']}) of this case exists; this review is "
                          "about v{0} and is not carried over.".format(mine["version_number"])}
    return {"basis": "CURRENT", "detail": "This review rests on the case's current version."}
