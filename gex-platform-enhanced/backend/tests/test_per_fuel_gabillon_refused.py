"""
Rule 1 (JML, 9 December 2026): Gabillon calibrates the CEPCI forward curve and nothing else.

NO DATABASE and NO ENGINE. That is itself an assertion: the rule is the platform's, so a caller
must be told "this model does not apply here" whether or not PostgreSQL answers and whether or
not the PF engine is up. A refusal that needs either is one that gets skipped where they are
missing, and with the engine down a proxied refusal would arrive as 503 "engine unavailable" --
which reads as "come back later", the opposite of what is true.
"""
import ast
import inspect

import pytest
from fastapi import HTTPException

from app.api.v1 import routes_pricing_proxy as pp


def _routes():
    return {r.path: r for r in pp.router.routes if hasattr(r, "path")}


def test_every_per_fuel_proxy_route_refuses():
    routes = _routes()
    for path in pp.PER_FUEL_PROXY_PATHS:
        assert path in routes, f"{path} is no longer a route -- update PER_FUEL_PROXY_PATHS"
        deps = [d.call for d in routes[path].dependant.dependencies]
        assert pp._refuse_per_fuel_gabillon in deps, (
            f"{path} serves a per-fuel Gabillon curve and does not refuse it")


def test_the_decomposition_routes_keep_their_finance_entitlement():
    """
    The refusal is ADDED to the entitlement, never in place of it. If rule 1 is ever widened,
    dropping the entitlement with it would expose the model internals the 1a ticket restricted.
    """
    routes = _routes()
    for path in ("/decomposition", "/decomposition/multi-tenor"):
        # The entitlement arrives as a closure named `_dep`; its QUALNAME names the factory,
        # which is what identifies it.
        quals = [getattr(d.call, "__qualname__", "") for d in routes[path].dependant.dependencies]
        assert any("require_finance_entitlement" in q for q in quals), (
            f"{path} lost its finance entitlement: {quals}")


def test_the_project_scoped_curve_is_not_refused():
    """
    /curve/* and /offtake/* fit a curve to ONE PROJECT's own LCOF from its financial model --
    the engine's own docstring says "not against a molecule market". That is a third subject:
    neither the CEPCI forward nor a fuel's market price. The two rules as given do not assign
    it, so it is deliberately left alone rather than retired on an assumption. Open for JML.
    """
    routes = _routes()
    untouched = [p for p in routes if p.startswith(("/curve", "/pf/curve", "/offtake", "/pf/offtake"))]
    assert untouched, "expected the project-scoped routes to still exist"
    for path in untouched:
        deps = [d.call for d in routes[path].dependant.dependencies]
        assert pp._refuse_per_fuel_gabillon not in deps, (
            f"{path} is a project-scoped curve, not a fuel curve, and must still answer")


def test_the_refusal_names_the_model_the_rule_and_the_action():
    with pytest.raises(HTTPException) as e:
        pp._refuse_per_fuel_gabillon("E_METHANOL")
    d = e.value.detail
    assert e.value.status_code == 409
    assert d["code"] == "GABILLON_NOT_THE_MODEL_FOR_A_FUEL"
    assert "E_METHANOL" in d["reason"] and "LBW" in d["reason"] and "CEPCI" in d["reason"]
    assert "ten annual observations" in d["why_no_lbw_curve"]
    assert "no price history" in d["why_no_lbw_curve"]
    assert "SEED_PARAMS" in d["why_no_lbw_curve"]
    assert "market_spot_reference" in d["action"]


def test_the_refusal_does_not_ask_the_engine():
    """A platform rule must not depend on the engine being reachable to be stated."""
    src = inspect.getsource(pp._refuse_per_fuel_gabillon)
    for forbidden in ("_call_pricing", "_call_engine", "_call_pf", "httpx", "await"):
        assert forbidden not in src, (
            f"the refusal reaches for {forbidden}; it must answer from the key alone")


def test_the_console_no_longer_asks_the_engine_for_a_fuel_curve():
    """
    The GEX console screen opened by asking /params/{molecule} per molecule. It must not, and
    this is checked on the SOURCE rather than by behaviour: with the engine down the old code
    answered with an engine_error and an empty table, which passes any test that only looks at
    the output.
    """
    from app.api.v1 import routes_gex_console as gc
    src = inspect.getsource(gc.gabillon_parameters)
    tree = ast.parse(inspect.cleandoc(src.split('"""')[0] + "pass") if False else src)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    names = {getattr(c.func, "id", getattr(getattr(c.func, "attr", None), "__str__", lambda: "")())
             for c in calls}
    assert "_call_pricing" not in names
    assert "_call_pricing" not in src, "the console must not ask the engine for molecule params"


def test_the_console_states_the_rule_instead_of_an_empty_table():
    """
    "The model does not apply here" and "the engine did not answer" are different facts. On the
    screen where someone judges the model they must not be confused, so the payload carries a
    reason -- not an empty list and not an engine_error.
    """
    from app.api.v1 import routes_gex_console as gc
    src = inspect.getsource(gc.gabillon_parameters)
    assert '"fuel_curves"' in src
    assert '"applies": False' in src
    assert "LBW" in src
    assert "ten annual observations" in src
    assert "n_observations = 0" in src
