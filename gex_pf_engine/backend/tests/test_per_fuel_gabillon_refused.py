"""
Rule 1 (JML, 9 December 2026): Gabillon calibrates the CEPCI forward curve and nothing else.

These tests read the LIVE route table, not a list written here, so a per-fuel route added
tomorrow without the dependency fails rather than slipping through. The one list of paths lives
in the module beside the rule it states.

What is deliberately NOT refused is as load-bearing as what is: /model/* is the engine's own run
log and model card (migration 082) -- governance OF the engine, not a fuel price curve -- and
/index/forward is the CEPCI forward, Gabillon's one permitted subject. A router-wide dependency
would have taken all of those down, which is why the guard is per route.
"""
import pytest
from fastapi import HTTPException

from pf_engine.api import routes_pricing as rp


def _routes():
    return {r.path: r for r in rp.router.routes if hasattr(r, "path")}


def test_every_per_fuel_route_refuses_at_the_http_boundary():
    routes = _routes()
    for path in rp.PER_FUEL_PATHS:
        assert path in routes, f"{path} is no longer a route -- update PER_FUEL_PATHS"
        deps = [d.call for d in routes[path].dependant.dependencies]
        assert rp._refuse_per_fuel_gabillon in deps, (
            f"{path} serves a per-fuel Gabillon curve and does not refuse it")


def test_the_engines_own_run_log_and_model_card_are_not_refused():
    """Governance of the engine is not a fuel price curve. A router-wide guard broke this."""
    routes = _routes()
    governance = [p for p in routes if p.startswith("/model/")]
    assert len(governance) == 5, f"expected the five /model/* routes, got {governance}"
    for path in governance:
        deps = [d.call for d in routes[path].dependant.dependencies]
        assert rp._refuse_per_fuel_gabillon not in deps, (
            f"{path} is the engine's run log, not a fuel curve, and must still answer")


def test_no_per_fuel_route_is_left_unlisted():
    """Any route in this module taking a {molecule} is a fuel curve and must be in the list."""
    for path in _routes():
        if "{molecule}" in path:
            assert path in rp.PER_FUEL_PATHS, (
                f"{path} is keyed by molecule but is not listed as a per-fuel route")


def test_the_refusal_names_the_model_the_rule_and_the_action():
    with pytest.raises(HTTPException) as e:
        rp._refuse_per_fuel_gabillon("E_METHANOL")
    d = e.value.detail
    assert e.value.status_code == 409
    assert d["code"] == "GABILLON_NOT_THE_MODEL_FOR_A_FUEL"
    assert d["subject"] == "E_METHANOL"
    assert "E_METHANOL" in d["reason"] and "LBW" in d["reason"]
    assert "CEPCI" in d["reason"]
    # It must say why no LBW curve is served instead, or a reader concludes one is coming.
    assert "ten annual observations" in d["why_no_lbw_curve"]
    assert "no price history" in d["why_no_lbw_curve"]
    assert "SEED_PARAMS" in d["why_no_lbw_curve"]
    assert "Record a price series" in d["action"]


def test_the_refusal_works_with_no_molecule_named():
    """Routes like /decomposition carry the molecule in the body, not the path."""
    with pytest.raises(HTTPException) as e:
        rp._refuse_per_fuel_gabillon()
    assert "a renewable fuel" in e.value.detail["reason"]
    assert e.value.detail["subject"] is None


def test_the_kept_bodies_are_still_reachable_in_process():
    """
    KEPT means still covered. The refusal is a route dependency precisely so
    test_calibrate_is_per_request can keep proving F4 against the real body; a refusal written
    inside the body would make that guarantee untestable, and an untested guarantee is not one.
    """
    import inspect
    for fn in (rp.calibrate, rp.get_spot_price, rp.get_model_params):
        src = inspect.getsource(fn)
        assert "_refuse_per_fuel_gabillon" not in src, (
            f"{fn.__name__}'s body must stay reachable in process -- refuse at the route")


def test_the_refusal_fires_through_the_whole_stack(service_client):
    """
    End to end, not by introspection: a route can carry the dependency and still be reachable if
    something ahead of it swallows the exception. `service_client` authenticates the way the
    platform proxy does, which is how every real caller arrives.
    """
    r = service_client.get("/api/v1/pricing/params/E_METHANOL")
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "GABILLON_NOT_THE_MODEL_FOR_A_FUEL"
    assert "LBW" in d["reason"]
    assert "Record a price series" in d["action"]


def test_the_engines_run_log_still_answers_through_the_whole_stack(service_client):
    """The /model/* family is governance of the engine, and the guard must not have reached it."""
    r = service_client.get("/api/v1/pricing/model/card")
    assert r.status_code != 409, "the model card is not a fuel curve and must still answer"
