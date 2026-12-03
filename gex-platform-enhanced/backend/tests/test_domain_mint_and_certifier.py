"""Two domain-rule corrections (JML, 27 Nov 2026, found seeding the India demo). Pure policy, no database.

1. Minting a token is classed as a MARKET act, so core/market_policy decides who mints (Commercial). Before,
   the finance domain admitted only the CEO and CFO, whom market_policy refuses: nobody could mint.
2. A CERTIFIER service type may write the verification domain (record its evidence reviews).
"""
from app.core.domain_authorization import check_domain_access

COMMERCIAL = {"business_function": "COMMERCIAL", "service_type": None}
CFO = {"business_function": "FINANCE_TREASURY", "service_type": None}
CERTIFIER = {"business_function": "COMPLIANCE_LEGAL", "service_type": "CERTIFIER"}


def test_commercial_may_reach_the_mint_and_market_policy_decides_the_rest():
    for path in ("/api/v1/tokens/", "/api/v1/tokens"):
        ok, domain, _ = check_domain_access(COMMERCIAL, path, "POST")
        assert ok and domain == "marketplace"


def test_only_the_mint_moved_other_token_writes_stay_finance():
    for path, method in (("/api/v1/tokens/t1/transition", "POST"), ("/api/v1/tokens/t1", "DELETE")):
        ok, domain, _ = check_domain_access(COMMERCIAL, path, method)
        assert not ok and domain == "finance"
        assert check_domain_access(CFO, path, method)[0]


def test_the_mint_is_not_a_finance_write_any_more():
    ok, domain, _ = check_domain_access(CFO, "/api/v1/tokens/", "POST")
    assert not ok and domain == "marketplace"


def test_a_certifier_may_record_evidence_reviews_and_nothing_financial():
    ok, domain, _ = check_domain_access(CERTIFIER, "/api/v1/bankability/evidence", "POST")
    assert ok and domain == "verification"
    assert not check_domain_access(CERTIFIER, "/api/v1/calculation-chain/p/financing", "POST")[0]
    assert not check_domain_access(CERTIFIER, "/api/v1/tokens/", "POST")[0]
