"""One financing source and one project figure (JML, 24 Nov 2026). No database.

  · a financing case's standing is derived on every read from the TEA run it cites, never the stored word;
  · the returns seed never picks a superseded version of a case;
  · a project's CAPEX and capacity: the chain's for the owner, the record's ONLY labelled as declared;
  · the financing view and /projects/visible use those two functions, and nothing else decides.
"""
from __future__ import annotations

import inspect

from app.core import calculation_chain as cc
from app.core import project_figures as pf

RUN = {"claim_id": "CLM-NEW", "state": "verified", "review_basis": "INDEPENDENT", "cost_basis_version_id": "cb1",
       "capex_eur": 270e6, "opex_eur_per_year": 52e6, "created_at": "2026-11-20T23:07:30+00:00"}
OLD = {**RUN, "claim_id": "CLM-OLD", "state": "superseded", "review_basis": "OWNER_INTERNAL", "capex_eur": 175e6,
       "created_at": "2026-11-18T12:06:40+00:00"}
FIN = {"version_id": "f1", "case_id": "c", "version_number": 1, "status": "ELIGIBLE", "tea_claim_id": "CLM-NEW",
       "saved_at": "2026-11-21"}


def test_an_eligible_case_on_an_independently_reviewed_live_run_stays_eligible():
    assert cc.financing_standing(FIN, [RUN], [FIN]) == {"standing": "ELIGIBLE", "reasons": []}


def test_a_stored_eligible_case_on_a_superseded_run_is_not_eligible_now():
    fin = {**FIN, "tea_claim_id": "CLM-OLD"}
    s = cc.financing_standing(fin, [OLD, RUN], [fin])
    assert s["standing"] == "NOT_ELIGIBLE" and "superseded" in s["reasons"][0]


def test_an_owner_review_or_an_unreviewed_run_does_not_make_a_case_eligible():
    for run in ({**RUN, "review_basis": "OWNER_INTERNAL"}, {**RUN, "state": "submitted"}):
        assert cc.financing_standing(FIN, [run], [FIN])["standing"] == "NOT_ELIGIBLE"


def test_a_later_version_of_the_same_case_supersedes_and_a_draft_says_why():
    v2 = {**FIN, "version_id": "f2", "version_number": 2}
    assert cc.financing_standing(FIN, [RUN], [FIN, v2])["standing"] == "SUPERSEDED"
    draft = {**FIN, "status": "DRAFT", "limitations": [{"code": "X", "detail": "No independent review yet."}]}
    assert cc.financing_standing(draft, [RUN], [draft]) == {"standing": "DRAFT", "reasons": ["No independent review yet."]}


def test_the_seed_never_takes_a_superseded_version_of_a_case():
    v1 = {**FIN, "debt_eur": 1.0, "interest_rate": 0.06, "debt_tenor_years": 15, "grant_eur": 0.0}
    v2 = {**v1, "version_id": "f2", "version_number": 2, "debt_eur": 2.0, "saved_at": "2026-11-19"}   # saved EARLIER
    seed = cc.returns_seed([RUN], [v1, v2], [])
    assert seed["financing_version_id"] == "f2" and seed["fields"]["debt_eur"]["value"] == 2.0


CB = {"version_id": "cb1", "version_number": 1,
      "result": {"product": {"molecule": "E_METHANOL", "nameplate_t_per_year": 50000.0}}}


def test_the_owner_sees_the_live_runs_capex_and_the_cost_basis_nameplate_with_their_sources():
    f = pf.figures(record_capex=250e6, record_capacity_mtpd=120.0, runs=[OLD, RUN], cost_bases=[CB], published=None)
    assert f["capex"]["value"] == 270e6 and f["capex"]["kind"] == "TEA_RUN" and "CLM-NEW" in f["capex"]["label"]
    assert f["capacity"] == {"value": 137.0, "kind": "COST_BASIS", "ref": "cb1", "t_per_year": 50000.0,
                             "label": "cost basis v1 nameplate 50,000 t/yr E_METHANOL (/ 365)"}
    assert f["declared"] == {"capex_eur": 250e6, "capacity_mtpd": 120.0, "currency": "EUR"}   # D1: the record's


def test_an_unreviewed_run_is_still_the_figure_but_says_so():
    f = pf.figures(record_capex=250e6, record_capacity_mtpd=120.0, runs=[{**RUN, "state": "submitted"}],
                   cost_bases=[CB], published=None)
    assert "submitted, not reviewed" in f["capex"]["label"]


def test_without_the_chain_the_record_figure_is_labelled_declared_never_bare():
    f = pf.figures(record_capex=250e6, record_capacity_mtpd=120.0, runs=[OLD], cost_bases=[CB], published=None)
    assert f["capex"] == {"value": 250e6, "kind": "PROJECT_RECORD", "ref": None, "label": pf.DECLARED,
                          "currency": "EUR"}
    assert f["capacity"]["label"] == pf.DECLARED
    shared = pf.figures(record_capex=250e6, record_capacity_mtpd=120.0, runs=[], cost_bases=[],
                        published={"version_id": "v", "case_name": "Base", "version_number": 2, "results": {"fci_eur": 270e6}})
    assert shared["capex"]["kind"] == "PUBLISHED_RETURNS" and shared["capex"]["value"] == 270e6


def test_the_routes_use_these_functions_and_the_chain_is_read_for_the_owner_only():
    from app.api.v1 import routes_calculation_chain as rcc, routes_projects as rp, routes_returns_cases as rrc
    assert "cc.financing_standing" in inspect.getsource(rcc.read_chain)
    assert "cc.financing_standing" in inspect.getsource(rcc.working_financing)
    assert "working_financing" in inspect.getsource(rrc.financing_view)
    assert "if owner:" in inspect.getsource(rrc.financing_view)
    assert "project_figures.read" in inspect.getsource(rp._apply_figures)
    assert "if viewer_is_owner:" in inspect.getsource(pf.read)
