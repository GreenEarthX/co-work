"""POST /calibrate answers the caller only (JML, 26 Nov 2026, Phase A finding F4).

It used to write its fit into the process-global `_calibrated` dict, so any caller's floor
or quotes became the reference every later request read (every project, every TEA run's
market reference) until the engine restarted. The fit is now returned and nothing else.
"""
from __future__ import annotations

import asyncio

from pf_engine.api import routes_pricing as rp


def _req(floor: float):
    return rp.CalibrateRequest(molecule="E_METHANOL", observations=[], capex_floor_eur_t=floor)


def test_a_calibration_does_not_change_what_other_requests_read(monkeypatch):
    before = rp._get_or_default_calibration("E_METHANOL")
    logged = []
    monkeypatch.setattr(rp, "log_param_change", lambda *a, **k: logged.append(a), raising=False)
    out = asyncio.run(rp.calibrate(_req(before.capex_floor_eur * 3 + 1000)))
    assert out["applied"] is False and out["status"] == "calibrated_for_this_request"
    assert out["capex_floor_eur"] != before.capex_floor_eur          # the caller got its own fit
    after = rp._get_or_default_calibration("E_METHANOL")
    assert after is before                                          # nobody else sees it
    assert after.capex_floor_eur == before.capex_floor_eur
    assert logged == []                                             # nothing applied, nothing logged


def test_the_route_never_writes_the_shared_calibration():
    import ast
    import inspect
    tree = ast.parse(inspect.getsource(rp.calibrate))
    writes = [n for n in ast.walk(tree) if isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Store)
              and isinstance(n.value, ast.Name) and n.value.id == "_calibrated"]
    assert writes == []


def test_the_model_fits_a_copy_never_the_seed():
    from pf_engine.core.gabillon import SEED_PARAMS, get_gabillon_model
    seed = SEED_PARAMS["E_METHANOL"]
    snapshot = dict(vars(seed))
    get_gabillon_model().calibrate([], seed.capex_floor_eur_t * 5 + 1000, "E_METHANOL", 42.0)
    assert dict(vars(seed)) == snapshot


# ── F9 (26 Nov 2026): the date a calibration carries ─────────────────────────────

def test_a_seed_fit_keeps_its_seed_s_own_date_for_every_molecule():
    from pf_engine.core.gabillon import SEED_PARAMS, get_gabillon_model
    model = get_gabillon_model()
    dates = set()
    for mol, seed in SEED_PARAMS.items():
        r = model.calibrate([], 0, mol)
        assert r.last_calibrated == seed.last_calibrated, mol      # nothing fitted, nothing re-dated
        dates.add(r.last_calibrated)
    assert len(dates) > 1          # the seeds state different dates; a literal made them all one


def test_a_fit_to_market_data_carries_the_day_it_was_made(monkeypatch):
    from datetime import datetime, timezone
    from pf_engine.core import gabillon as g
    obs = [g.PriceObservation(date="2026-11-20", price_eur=820.0, tenor_months=t, source="test",
                              molecule="E_METHANOL", volume_tonnes=1.0) for t in (1, 12, 36)]
    r = g.get_gabillon_model().calibrate(obs, 0, "E_METHANOL")
    assert r.n_observations == 3
    assert r.last_calibrated == datetime.now(timezone.utc).date().isoformat()
    assert r.params.last_calibrated == r.last_calibrated
    assert g.SEED_PARAMS["E_METHANOL"].last_calibrated == "2026-03-22"     # the seed is untouched


def test_no_calibration_date_is_typed_into_the_pipeline():
    # AST, not text: the comment that explains the fix quotes the old literal.
    import ast
    import inspect
    import re
    import textwrap
    from pf_engine.core.gabillon import GabillonModel
    tree = ast.parse(textwrap.dedent(inspect.getsource(GabillonModel.calibrate)))
    dates = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
             and re.fullmatch(r"20\d\d-\d\d-\d\d", n.value)]
    assert dates == []
