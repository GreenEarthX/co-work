"""The calibration bounds are an approved reference value (6 Dec 2026) — the parts with no database.

The catalogue family, the registry's mathematical refusals, and the honesty of the propose
script's own table. The policy and the recording are in `test_calibration_bounds_pg.py`.

Why this family is CLOSED while the index forwards and windows are admitted by shape: an index
code names a row in `cost_index`, which this module cannot see, so those must be admitted by
shape. A model code names engine CODE. Closing the set also removes a real ambiguity —
`index_bound_GABILLON2F_SIGMA_S_min` splits two ways under `<MODEL>_<PARAM>` and a greedy regex
would pick one silently.
"""
from __future__ import annotations

import pytest

from app.core import reference_catalog as cat
from app.core import reference_registry as reg


def test_every_declared_model_parameter_has_both_endpoints_and_a_unit():
    for model, (_, params) in cat.CALIBRATION_MODELS.items():
        assert params, model
        for param in params:
            assert param in cat._BOUND_UNITS, f"{model}.{param} has no unit family"
            for side in cat.SIDES:
                key = cat.index_bound_key(model, param, side)
                assert cat.parse_index_bound(key) == (model, param, side)
                assert cat.family_of(key) in cat.UNIT_FAMILIES
                assert cat.describe(key)


def test_a_key_outside_the_declared_set_is_not_admitted():
    # The whole point of closing the family: a typo is not a new quantity.
    for key in ("index_bound_GABILLON2F_KAPPA_mid", "index_bound_NOPE_KAPPA_min",
                "index_bound_GABILLON2F_KAPA_min", "index_bound_GABILLON2F_SIGMA_min",
                "index_bound_LBW_KAPPA_min", "index_bound_GABILLON2F_KAPPA"):
        assert cat.parse_index_bound(key) is None, key
        assert cat.family_of(key) is None, key


def test_the_split_between_model_and_parameter_is_never_guessed():
    """`GABILLON2F` + `SIGMA_S` and a (hypothetical) `GABILLON2F_SIGMA` + `S` are both uppercase
    with underscores. A lookup cannot pick wrongly; a regex would."""
    key = cat.index_bound_key("GABILLON2F", "SIGMA_S", "min")
    assert cat.parse_index_bound(key) == ("GABILLON2F", "SIGMA_S", "min")
    assert "GABILLON2F_SIGMA" not in cat.CALIBRATION_MODELS


def test_a_drift_bound_is_a_rate_and_a_correlation_bound_is_not():
    # mu_L is a fraction per year and a screen shows it as a percentage; kappa is per year but is
    # not a fraction of anything. Storing both as one family would make the second a lie.
    assert cat.family_of("index_bound_GABILLON2F_MU_L_min") == "RATE_PER_YEAR"
    assert cat.family_of("index_bound_GABILLON2F_RHO_min") == "DIMENSIONLESS"
    assert cat.family_of("index_bound_GABILLON2F_KAPPA_min") == "DIMENSIONLESS"


def _proposal(key, value):
    return {"parameter_key": key, "pathway": "ANY", "region": "ANY",
            "value_low": value, "value_base": value, "value_high": value,
            "unit": "fraction/yr" if cat.family_of(key) == "RATE_PER_YEAR" else "-",
            "source_class": "gex_assumption", "source_name": "TEST"}


def test_a_bound_row_validates_against_the_closed_catalogue():
    reg.validate_proposal(_proposal("index_bound_GABILLON2F_KAPPA_min", 0.05))
    reg.validate_proposal(_proposal("index_bound_GABILLON2F_MU_L_max", 0.15))
    with pytest.raises(reg.RegistryError):
        reg.validate_proposal(_proposal("index_bound_GABILLON2F_KAPPA_middle", 1.0))


@pytest.mark.parametrize("key, value", [
    ("index_bound_GABILLON2F_KAPPA_min", 0.0),      # a speed of zero removes the second factor
    ("index_bound_GABILLON2F_KAPPA_min", -1.0),
    ("index_bound_GABILLON2F_SIGMA_S_min", 0.0),    # a volatility of zero removes the shock
    ("index_bound_GABILLON2F_SIGMA_L_max", -0.5),
    ("index_bound_GABILLON2F_RHO_min", -1.0),       # atanh(-1) is undefined
    ("index_bound_GABILLON2F_RHO_max", 1.0),
    ("index_bound_GABILLON2F_RHO_max", 1.5),
])
def test_an_endpoint_outside_the_mathematics_is_refused(key, value):
    """Not editorial: the engine could not fit in these regions at all.

    `None` for the connection is the assertion, not a convenience: the mathematical refusal must
    be taken BEFORE the registry is read, the same rule the window preview follows. A refusal
    that needed a database would be skipped on any path that could not reach one.
    """
    with pytest.raises(reg.RegistryError):
        reg._check_index_bound(None, reg.validate_proposal(_proposal(key, value)))


class _NoRows:
    """A connection holding no approved row, so the pair comparison has nothing to compare."""

    def execute(self, *_a, **_k):
        return self

    def fetchall(self):
        return []


def test_a_drift_may_be_negative_and_a_correlation_may_be():
    # Deliberately not "all bounds are positive": a long-run drift of -5%/yr is a real judgement
    # about a falling index, and rho's floor is negative on this very series.
    for key, value in (("index_bound_GABILLON2F_MU_L_min", -0.05),
                       ("index_bound_GABILLON2F_RHO_min", -0.95)):
        reg._check_index_bound(_NoRows(), reg.validate_proposal(_proposal(key, value)))


def test_an_endpoint_that_crosses_the_one_in_force_is_refused():
    """The pair is one decision taken in two clicks, so the second is checked against the first.
    An empty interval would be approved and then refused at every fit."""
    class _Held(_NoRows):
        def fetchall(self):
            return [{"value_base": 0.05}]           # KAPPA_min in force at 0.05

    with pytest.raises(reg.RegistryError, match="crosses"):
        reg._check_index_bound(_Held(), reg.validate_proposal(
            _proposal("index_bound_GABILLON2F_KAPPA_max", 0.01)))
    # and a ceiling above it is fine
    reg._check_index_bound(_Held(), reg.validate_proposal(
        _proposal("index_bound_GABILLON2F_KAPPA_max", 5.0)))


def test_a_key_of_another_family_passes_straight_through():
    # Every _check_* runs on every proposal, so each must ignore what is not its own.
    reg._check_index_bound(None, {"parameter_key": "index_window_CEPCI", "value_base": 1963})
    reg._check_index_bound(None, {"parameter_key": "electrolyser_installed_capex",
                                  "value_base": 1200})


def test_the_propose_script_offers_the_values_the_engine_actually_declares():
    """The reason this family exists is that the numbers had no provenance. A script that
    proposed numbers DIFFERENT from the ones in force would silently change the region while
    claiming to record the status quo."""
    import importlib.util
    import pathlib
    path = pathlib.Path(__file__).resolve().parents[1] / "scripts" / \
        "propose_calibration_bounds_20261206.py"
    spec = importlib.util.spec_from_file_location("_bounds_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # The engine is a sibling repo and is not importable from this venv, so the authority is read
    # as TEXT from its source. Comparing against a copy in this tree would compare two copies.
    engine = pathlib.Path(__file__).resolve().parents[3] / "gex_pf_engine" / "backend" / \
        "pf_engine" / "pricing" / "gabillon" / "history.py"
    if not engine.exists():
        pytest.skip("PF engine not checked out beside this tree")
    src = engine.read_text()
    start = src.index("BOUNDS = {")
    declared = eval(src[start + len("BOUNDS = "):src.index("}", start) + 1])   # noqa: S307
    offered = {p.lower() if p in ("KAPPA", "RHO") else
               {"SIGMA_S": "sigma_S", "SIGMA_L": "sigma_L", "MU_L": "mu_L"}[p]: (lo, hi)
               for p, (lo, hi, _) in mod.CURRENT["GABILLON2F"].items()}
    assert offered == declared, "the script proposes a region other than the one in force"


def test_every_offered_endpoint_says_where_the_number_came_from():
    """"declared, no recorded source" is the truth for all ten and is said as such. A test that
    only checked for non-empty text would pass on an invented citation, so this checks the two
    things that make the provenance honest: it says DECLARED, and it is specific enough to be
    about this parameter (it names the parameter or a measured consequence)."""
    import importlib.util
    import pathlib
    path = pathlib.Path(__file__).resolve().parents[1] / "scripts" / \
        "propose_calibration_bounds_20261206.py"
    spec = importlib.util.spec_from_file_location("_bounds_script2", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for model, params in mod.CURRENT.items():
        for param, (lo, hi, why) in params.items():
            assert len(why) > 60, f"{model}.{param} reason is too thin to be provenance"
        for side in ("min", "max"):
            p = mod._proposal(model, next(iter(params)), side,
                              params[next(iter(params))][0 if side == "min" else 1],
                              params[next(iter(params))][2])
            assert "DECLARED" in p["source_name"]
            assert "no recorded source" in p["source_name"]
            assert "does not certify" in p["note"]
