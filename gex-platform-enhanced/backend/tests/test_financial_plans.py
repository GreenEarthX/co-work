"""Who in the owner reads financial plans, and what an outsider is told (JML, 25 Nov 2026). No database.

  · the owner's CEO, COO (EXECUTIVE) and CFO (FINANCE_TREASURY) read financing and returns by default;
    engineering and commercial see the chain's cost bases and TEA runs only;
  · every route that serves a financial plan uses the one rule (core/financial_plans.py);
  · an outsider asking for a TEA run is told "Verify your rights and permissions status.", not "no record".
"""
from __future__ import annotations

import inspect

import pytest

from app.core import financial_plans as fp


@pytest.mark.parametrize("function, reads", [("EXECUTIVE", True), ("FINANCE_TREASURY", True),
                                             ("ENGINEERING", False), ("COMMERCIAL", False), (None, False)])
def test_the_owners_ceo_cfo_coo_read_financial_plans_and_no_one_else_by_default(function, reads):
    assert fp.reads_financial_plans("owner", {"business_function": function}) is reads
    assert fp.reads_financial_plans("share", {"business_function": function}) is False   # not the owner


def test_the_refusal_says_only_to_verify_rights():
    assert fp.refusal() == {"code": "NO_RIGHTS", "message": "Verify your rights and permissions status."}


def test_every_financial_plan_route_uses_the_one_rule():
    from app.api.v1 import routes_calculation_chain as rcc, routes_returns_cases as rrc
    for fn in (rcc.read_chain, rcc.returns_seed, rrc.list_cases, rrc._one, rrc.financing_view):
        assert "fp.reads_financial_plans" in inspect.getsource(fn), fn.__name__
    src = inspect.getsource(rcc.read_chain)
    assert src.index("fp.reads_financial_plans") < src.index('_read("financing_case_version"')   # withheld before read


def test_an_outsider_asking_for_a_tea_run_is_told_to_verify_its_rights():
    from app.api.v1 import routes_tea
    src = inspect.getsource(routes_tea.current_base_case)
    assert "fp.refusal()" in src and "403" in src
    assert "no live base case for project" not in src


def test_the_snapshot_speaks_the_chains_words():
    from app.api.v1 import routes_economics
    src = inspect.getsource(routes_economics.economics_snapshot)
    assert "_run_word" in src and "appointed independent" in src and "IE/CFO" not in src


def test_a_reader_with_nothing_shared_gets_the_refusal_not_an_empty_view_and_the_chain_says_the_same():
    from app.api.v1 import routes_calculation_chain as rcc, routes_returns_cases as rrc
    assert 'fp.refusal("RETURNS_NOT_SHARED")' in inspect.getsource(rrc.financing_view)
    assert 'fp.refusal("OWNER_ONLY")' in inspect.getsource(rcc._chain_reader)
