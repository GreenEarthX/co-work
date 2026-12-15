"""A window's TERMS decide whether it can be the decision; one declaration says so (8 Dec 2026).

Why this file exists. On 4 December four `index_window_CEPCI*` rows were approved: one NOMINAL
and three REAL, each deflated by a different BEA series. All four are valid fits -- all four are
on record in `index_calibration`, and the three real ones are correctly marked SENSITIVITY there,
where `for_key` never answers from them. But they were ALSO written into `reference_parameter`,
which has one axis only (`state`), and `index_calibration.require_window` reads the registry
rather than the calibration record. So three studies arrived as `approved`, the production gate
read them as competing decisions, answered CONFLICT, and no forward has been proposable since --
which is why the band in force is still the narrow conditional one that `funding.index_exposure`
prices construction at.

The platform was running three claims together: whether the mathematics admits a row, whether a
person approved it, and whether the result can reach production. These tests pin them apart:

  * a REAL window is REFUSED at propose and at approve, before any database read;
  * it stays previewable, and recordable as a SENSITIVITY calibration -- a study must not become
    harder to run, or nobody will run the one that disagrees with them;
  * the rule is declared ONCE, in `reference_catalog.PRICING_TERMS`, and the forward script asks
    it instead of repeating the comparison that used to be the only statement of it in the tree;
  * the REAL validity checks in `_check_index_window` are kept, not deleted, so widening the
    rule cannot silently drop four of them.

No database: the refusal must not need one, and that is itself one of the assertions.
"""
from __future__ import annotations

import ast
import pathlib

import pytest

from app.core import index_window as iw
from app.core import reference_registry as reg
from app.core.reference_catalog import (PRICING_TERMS, index_window_key, terms_can_price,
                                        why_terms_cannot_price, window_terms)

APP = pathlib.Path(__file__).resolve().parents[1] / "app"
SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
FORWARD_SCRIPT = SCRIPTS / "propose_cepci_forward_20261203.py"


def _row(key: str, base: float = 1990.0) -> dict:
    return {"parameter_key": key, "pathway": "ANY", "region": "ANY", "value_base": base,
            "unit": "-", "source_class": "gex_assumption", "source_name": "TEST"}


# ── the declaration ──────────────────────────────────────────────────────────

def test_only_nominal_terms_can_price():
    assert PRICING_TERMS == ("NOMINAL",)
    assert terms_can_price("NOMINAL") and terms_can_price(" nominal ")
    assert not terms_can_price("REAL")
    assert not terms_can_price(None) and not terms_can_price("")


def test_window_terms_reads_the_terms_off_the_key():
    assert window_terms("index_window_CEPCI") == "NOMINAL"
    assert window_terms("index_window_CEPCI_real_US_GDPDEF") == "REAL"
    assert window_terms("index_forward_CEPCI_2030") is None
    assert window_terms("") is None


def test_the_refusal_says_where_a_study_belongs():
    why = why_terms_cannot_price("REAL", "US_GDPDEF")
    assert "US_GDPDEF" in why
    assert "constant money" in why
    # It must name the alternative, not merely say no: a refusal that does not say where the
    # study goes is how four of them ended up in the registry.
    assert "SENSITIVITY" in why


# ── enforced at propose, with no database ────────────────────────────────────

@pytest.mark.parametrize("deflator", ["US_GDPDEF", "US_PIDEF_NRFI", "US_PIDEF_STRUCT",
                                      "US_PIDEF_EQUIP"])
def test_a_real_window_cannot_be_proposed_and_the_check_needs_no_connection(deflator):
    key = index_window_key("CEPCI", deflator)
    with pytest.raises(reg.RegistryError) as e:
        # conn=None on purpose. A refusal that reads the database is a refusal that gets skipped
        # wherever a connection is unavailable, and the terms are in the key.
        reg._check_index_window(None, _row(key))
    assert "constant money" in str(e.value) and key in str(e.value)


def test_a_nominal_window_passes_the_terms_check_untouched():
    # Reaches the database checks, so with no connection it fails for a DIFFERENT reason than
    # terms -- which is the point: the terms gate is not refusing it.
    with pytest.raises(Exception) as e:
        reg._check_index_window(None, _row("index_window_CEPCI"))
    assert "constant money" not in str(e.value)


def test_a_key_outside_the_family_is_not_touched():
    assert reg._check_index_window(None, _row("index_forward_CEPCI_2030")) is None
    assert reg._check_index_window(None, _row("ehb_premium")) is None


# ── enforced at approve too ──────────────────────────────────────────────────

def test_a_real_window_already_proposed_cannot_be_approved():
    """The propose guard does nothing about rows already in the table.

    `index_window_CEPCI_real_US_PIDEF_EQUIP` was proposed on 4 Dec and is still pending. Without
    this, withdrawing the three approved studies would clear `_refuse_a_second_window` and let
    the fourth be approved -- putting a REAL window in force, which the forward script refuses.
    The gate would read satisfied and the pipeline would still be dead.
    """
    key = index_window_key("CEPCI", "US_PIDEF_EQUIP")
    with pytest.raises(reg.RegistryError) as e:
        reg._refuse_approving_a_window_that_cannot_price(_row(key))
    assert e.value.status == 409
    assert "Reject this proposal instead" in str(e.value)


def test_approving_a_nominal_window_is_not_refused_by_terms():
    assert reg._refuse_approving_a_window_that_cannot_price(
        _row("index_window_CEPCI")) is None
    assert reg._refuse_approving_a_window_that_cannot_price(
        _row("cepci_forward_2030")) is None


# ── a study stays a study: runnable, recordable, not proposable ──────────────

def test_a_real_window_is_refused_as_a_proposal_but_not_as_a_preview():
    assert iw._proposal_refusal("CEPCI", None) is None
    assert iw._proposal_refusal("CEPCI", "US_GDPDEF") is not None
    # `_refusals` gates the preview and must NOT carry this: the four real-deflated fits are how
    # anyone knows what the nominal window costs in precision.
    src = (APP / "core" / "index_window.py").read_text()
    body = src.split("def _refusals(")[1].split("\ndef ")[0]
    assert "_proposal_refusal" not in body, (
        "the proposal refusal has leaked into _refusals, which gates the preview: a real-"
        "deflated study would stop being runnable on the console")


def test_the_preview_reports_proposability_so_the_screen_can_say_so_before_the_button():
    src = (APP / "core" / "index_window.py").read_text()
    preview = src.split("def preview(")[1].split("\ndef ")[0]
    assert '"can_be_proposed"' in preview and '"proposal_refusal"' in preview


# ── ONE declaration ──────────────────────────────────────────────────────────

def test_the_forward_script_asks_the_rule_and_does_not_restate_it():
    """Matched on the AST, not the text.

    The first version of this test searched the source for the string "NOMINAL" and failed on
    its own explanatory comment, which quotes the comparison it forbids. A guardrail in this
    tree has to match code.
    """
    src = FORWARD_SCRIPT.read_text()
    assert "terms_can_price" in src, "the forward script must ask the one declaration"
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.Compare):
            continue
        sides = [node.left, *node.comparators]
        if any(isinstance(s, ast.Constant) and s.value == "NOMINAL" for s in sides):
            raise AssertionError(
                f"{FORWARD_SCRIPT.name} line {node.lineno} compares against a NOMINAL literal "
                "again. That comparison was the only statement of this rule in the tree until "
                "8 Dec 2026, and the registry -- which decides what may be approved -- did not "
                "know it, which is how three REAL windows came to be approved. Ask "
                "reference_catalog.terms_can_price.")


def test_both_enforcement_sites_call_the_one_declaration():
    """A behavioural test cannot tell `terms_can_price(t)` from an inlined literal."""
    tree = ast.parse((APP / "core" / "reference_registry.py").read_text())
    wanted = {"_check_index_window", "_refuse_approving_a_window_that_cannot_price"}
    seen = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            calls = {c.func.id for c in ast.walk(node)
                     if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
            assert "terms_can_price" in calls, f"{node.name} decides terms without asking"
            seen.add(node.name)
    assert seen == wanted, f"missing enforcement site(s): {sorted(wanted - seen)}"


def test_pricing_terms_is_declared_once_in_the_tree():
    hits = [p for p in list(APP.rglob("*.py")) + list(SCRIPTS.rglob("*.py"))
            if "PRICING_TERMS = " in p.read_text()]
    assert [p.name for p in hits] == ["reference_catalog.py"], (
        f"PRICING_TERMS is assigned in {[p.name for p in hits]}; two declarations of one rule "
        "is how the horizon cap came to have three values")


# ── the retained checks are conditional on the rule, not dead ────────────────

def test_widening_the_rule_brings_the_real_validity_checks_back(monkeypatch):
    """They are kept rather than deleted for exactly this case.

    If somebody builds the inflation view and widens PRICING_TERMS, a real window must still
    name a registered deflator at the same frequency. Deleting the branches would make widening
    one constant silently drop four validity checks.
    """
    import app.core.reference_catalog as cat
    monkeypatch.setattr(cat, "PRICING_TERMS", ("NOMINAL", "REAL"))
    key = index_window_key("CEPCI", "US_GDPDEF")
    with pytest.raises(Exception) as e:
        reg._check_index_window(None, _row(key))
    # Past the terms gate now, and into the checks that need a connection.
    assert "constant money" not in str(e.value)
