"""The Returns page sandbox is seeded from the calculation chain (JML, 24 Nov 2026): every chain field
with its source, and an honest 'can step 4 publish now?'. Pure; no database."""
from __future__ import annotations

from app.core import calculation_chain as cc

CB = [{"version_id": "cb1", "version_number": 1, "configuration": {"project_life_years": 25}}]


def run(cid, state="submitted", review=None, at="2026-11-20T23:07:30+00:00", capex=270e6, opex=84.2e6):
    return {"claim_id": cid, "state": state, "review_basis": review, "created_at": at, "cost_basis_version_id": "cb1",
            "capex_eur": capex, "opex_eur_per_year": opex}


def fin(tea, status="ELIGIBLE", v=1):
    return {"version_id": f"f{v}", "version_number": v, "status": status, "tea_claim_id": tea, "saved_at": f"2026-11-1{v}",
            "debt_eur": 114e6, "interest_rate": 0.06, "debt_tenor_years": 15, "grant_eur": 0.0}


def test_north_sea_today_seeds_from_the_current_run_and_says_why_it_cannot_publish():
    bases = [run("OLD", state="superseded", at="2026-11-18T12:00:00+00:00", capex=175e6), run("NEW")]
    s = cc.returns_seed(bases, [fin("OLD")], CB)
    assert s["publishable"] is False and s["tea_claim_id"] == "NEW"
    assert s["fields"]["fci_eur"] == {"value": 270e6, "source": "TEA NEW, SUBMITTED, not reviewed: fixed capital"}
    assert s["fields"]["operating_years"]["value"] == 25
    assert any("not independently reviewed" in r for r in s["reasons"])
    assert any("cites OLD" in r for r in s["reasons"])
    assert "not the current TEA run" in s["fields"]["debt_eur"]["source"]


def test_a_reviewed_run_with_its_financing_case_can_publish():
    s = cc.returns_seed([run("R", state="verified", review="INDEPENDENT")], [fin("R")], CB)
    assert s["publishable"] is True and s["reasons"] == []
    assert s["fields"]["debt_eur"] == {"value": 114e6, "source": "financing case v1"}


def test_an_owner_review_or_a_draft_case_does_not_publish():
    s = cc.returns_seed([run("R", state="verified", review="OWNER_INTERNAL")], [fin("R", status="DRAFT")], CB)
    assert s["publishable"] is False
    assert {"debt_eur", "interest_rate"}.isdisjoint(s["fields"])          # a draft case seeds nothing
    assert any("No ELIGIBLE financing case" in r for r in s["reasons"])


def test_no_run_seeds_nothing():
    s = cc.returns_seed([], [], CB)
    assert s == {"publishable": False, "reasons": ["No TEA run from a saved cost basis."], "fields": {},
                 "tea_claim_id": None, "financing_version_id": None}
