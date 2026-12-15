"""The CEPCI forward workbook reconciles with the calibration on record (4 Dec 2026).

JML asked for the spreadsheet the CEPCI forward model is based on. The one in his Downloads is a
different model (AR(1), OLS, 2000-2023), so `scripts/make_cepci_workbook_20261204.py` builds the
one for the model in force. Its entire claim is reconciliation: from the five fitted parameters,
the sheet's own cell formulas must reproduce the recorded log-likelihood and the recorded forward.

A workbook nobody checks drifts the moment a formula is edited, and a wrong cell reference is
invisible to the eye. There is no spreadsheet engine on this machine, so these tests EVALUATE the
formulas -- the small subset the sheet uses -- and compare the results with `index_calibration`.
If this fails, the sheet is wrong: the record is the authority.
"""
from __future__ import annotations

import importlib.util
import math
import re
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")
from openpyxl.utils import column_index_from_string, get_column_letter  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_cepci_workbook_20261204.py"


def _load_builder():
    spec = importlib.util.spec_from_file_location("make_cepci_workbook", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    mod = _load_builder()
    out = tmp_path_factory.mktemp("wb") / "CEPCI_forward_model.xlsx"
    assert mod.main(["--out", str(out)]) == 0
    return mod, openpyxl.load_workbook(out, data_only=False)


# ── a very small spreadsheet engine: only what this sheet uses ───────────────────────────────
RANGE = re.compile(r"(\$?[A-Z]{1,3}\$?\d+):(\$?[A-Z]{1,3}\$?\d+)")
REF = re.compile(r"(?:(?:'([^']+)'|([A-Za-z][A-Za-z0-9_ ]*))!)?\$?([A-Z]{1,3})\$?(\d+)")


class Sheet:
    def __init__(self, wb):
        self.wb, self.cache = wb, {}

    def value(self, sheet: str, ref: str):
        key = (sheet, ref.replace("$", ""))
        if key not in self.cache:
            self.cache[key] = None                      # cycle guard
            self.cache[key] = self._eval(sheet, self.wb[sheet][key[1]].value)
        return self.cache[key]

    def _expand(self, sheet, m):
        a, b = (g.replace("$", "") for g in m.groups())
        (c1, r1), (c2, r2) = (re.match(r"([A-Z]+)(\d+)", x).groups() for x in (a, b))
        cells = [f"{get_column_letter(ci)}{ri}"
                 for ci in range(column_index_from_string(c1), column_index_from_string(c2) + 1)
                 for ri in range(int(r1), int(r2) + 1)]
        return "[" + ",".join(f"V('{sheet}','{c}')" for c in cells) + "]"

    def _eval(self, sheet, raw):
        if not (isinstance(raw, str) and raw.startswith("=")):
            return raw
        e, held = raw[1:], []

        def stash(m):
            held.append(self._expand(sheet, m))
            return f"@@{len(held) - 1}@@"

        e = RANGE.sub(stash, e)
        e = REF.sub(lambda m: f"V('{m.group(1) or m.group(2) or sheet}',"
                              f"'{m.group(3)}{m.group(4)}')", e)
        for i, text in enumerate(held):
            e = e.replace(f"@@{i}@@", text)
        e = e.replace("^", "**").replace("PI()", "math.pi")
        for fn, py in (("EXP", "math.exp"), ("LN", "math.log"), ("SQRT", "math.sqrt"),
                       ("SUM", "_sum"), ("MAX", "_max"), ("MIN", "_min"), ("IFERROR", "_iferror")):
            e = re.sub(rf"\b{fn}\(", f"{py}(", e)
        nums = lambda xs: [x for x in xs if isinstance(x, (int, float))]  # noqa: E731
        return eval(e, {"math": math, "V": self.value, "_sum": lambda xs: sum(nums(xs)),
                        "_max": lambda xs: max(nums(xs)), "_min": lambda xs: min(nums(xs)),
                        "_iferror": lambda a, b: a})


def _labelled_row(ws, label):
    for r in range(1, ws.max_row + 1):
        if ws.cell(row=r, column=1).value == label:
            return r
    raise AssertionError(f"no row labelled {label!r}")


def test_the_filter_table_reproduces_the_recorded_log_likelihood(built):
    mod, wb = built
    sheet = Sheet(wb)
    ws = wb["Fit"]
    computed = sheet.value("Fit", f"D{_labelled_row(ws, 'log-likelihood (this sheet)')}")
    stated = ws.cell(row=_labelled_row(ws, "log-likelihood on record"), column=4).value
    # An xlsx cell carries about 15 significant digits, so the quoted value is the record's to
    # that precision and not bit-identical. The sheet's own difference cell shows the residual.
    assert abs(stated - mod.CAL["loglik"]) < 1e-9, "the sheet quotes a different log L"
    assert abs(computed - mod.CAL["loglik"]) < 1e-9, (
        f"the filter table computes {computed!r} against {mod.CAL['loglik']!r} on record")


def test_every_proposed_forward_year_reconciles_to_the_cent(built):
    mod, wb = built
    sheet = Sheet(wb)
    ws = wb["Forward"]
    checked = 0
    for r in range(5, 20):
        year = ws.cell(row=r, column=1).value
        if year not in mod.CAL["forward"]:
            continue
        for col, recorded in (("J", mod.CAL["forward"]), ("L", mod.CAL["p05"]),
                              ("M", mod.CAL["p95"])):
            got = sheet.value("Forward", f"{col}{r}")
            assert abs(got - recorded[year]) < 1e-6, f"{year} {col}: {got} vs {recorded[year]}"
        checked += 1
    assert checked == len(mod.CAL["forward"]) == 5


def test_the_years_beyond_the_proposed_horizon_compute_and_are_marked_unproposed(built):
    """The sheet shows 2031-2035 because it can. They must not read as approved values."""
    mod, wb = built
    sheet = Sheet(wb)
    ws = wb["Forward"]
    seen = 0
    for r in range(5, 20):
        year = ws.cell(row=r, column=1).value
        if not isinstance(year, int) or year in mod.CAL["forward"]:
            continue
        assert isinstance(sheet.value("Forward", f"J{r}"), float)
        assert ws.cell(row=r, column=14).value == "not proposed"
        seen += 1
    assert seen >= 5


def test_the_builder_refuses_a_series_that_is_not_the_one_fitted(built, tmp_path):
    """The reconciliation is only meaningful while the record still hashes to the fit's input. A
    restated observation must stop the sheet being published, not quietly move its numbers."""
    mod, _ = built
    mod.CAL = {**mod.CAL, "series_sha256": "0" * 64}
    with pytest.raises(SystemExit) as exc:
        mod.main(["--out", str(tmp_path / "x.xlsx")])
    assert "re-calibrate" in str(exc.value)


def test_the_first_tab_says_what_the_sheet_cannot_do(built):
    """Overclaiming is the real risk in a workbook: it evaluates the likelihood, it does not
    search for the maximum, and a reader must not take it for the calibration itself."""
    _, wb = built
    text = " ".join(str(c.value) for row in wb["Read me"].iter_rows() for c in row if c.value)
    assert "search is the engine's" in text
    assert "Not a source of truth" in text
    assert "DERIVED" in text and "813.1" in text, "the 2025 provenance must be on the face of it"


# ── the three tabs added 9 Dec 2026: the spot/anchor split and the volatility curve ──────────
# JML: "what I really miss is the ability, as in a simple Gabillon curve, to calibrate for a
# backwardated forward curve ... Gabillon gives me as well a volatility curve which I do not see
# here." A tab that merely LOOKS like a curve is the failure mode, so each claim is evaluated.


@pytest.fixture(scope="module")
def built_file(tmp_path_factory):
    """A fresh module object, so `test_the_builder_refuses...` mutating CAL cannot reach this."""
    mod = _load_builder()
    out = tmp_path_factory.mktemp("wb_state") / "CEPCI_forward_model.xlsx"
    assert mod.main(["--out", str(out)]) == 0
    return mod, out


def _val(ws, label, col=2):
    return ws.cell(row=_labelled_row(ws, label), column=col).value


def test_the_multipliers_at_one_leave_the_filtered_state_exactly_as_the_engine_left_it(built_file):
    """The whole design rests on this: the override must default to a no-op, or every number on
    the Forward tab silently becomes a scenario."""
    mod, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet, ws = Sheet(wb), wb["Spot and anchor"]
    assert _val(ws, "spot multiplier") == 1.0
    assert _val(ws, "anchor multiplier") == 1.0
    for fitted, effective in (("ln S  (spot, log index)", "ln S effective"),
                              ("ln L  (anchor, log)", "ln L effective")):
        a = sheet.value("Spot and anchor", f"B{_labelled_row(ws, fitted)}")
        b = sheet.value("Spot and anchor", f"B{_labelled_row(ws, effective)}")
        assert abs(a - b) < 1e-15, f"{effective} drifted from {fitted}: {a} vs {b}"
    # and the record's own last observation is where the spot sits
    assert abs(sheet.value("Spot and anchor", f"B{_labelled_row(ws, 'S  (spot level)')}") - 813.1) < 0.1


def test_the_fitted_state_is_contango_and_the_sheet_says_so_numerically(built_file):
    mod, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet, ws = Sheet(wb), wb["Spot and anchor"]
    ratio = sheet.value("Spot and anchor", f"B{_labelled_row(ws, 'spot / anchor')}")
    assert 0.98 < ratio < 1.0, f"spot/anchor {ratio}: the 63-point fit is mild contango"
    fwd = wb["Forward"]
    dip = sheet.value("Forward", f"B{_labelled_row(fwd, 'dip below the start')}")
    assert dip >= 0, f"with the fitted state the curve must not be inverted, dip={dip}"


def test_a_spot_above_the_anchor_inverts_the_curve_and_only_its_near_end_moves(built_file):
    """The capability that was missing. Three claims, and the third is what makes the test honest:
    comparing the curve with a starting level read off ANOTHER tab cannot tell a half-wired
    override from a working one, so the curve must be shown to RESPOND to the multiplier."""
    mod, path = built_file

    def curve_at(spot_multiplier, anchor_multiplier=1.0):
        wb = openpyxl.load_workbook(path, data_only=False)
        ws = wb["Spot and anchor"]
        ws.cell(row=_labelled_row(ws, "spot multiplier"), column=2, value=spot_multiplier)
        ws.cell(row=_labelled_row(ws, "anchor multiplier"), column=2, value=anchor_multiplier)
        sheet, fwd = Sheet(wb), wb["Forward"]
        return (sheet.value("Forward", f"B{_labelled_row(fwd, 'starting level (effective spot)')}"),
                sheet.value("Forward", f"B{_labelled_row(fwd, 'dip below the start')}"),
                [sheet.value("Forward", f"J{r}") for r in range(5, 15)])

    base_start, base_dip, base = curve_at(1.0)
    start, dip, curve = curve_at(1.15)

    # 1. it responds, and it responds AT THE FRONT: kappa 1.92 means the spot's influence is
    #    e^-19.2 by the tenth year, so a 15% push must move 2026 and leave 2035 where it was.
    assert curve[0] - base[0] > 10, (
        f"the first forward year barely moved ({base[0]} -> {curve[0]}): the curve is not reading "
        f"the effective state")
    assert abs(curve[-1] - base[-1]) < 0.01, (
        f"the tenth year moved ({base[-1]} -> {curve[-1]}): at kappa 1.92 the spot cannot still be "
        f"reaching that far")
    assert abs(start - base_start * 1.15) < 0.01, "the starting level did not follow the multiplier"

    # 2. it inverts, and it did not before
    assert base_dip >= 0, f"the fitted state must not be inverted, dip={base_dip}"
    assert dip < 0, "the curve did not invert"
    assert curve[0] < start, f"first forward year {curve[0]} is not below the start {start}"

    # 3. and the inversion is short-dated, which is the honest caveat. The crossing year is
    #    derived, not assumed -- it is 2030 on this fit.
    assert curve.index(min(curve)) == 0, "the trough must be the first year, not later"
    crossing = next((i for i, v in enumerate(curve) if v > start), None)
    assert crossing is not None, f"the curve never recovers {start} within ten years: {curve}"
    assert crossing <= 5, (
        f"recovery took {crossing + 1} years; at kappa 1.92 the gap itself is gone within one, so "
        f"anything slower than five means the drift is being mis-applied: {curve}")


def test_lowering_the_anchor_inverts_the_curve_too_and_moves_its_FAR_end(built_file):
    """The mirror of the spot test, and the pair is what pins the wiring: the spot owns the near
    end of the curve and the anchor owns the far end. Either override alone can be left unwired
    without the other's test noticing."""
    mod, path = built_file

    def curve_at(anchor_multiplier):
        wb = openpyxl.load_workbook(path, data_only=False)
        ws = wb["Spot and anchor"]
        ws.cell(row=_labelled_row(ws, "anchor multiplier"), column=2, value=anchor_multiplier)
        sheet, fwd = Sheet(wb), wb["Forward"]
        return (sheet.value("Forward", f"B{_labelled_row(fwd, 'dip below the start')}"),
                [sheet.value("Forward", f"J{r}") for r in range(5, 15)])

    base_dip, base = curve_at(1.0)
    dip, curve = curve_at(0.87)
    assert base[-1] - curve[-1] > 50, (
        f"the tenth year barely moved ({base[-1]} -> {curve[-1]}): the far end of the curve is not "
        f"reading the effective anchor, which is the only state that reaches it")
    assert base_dip >= 0 and dip < 0, (
        f"dropping the anchor below the spot must invert the curve: dip {base_dip} -> {dip}")
    assert curve.index(min(curve)) == 0, "the trough must still be the first year"


def test_the_volatility_curve_runs_from_the_declared_front_end_to_the_estimated_long_end(
        built_file):
    mod, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet, ws = Sheet(wb), wb["Volatility curve"]
    sS, sL = mod.CAL["params"]["sigma_S"], mod.CAL["params"]["sigma_L"]
    rho, k = mod.CAL["params"]["rho"], mod.CAL["params"]["kappa"]
    vols = [sheet.value("Volatility curve", f"D{r}") for r in range(16, 31)]
    # an independent closed form, written here rather than read from the sheet
    for i, tau in enumerate(range(1, 16)):
        a = math.exp(-k * tau)
        want = math.sqrt(sS ** 2 * a * a + 2 * rho * sS * sL * a * (1 - a) + sL ** 2 * (1 - a) ** 2)
        assert abs(vols[i] - want) < 1e-12, f"tau={tau}: {vols[i]} vs {want}"
    assert vols == sorted(vols), "the curve must RISE on a cost index, not fall"
    assert sS < vols[0] < sL, f"one-year vol {vols[0]} must sit between the two volatilities"
    assert abs(vols[-1] - sL) < 1e-6, f"the long end must approach sigma_L: {vols[-1]} vs {sL}"


def test_the_two_models_agree_on_the_term_volatility_of_the_index(built_file):
    """Gabillon's accumulated covariance against the reduced LBW's own cumulative variance. Two
    structures, two implementations: disagreement here means one of them is wired wrong."""
    mod, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet = Sheet(wb)
    for r in range(16, 31):
        gab = sheet.value("Volatility curve", f"I{r}")
        lbw = sheet.value("Volatility curve", f"L{r}")
        assert abs(gab - lbw) < 0.0015, f"row {r}: {gab} vs {lbw}"
    # and the LBW column reproduces the figures on the face of JML's own Forecast tab
    assert abs(sheet.value("Volatility curve", "K16") - 0.0019618866977385704) < 1e-15
    assert abs(sheet.value("Volatility curve", "K30") - 0.05723905727856704) < 1e-14


def test_the_volatility_tab_refuses_to_present_its_front_end_as_estimated(built_file):
    _, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    text = " ".join(str(c.value) for row in wb["Volatility curve"].iter_rows()
                    for c in row if c.value)
    assert "ON A BOUND" in text and "not estimated" in text
    assert "not distinguishable from zero" in text, "rho's standing must be on the face of it"
    assert "IT RISES" in text, "a reader expecting a Samuelson decay must be told"


def test_the_sub_annual_tab_computes_the_invariant_rather_than_asserting_it(built_file):
    """Relabelling a year as a month multiplies kappa by 12 and divides dt by 12. The sheet must
    show the product is untouched, in live cells -- that is the whole answer to the question."""
    _, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    sheet, ws = Sheet(wb), wb["Sub-annual"]
    for label in ("kappa × dt", "transient left after one step",
                  "observations inside one half-life"):
        r = _labelled_row(ws, label)
        # It must be COMPUTED. Two transcribed equal numbers satisfy an equality check and
        # demonstrate nothing -- the tab's whole claim is that the invariance falls out of the
        # Fit tab's own kappa, so a reader can change it and watch the pair stay equal.
        for col in ("B", "C"):
            raw = ws[f"{col}{r}"].value
            assert isinstance(raw, str) and raw.startswith("="), (
                f"{label} {col}{r} is the constant {raw!r}, not a formula")
        if label == "kappa × dt":
            assert "Fit!" in ws[f"B{r}"].value, "the product must read the fitted kappa"
            assert "Fit!" in ws[f"C{r}"].value, "and so must its relabelled twin"
        ann = sheet.value("Sub-annual", f"B{r}")
        mon = sheet.value("Sub-annual", f"C{r}")
        assert abs(ann - mon) < 1e-12, f"{label}: {ann} vs {mon} -- the product is not invariant"
    r = _labelled_row(ws, "kappa")
    assert abs(sheet.value("Sub-annual", f"D{r}") - 12.0) < 1e-9, "the rate must scale by 12"
    r = _labelled_row(ws, "sigma_L")
    assert abs(sheet.value("Sub-annual", f"D{r}") - math.sqrt(12)) < 1e-9, "vol by sqrt(12)"
    text = " ".join(str(c.value) for row in ws.iter_rows() for c in row if c.value)
    assert "ANNUAL AVERAGES" in text and "Working (1960)" in text
    assert "published MONTHLY" in text, "the real route must be stated, not just the refusal"


def test_the_volatility_tab_carries_its_charts_and_they_point_at_the_right_columns(built_file):
    """JML opens the file to SEE the curve. A chart silently dropped by a later edit leaves a
    table that looks complete, so the charts and their source columns are pinned."""
    _, path = built_file
    wb = openpyxl.load_workbook(path, data_only=False)
    ws = wb["Volatility curve"]
    charts = ws._charts
    assert len(charts) == 2, f"expected the sigma_F chart and the cross-check, found {len(charts)}"
    refs = [str(s.val.numRef.f) for c in charts for s in c.series]
    # column D is sigma_F, I is Gabillon's annualised vol, L is the reduced LBW's
    assert any("$D$" in r for r in refs), f"no chart plots sigma_F: {refs}"
    assert any("$I$" in r for r in refs) and any("$L$" in r for r in refs), (
        f"the cross-check must plot BOTH models, got {refs}")
    assert not any("$C$" in r for r in refs), (
        f"a chart is plotting the decay factor instead of a volatility: {refs}")
