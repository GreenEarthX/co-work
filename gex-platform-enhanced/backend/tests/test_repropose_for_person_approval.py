"""The re-proposal of rows no person approved copies the row exactly and approves nothing (26 Nov 2026)."""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

from app.core import reference_registry as reg

PATH = Path(__file__).resolve().parents[1] / "scripts" / "repropose_for_person_approval_20261126.py"
spec = importlib.util.spec_from_file_location("repropose", PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

ROW = {"ref_id": "afda59f3-0d11-46a6-bb80-e47238f62314", "parameter_key": "tea_fx_usd_to_eur", "pathway": "ANY",
       "region": "ANY", "value_low": 0.924, "value_base": 0.924, "value_high": 0.924, "unit": "EUR/USD",
       "currency": None, "price_base_date": None, "source_class": "public_source",
       "source_name": "ECB euro reference exchange rate, 2024 annual average", "source_url": "https://www.ecb.europa.eu/",
       "retrieved_at": "2026-09-22", "valid_from": "2024-01-01", "state": "approved", "approved_by": "MIGRATION_072",
       "note": "Fixed, not spot.", "policy_party": None, "policy_context": None, "policy_reference": None}


def test_the_proposal_is_the_row_word_for_word_valid_from_today():
    p = mod.proposal_from(ROW)
    for k in ("parameter_key", "pathway", "region", "value_low", "value_base", "value_high", "unit",
              "source_class", "source_name", "source_url", "retrieved_at"):
        assert p[k] == ROW[k], k
    assert p["valid_from"] == "2026-11-26" and "MIGRATION_072" in p["note"] and p["note"].endswith("Fixed, not spot.")
    reg.validate_proposal(p)                      # the registry accepts it as a proposal


def test_the_script_never_approves():
    tree = ast.parse(PATH.read_text())
    called = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "propose" in called
    assert not called & {"approve", "reject", "supersede"}
    assert "UPDATE reference_parameter" not in PATH.read_text()
