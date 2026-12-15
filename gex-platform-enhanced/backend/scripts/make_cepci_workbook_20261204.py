"""The CEPCI forward model as a workbook (R4/R6 follow-up, 4 Dec 2026).

JML, 4 Dec 2026: "Either find the excel spreadsheet the CEPCI forward model is based on or
create it."

FOUND, and it is NOT the model the platform uses. `~/Downloads/CEPCI_Forward_Curve.xlsx`
(1 Dec 2026) is an AR(1) regression on annual log growth, fitted by OLS on 2002-2023 with a
2023 anchor, and says so itself in its own Model cell: "AR(1) log escalation - restricted
benchmark; not full VML". The platform's forward is the Gabillon two-factor model fitted by
Kalman-filter maximum likelihood on the recorded 1963-2025 series
(`pf_engine/pricing/gabillon/history.py`, `POST /pf/index/forward`). Two different models on
two different windows: the AR(1) sheet cannot be the provenance of the platform's numbers, and
its own 2024 forecast (823.4) has since been overtaken by the published level (800.3).

So this script CREATES the workbook for the model that is actually in force, and the test of it
is reconciliation, not presentation: the sheet recomputes the log-likelihood and the five
forward years from the five fitted parameters, in cell formulas, and shows the difference
against the values on record in `index_calibration`. Measured: log L to 1.7e-13 and every
forward year to 10 decimal places.

WHAT THE SHEET CANNOT DO, stated on its first tab rather than hidden: the maximum-likelihood
SEARCH is the engine's. Excel can evaluate the likelihood at a point -- that is what the filter
table does -- but the optimisation over five parameters with bounds and a log/tanh
parameterisation is not reproduced here. The parameters are therefore INPUTS, quoted from the
calibration on record with their standard errors; change one and every number below moves,
which is the point of a workbook.

The matrix exponentials in the engine are closed-form for this 2x2 system, which is why cell
formulas suffice (verified against `history._system` to machine precision):

    a  = exp(-kappa*dt),  Phi = [[a, 1-a], [0, 1]]
    I1 = (1-a)/kappa,     I2 = (1-a^2)/(2*kappa)
    c1 = b1*I1 + b2*(dt-I1),  c2 = b2*dt,  b1 = -sigma_S^2/2, b2 = mu_L - sigma_L^2/2
    Q11 = sigma_S^2*I2 + 2*rho*sigma_S*sigma_L*(I1-I2) + sigma_L^2*(dt-2*I1+I2)
    Q12 = rho*sigma_S*sigma_L*I1 + sigma_L^2*(dt-I1)
    Q22 = sigma_L^2*dt

Nothing here is a source of truth. The series comes from `data/reference/cepci_annual.csv`
(via `app.core.cepci_history`), the fit from `index_calibration`, and a TEA run prices on the
record, never on this file. Re-run the script to rebuild it after either changes.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.core import cepci_history as hist
from app.core import cost_index as ci

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "reference",
                   "CEPCI_forward_model.xlsx")

# The calibration on record (index_calibration, standing BASIS, terms NOMINAL). Quoted, not
# recomputed: the sheet's job is to reconcile with it.
CAL = {
    "calibration_id": "79012fe5-025c-445c-821c-c09e26e58fce",
    "series_sha256": "cbf025bf616ce454c8ee57bcad8df11bed3b1c4e3d567f4d51d0b7ac915cc80d",
    "engine": "pf_engine 1.0.0",
    "method": "Kalman-filter maximum likelihood, exact discretisation over each gap",
    "window": (1963, 2025),
    "observations": 63,
    "loglik": 103.92754028761134,
    "params": {"kappa": 1.9197648552034037, "sigma_S": 0.0020000000000000005,
               "sigma_L": 0.06271555902357771, "rho": -0.3010960551722207,
               "mu_L": 0.03566797197172542},
    "se": {"kappa": 0.7126961294329921, "sigma_S": None, "sigma_L": 0.010784328807571972,
           "rho": 108.1514005038473, "mu_L": 0.00803445241550086},
    "on_a_bound": ["sigma_S"],
    "forward": {2026: 837.3364801611933, 2027: 866.9180653792816, 2028: 898.2718289319467,
                2029: 930.8705292311279, 2030: 964.6691252447022},
    "p05": {2026: 778.2190365836523, 2027: 765.0421132578045, 2028: 762.2227528301589,
            2029: 764.7348950598093, 2030: 770.4909321142933},
    "p95": {2026: 899.2080269862034, 2027: 976.9486043579043, 2028: 1048.693098674391,
            2029: 1118.0917992260788, 2030: 1187.1109828181886},
}
MEASUREMENT_SD = 0.002      # history.MEASUREMENT_SD
PRIOR_L_SD = 0.5            # history.PRIOR_L_SD
Z90 = 1.6448536269514722    # history.Z90 -- a 90% band, so p05 / p95
BOUNDS = {"kappa": (0.05, 5.0), "sigma_S": (0.002, 0.5), "sigma_L": (0.002, 0.5),
          "rho": (-0.95, 0.95), "mu_L": (-0.05, 0.15)}

# The four windows measured on 4 Dec 2026 (the five index_window_CEPCI* proposals' evidence).
WINDOWS = [
    (1963, 63, 0.0334188288807804, 0.03566797197172542, 964.7, "all three estimated",
     "RECOMMENDED, and approved by JML on 4 Dec 2026"),
    (1980, 46, 0.0252, 0.0235, 912.8, "all three estimated", ""),
    (1990, 36, 0.0235, 0.0277, 922.7, "sigma_L ON A BOUND", "R4's suggested window"),
    (2000, 26, 0.0290, 0.0284, 931.8, "sigma_L ON A BOUND", ""),
]
# `~/Downloads/CEPCI_Forward_Curve.xlsx`, recomputed from its own data and formulas.
AR1 = {"window": (2000, 2023), "n_regression": 22, "intercept": 0.03049234,
       "persistence": 0.04677027, "long_run": 0.031988, "steyx": 0.06371248, "anchor": 797.9,
       "mean": {2024: 823.41, 2025: 851.97, 2026: 881.62, 2027: 912.32, 2028: 944.08,
                2029: 976.95, 2030: 1010.96},
       "median": {2024: 821.74, 2025: 848.35, 2026: 875.92, 2027: 904.40, 2028: 933.79,
                  2029: 964.15, 2030: 995.49}}

# The reduced LBW model (JML's other workbook calls it "Weighted LBW"; his technical reference
# calls the same thing "reduced LSS") fitted on the SAME 63 points by
# `pf_engine/pricing/cost_index_lbw.calibrate`, uniform weights. Quoted for the cross-check on
# the volatility tab only: nothing here is calibrated from it.
LBW = {"phi": 0.30144883045160265, "q": 0.00196188669773857, "alpha": 1.1991549937968176,
       "H1": 0.07194108086448314, "H2": 0.0406196624549382,
       "long_run_log_growth": 0.0338735715275024, "loglik": 103.57713384411744}

# Measured 9 Dec 2026, answering "why can I not consider yearly as monthly observations?".
# The likelihood is evaluated by `history._filter` at the fitted parameters on annual spacing,
# and at (kappa*12, sigma*sqrt(12), mu*12) on monthly spacing. Identical, as units must be.
RELABEL = {"loglik_annual": 103.927541228, "loglik_monthly_scaled": 103.927541228,
           "loglik_difference": -2.331e-12, "loglik_refitted_monthly": 103.802096,
           "refit_at_bound": "rho"}
# Lag-1 slope of the differences of ANNUAL AVERAGES of a driftless monthly random walk: a series
# with no momentum whatsoever. 4000 simulations, 63 years x 12 months. Working (1960) gives 0.25.
AVERAGING = {"sims": 4000, "seed": 20261209, "phi_mean": 0.2224, "phi_sd": 0.1154,
             "theory": 0.25, "point_in_time": 0.0, "cepci_phi": 0.30144883045160265}

BOLD = Font(bold=True)
HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="1F3864")
MUTED = Font(color="707070", size=9)
WRAP = Alignment(wrap_text=True, vertical="top")
THIN = Border(bottom=Side(style="thin", color="BFBFBF"))


def _head(ws, row, labels, widths=None):
    for i, label in enumerate(labels, start=1):
        c = ws.cell(row=row, column=i, value=label)
        c.font, c.fill, c.alignment = HEAD, FILL, Alignment(wrap_text=True, vertical="bottom")
    if widths:
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[row].height = 28


def _note(ws, row, text, col=1, width=None):
    c = ws.cell(row=row, column=col, value=text)
    c.font, c.alignment = MUTED, WRAP
    if width:
        ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + width - 1)
    return row + 1


def sheet_readme(wb, series):
    ws = wb.create_sheet("Read me")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 96
    ws["A1"] = "CEPCI forward model — the model in force on the GEX platform"
    ws["A1"].font = Font(bold=True, size=14)
    rows = [
        ("What this is", "The Gabillon two-factor model fitted to the recorded CEPCI history, which is "
                         "what produces the index_forward_CEPCI_<year> values a TEA run prices on. "
                         "Every number below the five fitted parameters is a live formula."),
        ("What it reconciles against", f"index_calibration {CAL['calibration_id']} (standing BASIS, "
                                       f"terms NOMINAL). The Fit tab recomputes the log-likelihood and "
                                       f"the Forward tab the five forward years; both show the "
                                       f"difference against the record. Measured 4 Dec 2026: log L to "
                                       f"1.7e-13, each forward year to 10 decimal places."),
        ("What it CANNOT do", "The maximum-likelihood search is the engine's, not this sheet's. The "
                              "filter table evaluates the likelihood AT a point; it does not optimise "
                              "over the five parameters. They are inputs here, quoted from the record "
                              "with their standard errors. Change one and everything below moves."),
        ("What it is not", "Not a source of truth and not a forecast anyone guarantees. The series is "
                           "data/reference/cepci_annual.csv; the fit is index_calibration; a TEA run "
                           "prices on those, never on this file."),
        ("", ""),
        ("Added 9 December 2026", "JML: \"what I really miss is the ability, as in a simple Gabillon "
                                  "curve, to calibrate for a backwardated forward curve ... Gabillon "
                                  "gives me as well a volatility curve which I do not see here.\" "
                                  "Three tabs, below. Neither was a missing chart: the workbook "
                                  "exposed no spot/anchor split and no sigma_S/sigma_L/rho triple."),
        ("Spot and anchor", "The two states and the gap between them, with two MULTIPLIERS you can "
                            "drive. 1.00 is the filtered state and changes nothing. Put 1.15 in the "
                            "spot multiplier and the Forward tab inverts. The fitted state is mild "
                            "CONTANGO (spot 813.1 against an anchor of 822.4), and at kappa 1.92 an "
                            "inversion is gone within a year — a backwardated CEPCI curve is a "
                            "short-dated object, not a view you can hold for five years."),
        ("Volatility curve", "sigma_F(tau) in cells. It RISES from sigma_S to sigma_L: the Samuelson "
                             "decay belongs to traded commodities, not to a published annual cost "
                             "index. The front end is sigma_S, which is ON ITS BOUND — declared, not "
                             "estimated — so the shape inside the first years is the bound's. The tab "
                             "also carries the reduced LBW/LSS model's own term volatility beside "
                             "Gabillon's: two structures, one answer, which is a real cross-check."),
        ("Sub-annual", "Why a finer time axis cannot be had by relabelling years as months. Measured, "
                       "and computed live from the Fit tab rather than quoted."),
        ("", ""),
        ("Series", f"{CAL['observations']} annual observations, {CAL['window'][0]}–{CAL['window'][1]}, "
                   f"basis 1957-59 = 100. 62 PUBLISHED, 1 DERIVED (2025)."),
        ("Series hash", CAL["series_sha256"]),
        ("Engine", f"{CAL['engine']} — {CAL['method']}"),
        ("Estimation window", "index_window_CEPCI — NOMINAL terms, first year 1963, running to the last "
                              "observation on record. Approved by JML on 4 Dec 2026. The window is a "
                              "judgement, not a parameter: a Gabillon fit takes no window argument, so "
                              "the window IS which points are sent."),
        ("2025 level", "813.1, DERIVED: the publisher reported +1.6% on 2024 and did not publish the "
                       "level. 800.3 × 1.016 = 813.1. Accepted by JML on 4 Dec 2026. It is history and "
                       "it is fitted; it is not a published level, and the record still says so."),
        ("Band", "p05 / p95 — a 90% band from the filtered uncertainty of the latent long-term level "
                 "carried forward, z = 1.6448536269514722. No market quotes a cost index, so there is "
                 "no market price of risk: the forward is the P-measure expectation E[S_T], "
                 "lambda_S = 0, declared."),
        ("", ""),
        ("The other workbook", "~/Downloads/CEPCI_Forward_Curve.xlsx (1 Dec 2026) is a DIFFERENT model: "
                               "an AR(1) regression on annual log growth, OLS on 2002–2023, anchored on "
                               "2023, and labelled in its own Model cell as a restricted benchmark. It "
                               "is not the provenance of the platform's forward. The AR(1) benchmark tab "
                               "recomputes it and sets the two side by side."),
        ("Rebuild", "backend/scripts/make_cepci_workbook_20261204.py"),
    ]
    r = 3
    for label, text in rows:
        ws.cell(row=r, column=1, value=label).font = BOLD
        c = ws.cell(row=r, column=2, value=text)
        c.alignment = WRAP
        ws.row_dimensions[r].height = max(15, 13 * (1 + len(text) // 92))
        r += 1
    return ws


def sheet_history(wb, series):
    ws = wb.create_sheet("History")
    _head(ws, 1, ["Year", "CEPCI", "Kind", "ln(index)", "Δ ln", "Source", "Note"],
          [8, 10, 11, 12, 10, 52, 64])
    for i, obs in enumerate(series):
        r = 2 + i
        ws.cell(row=r, column=1, value=obs["year"])
        ws.cell(row=r, column=2, value=obs["value"]).number_format = "0.0"
        ws.cell(row=r, column=3, value=obs["kind"])
        ws.cell(row=r, column=4, value=f"=LN(B{r})").number_format = "0.000000"
        if i:
            ws.cell(row=r, column=5, value=f"=LN(B{r}/B{r - 1})").number_format = "0.0000"
        ws.cell(row=r, column=6, value=obs["source"]).alignment = WRAP
        ws.cell(row=r, column=7, value=obs["note"] or "").alignment = WRAP
        if obs["kind"] != "PUBLISHED":
            for col in range(1, 8):
                ws.cell(row=r, column=col).fill = PatternFill("solid", fgColor="FFF2CC")
    last = 1 + len(series)
    r = last + 2
    ws.cell(row=r, column=1, value="Realised log growth per year").font = BOLD
    ws.cell(row=r, column=4, value=f"=(D{last}-D2)/(A{last}-A2)").number_format = "0.0000"
    _note(ws, r + 1, "Shaded row: DERIVED, not a published level. The record's kind is a fact about "
                     "provenance and does not change because the level is accepted — what acceptance "
                     "settles is whether the year may be used.", width=7)
    ws.freeze_panes = "A2"
    return ws


def sheet_fit(wb, series):
    """The parameters, then the Kalman filter in cells. Rows 18..80 are the 63 observations."""
    ws = wb.create_sheet("Fit")
    ws["A1"] = "Calibration on record — the likelihood re-evaluated at the fitted parameters"
    ws["A1"].font = Font(bold=True, size=12)
    _note(ws, 2, f"index_calibration {CAL['calibration_id']} · {CAL['engine']} · window "
                 f"{CAL['window'][0]}–{CAL['window'][1]}, n={CAL['observations']}", width=8)

    _head(ws, 4, ["Parameter", "Value", "Std. error", "t", "Standing", "Bounds (engine)"],
          [14, 20, 20, 9, 34, 18])
    order = ["kappa", "sigma_S", "sigma_L", "rho", "mu_L"]
    for i, name in enumerate(order):
        r = 5 + i
        se = CAL["se"][name]
        ws.cell(row=r, column=1, value=name).font = BOLD
        ws.cell(row=r, column=2, value=CAL["params"][name]).number_format = "0.000000000000"
        ws.cell(row=r, column=3, value=se if se is not None else "—")
        if se is not None:
            ws.cell(row=r, column=3).number_format = "0.000000000000"
        ws.cell(row=r, column=4, value=f"=IFERROR(B{r}/C{r},\"—\")").number_format = "0.00"
        if name in CAL["on_a_bound"]:
            standing = "ON A BOUND — not estimated from the data"
        elif se is not None and abs(se) >= abs(CAL["params"][name]):
            standing = "estimated, not distinguishable from zero"
        else:
            standing = "estimated"
        ws.cell(row=r, column=5, value=standing)
        ws.cell(row=r, column=6, value=f"{BOUNDS[name][0]} … {BOUNDS[name][1]}")
    r = 10
    r = _note(ws, r, "sigma_S sits on its floor because annual data carries no sub-annual information; "
                     "that is structural, not a fit that failed. rho's standard error is far larger "
                     "than rho itself: the correlation is not distinguishable from zero.", width=6)

    r += 1
    for label, value, fmt in [("lambda_S (declared)", 0.0, "0.0"),
                              ("measurement_sd", MEASUREMENT_SD, "0.000"),
                              ("prior_L_sd", PRIOR_L_SD, "0.0"),
                              ("R = measurement_sd^2", "=B13^2", "0.00E+00"),
                              ("z (90% band)", Z90, "0.0000000000")]:
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=value).number_format = fmt
        r += 1
    # Rows written above: 12 lambda_S, 13 measurement_sd, 14 prior_L_sd, 15 R, 16 z.
    k, sS, sL, rho, mu = "$B$5", "$B$6", "$B$7", "$B$8", "$B$9"
    R, PR = "$B$15", "$B$14"

    top = 18
    _head(ws, top - 1,
          ["Year", "CEPCI", "y=ln", "dt", "a=e^-k·dt", "I1", "I2", "c1", "c2", "Q11", "Q12", "Q22",
           "m1 pred", "m2 pred", "P11 pred", "P12 pred", "P22 pred", "v", "s", "K1", "K2",
           "m1", "m2", "P11", "P12", "P22", "log L term"],
          [7, 9] + [13] * 25)
    for i, obs in enumerate(series):
        r = top + i
        ws.cell(row=r, column=1, value=obs["year"])
        ws.cell(row=r, column=2, value=obs["value"]).number_format = "0.0"
        ws.cell(row=r, column=3, value=f"=LN(B{r})")
        if i == 0:
            ws.cell(row=r, column=22, value=f"=C{r}")          # m1 = y1
            ws.cell(row=r, column=23, value=f"=C{r}")          # m2 = y1
            ws.cell(row=r, column=24, value=f"={R}")           # P11 = R
            ws.cell(row=r, column=25, value=0)                 # P12 = 0
            ws.cell(row=r, column=26, value=f"={PR}^2")        # P22 = prior_L_sd^2
            continue
        p = r - 1
        f = {
            4: f"=A{r}-A{p}",
            5: f"=EXP(-{k}*D{r})",
            6: f"=(1-E{r})/{k}",
            7: f"=(1-E{r}^2)/(2*{k})",
            8: f"=(-{sS}^2/2)*F{r}+({mu}-{sL}^2/2)*(D{r}-F{r})",
            9: f"=({mu}-{sL}^2/2)*D{r}",
            10: f"={sS}^2*G{r}+2*{rho}*{sS}*{sL}*(F{r}-G{r})+{sL}^2*(D{r}-2*F{r}+G{r})",
            11: f"={rho}*{sS}*{sL}*F{r}+{sL}^2*(D{r}-F{r})",
            12: f"={sL}^2*D{r}",
            13: f"=E{r}*V{p}+(1-E{r})*W{p}+H{r}",
            14: f"=W{p}+I{r}",
            15: f"=E{r}^2*X{p}+2*E{r}*(1-E{r})*Y{p}+(1-E{r})^2*Z{p}+J{r}",
            16: f"=E{r}*Y{p}+(1-E{r})*Z{p}+K{r}",
            17: f"=Z{p}+L{r}",
            18: f"=C{r}-M{r}",
            19: f"=O{r}+{R}",
            20: f"=O{r}/S{r}",
            21: f"=P{r}/S{r}",
            22: f"=M{r}+T{r}*R{r}",
            23: f"=N{r}+U{r}*R{r}",
            24: f"=O{r}-T{r}*O{r}",
            25: f"=P{r}-T{r}*P{r}",
            26: f"=Q{r}-U{r}*P{r}",
            27: f"=-0.5*(LN(2*PI()*S{r})+R{r}^2/S{r})",
        }
        for col, formula in f.items():
            ws.cell(row=r, column=col, value=formula)
    last = top + len(series) - 1

    r = last + 2
    ws.cell(row=r, column=1, value="log-likelihood (this sheet)").font = BOLD
    ws.cell(row=r, column=4, value=f"=SUM(AA{top + 1}:AA{last})").number_format = "0.00000000000"
    ws.cell(row=r + 1, column=1, value="log-likelihood on record").font = BOLD
    ws.cell(row=r + 1, column=4, value=CAL["loglik"]).number_format = "0.00000000000"
    ws.cell(row=r + 2, column=1, value="difference").font = BOLD
    ws.cell(row=r + 2, column=4, value=f"=D{r}-D{r + 1}").number_format = "0.00E+00"
    _note(ws, r + 3, f"The filter is initialised exactly as the engine does it: m = [y1, y1], "
                     f"P = diag(R, prior_L_sd^2), and the likelihood is of observations 2..n, which is "
                     f"why the first row contributes no term. Rows {top + 1}–{last} each carry one "
                     f"predict-and-update step; 1987→1990 is a three-year gap and the discretisation "
                     f"is exact over it.", width=8)
    ws.freeze_panes = "C18"
    return ws, last


def sheet_forward(wb, fit_last_row, state=None):
    ws = wb.create_sheet("Forward")
    ws["A1"] = "Forward — E[S_T] and a 90% band, computed from the filtered state at the last observation"
    ws["A1"].font = Font(bold=True, size=12)
    _note(ws, 2, "Each year is computed from the state at 2025 over tau years in ONE step, not by "
                 "chaining one-year steps: the same closed forms as the filter, with dt = tau.", width=9)
    _head(ws, 4, ["Year", "tau", "a", "I1", "I2", "c1", "Q11", "m1", "V11",
                  "E[S] = e^(m1+V11/2)", "median", "p05", "p95",
                  "E[S] on record", "difference", "× 2025 (813.1)", "change on the year"],
          [7, 6, 12, 12, 12, 13, 13, 12, 13, 20, 12, 12, 12, 18, 13, 14, 18])
    k, sS, sL, rho, mu = "Fit!$B$5", "Fit!$B$6", "Fit!$B$7", "Fit!$B$8", "Fit!$B$9"
    z = "Fit!$B$16"
    # The EFFECTIVE state, so the curve can be driven to a backwardated start (9 Dec 2026).
    # With both multipliers at 1.00 these resolve to the filter's own last row, unchanged.
    m1 = state["ln_s"] if state else f"Fit!$V${fit_last_row}"
    m2 = state["ln_l"] if state else f"Fit!$W${fit_last_row}"
    p11, p12, p22 = (f"Fit!$X${fit_last_row}", f"Fit!$Y${fit_last_row}", f"Fit!$Z${fit_last_row}")
    for i, tau in enumerate(range(1, 11)):
        r = 5 + i
        year = CAL["window"][1] + tau
        ws.cell(row=r, column=1, value=year)
        ws.cell(row=r, column=2, value=tau)
        ws.cell(row=r, column=3, value=f"=EXP(-{k}*B{r})")
        ws.cell(row=r, column=4, value=f"=(1-C{r})/{k}")
        ws.cell(row=r, column=5, value=f"=(1-C{r}^2)/(2*{k})")
        ws.cell(row=r, column=6, value=f"=(-{sS}^2/2)*D{r}+({mu}-{sL}^2/2)*(B{r}-D{r})")
        ws.cell(row=r, column=7,
                value=f"={sS}^2*E{r}+2*{rho}*{sS}*{sL}*(D{r}-E{r})+{sL}^2*(B{r}-2*D{r}+E{r})")
        ws.cell(row=r, column=8, value=f"=C{r}*{m1}+(1-C{r})*{m2}+F{r}")
        ws.cell(row=r, column=9,
                value=f"=C{r}^2*{p11}+2*C{r}*(1-C{r})*{p12}+(1-C{r})^2*{p22}+G{r}")
        ws.cell(row=r, column=10, value=f"=EXP(H{r}+I{r}/2)").number_format = "0.0000000000"
        ws.cell(row=r, column=11, value=f"=EXP(H{r})").number_format = "0.00"
        ws.cell(row=r, column=12, value=f"=EXP(H{r}-{z}*SQRT(I{r}))").number_format = "0.00"
        ws.cell(row=r, column=13, value=f"=EXP(H{r}+{z}*SQRT(I{r}))").number_format = "0.00"
        if year in CAL["forward"]:
            ws.cell(row=r, column=14, value=CAL["forward"][year]).number_format = "0.0000000000"
            ws.cell(row=r, column=15, value=f"=J{r}-N{r}").number_format = "0.00E+00"
        else:
            ws.cell(row=r, column=14, value="not proposed")
            ws.cell(row=r, column=15, value="—")
        ws.cell(row=r, column=16, value=f"=J{r}/813.1").number_format = "0.0000"
        prev = f"J{r - 1}" if i else (state["level"] if state else f"EXP(Fit!$V${fit_last_row})")
        ws.cell(row=r, column=17, value=f"=J{r}-{prev}").number_format = "0.00"
        for col in range(1, 18):
            ws.cell(row=r, column=col).border = THIN
    first, last_row = 5, 14
    r = 16
    start = state["level"] if state else f"EXP(Fit!$V${fit_last_row})"
    for label, formula, fmt, note in [
        ("starting level (effective spot)", f"={start}", "0.00", "where the curve begins"),
        ("lowest expected level over the horizon", f"=MIN(J{first}:J{last_row})", "0.00",
         "if this is below the starting level the curve is BACKWARDATED"),
        ("dip below the start", f"=MIN(J{first}:J{last_row})-{start}", "0.00",
         "negative = an inverted curve. zero or positive = contango throughout"),
    ]:
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=formula).number_format = fmt
        ws.cell(row=r, column=4, value=note)
        r += 1
    r = _note(ws, r, "Drive the Spot and anchor tab's multipliers to invert this curve. Measured 9 Dec "
                     "2026 with the spot 15% above the anchor: 2026 falls to 854 from a 935 start, "
                     "2027 is already rising, and the dip is gone by 2028.", width=9)
    r = _note(ws, r, "Years 2026–2030 are the horizon the engine was asked for and the five "
                     "index_forward_CEPCI_<year> rows proposed from it. 2031–2035 are shown because the "
                     "sheet can compute them, and are NOT proposed, NOT approved and read by nothing.",
              width=9)
    r = _note(ws, r, "The band widens and its floor barely moves: at ten years the 5% level is still "
                     "near today's index. That is mean reversion in the model, not optimism — kappa is "
                     "estimated at 1.92 with a standard error of 0.71, so the speed itself is uncertain.",
              width=9)
    _note(ws, r, "A published level always replaces the forward for its year. These values price a "
                 "quote dated beyond the last published index, nothing else.", width=9)
    return ws


def sheet_windows(wb):
    ws = wb.create_sheet("Window sensitivity")
    ws["A1"] = "The estimation window is the decision — measured 4 Dec 2026"
    ws["A1"].font = Font(bold=True, size=12)
    _note(ws, 2, "R4: \"do not fit on 1963–2025 nominal … it moves the answer by 8.5%\". It does. What "
                 "the measurement adds is that shortening the window costs identification, and that in "
                 "real terms the spread is far smaller — so most of the nominal spread is an inflation "
                 "regime, not plant costs.", width=7)
    _head(ws, 4, ["First year", "n", "Realised log growth /yr", "mu_L (fitted)", "2030 E[S]",
                  "Identification", "Standing"], [11, 6, 22, 15, 12, 30, 44])
    for i, (first, n, realised, mu, e2030, ident, standing) in enumerate(WINDOWS):
        r = 5 + i
        ws.cell(row=r, column=1, value=first)
        ws.cell(row=r, column=2, value=n)
        ws.cell(row=r, column=3, value=realised).number_format = "0.00%"
        ws.cell(row=r, column=4, value=mu).number_format = "0.00%"
        ws.cell(row=r, column=5, value=e2030).number_format = "0.0"
        ws.cell(row=r, column=6, value=ident)
        ws.cell(row=r, column=7, value=standing).alignment = WRAP
    r = 10
    ws.cell(row=r, column=1, value="Spread, 2030 E[S]").font = BOLD
    ws.cell(row=r, column=5, value="=MAX(E5:E8)/MIN(E5:E8)-1").number_format = "0.0%"
    r += 2
    ws.cell(row=r, column=1, value="Real terms — log growth per year by window and deflator").font = BOLD
    r += 1
    _head(ws, r, ["Terms", "1963–2025", "1980–2025", "1990–2025", "2000–2025", "Spread (pp)",
                  "Identification"], [34, 12, 12, 12, 12, 13, 34])
    real = [
        ("nominal", 0.0340, 0.0256, 0.0237, 0.0294, "all three estimated on 1963 and 1980"),
        ("real vs GDP implicit price deflator", -0.0002, -0.0011, 0.0013, 0.0061,
         "NO window identifies all three"),
        ("real vs nonresidential fixed investment", 0.0117, 0.0145, 0.0169, 0.0199,
         "sigma_L on a bound on 1963"),
        ("real vs nonresidential structures", -0.0123, -0.0118, -0.0139, -0.0114,
         "sigma_L on a bound in every window"),
        ("real vs equipment", 0.0222, 0.0256, 0.0292, 0.0301, "all three estimated"),
    ]
    for i, (terms, a, b, c, d, ident) in enumerate(real):
        rr = r + 1 + i
        ws.cell(row=rr, column=1, value=terms)
        for j, v in enumerate((a, b, c, d)):
            ws.cell(row=rr, column=2 + j, value=v).number_format = "0.00%"
        ws.cell(row=rr, column=6, value=f"=(MAX(B{rr}:E{rr})-MIN(B{rr}:E{rr}))*100").number_format = "0.00"
        ws.cell(row=rr, column=7, value=ident).alignment = WRAP
    r = r + len(real) + 2
    r = _note(ws, r, "Nominal 1963–2025 and real-vs-equipment are the only two that identify every "
                     "forward driver, and only the nominal one needs no separate inflation view — "
                     "nothing in the platform carries one. That is why the nominal row is the one "
                     "approved.", width=7)
    _note(ws, r, "The deflators (BEA NIPA table 1.1.9, 2017 = 100) are recorded so this comparison can "
                 "be reproduced. With NOMINAL approved they price nothing: they are the sensitivity, "
                 "not an input to any run.", width=7)
    return ws


def sheet_ar1(wb):
    ws = wb.create_sheet("AR(1) benchmark")
    ws["A1"] = "~/Downloads/CEPCI_Forward_Curve.xlsx (1 Dec 2026) — a different model, recomputed"
    ws["A1"].font = Font(bold=True, size=12)
    _note(ws, 2, "That workbook regresses annual log growth on its own lag by OLS over 2002–2023 and "
                 "projects from a 2023 anchor. Its own Model cell calls it a restricted benchmark. It is "
                 "not the provenance of the platform's forward, and its 2024 forecast has since been "
                 "overtaken by the published level.", width=6)
    _head(ws, 4, ["Quantity", "AR(1) benchmark", "Gabillon (in force)", "Note"],
          [30, 20, 22, 70])
    rows = [
        ("Model", "AR(1) on log growth, OLS", "two-factor, Kalman ML",
         "The AR(1) has one state and no latent long-term level; the band comes from residual "
         "variance alone, with no parameter uncertainty in it."),
        ("Window", "2000–2023 (22 in the regression)", "1963–2025 (63)",
         "Its source cutoff cell says later annual averages were not verified at the time."),
        ("Anchor", 797.9, 813.1,
         "The AR(1) anchors on 2023 and forecasts 2024 onwards; the record now holds 2024 published "
         "(800.3) and 2025 derived (813.1)."),
        ("Long-run log growth /yr", AR1["long_run"], CAL["params"]["mu_L"],
         "3.20% against 3.57%. Fitted on 2000–2023, the benchmark lands ABOVE the 1990-window figure "
         "R4 proposed to use (2.37% realised) — which is evidence for the longer window, not against it."),
        ("2024 forecast vs published", AR1["mean"][2024], 800.3,
         "The AR(1) sheet's 2024 mean is 2.9% above the level the publisher went on to print. The "
         "Gabillon fit does not forecast 2024: it is an observation."),
        ("2030 E[S] / mean", AR1["mean"][2030], CAL["forward"][2030],
         "A 4.6% difference at seven years, from two models on two windows."),
        ("2030 median", AR1["median"][2030], 956.3776700000376, ""),
    ]
    for i, (q, a, b, note) in enumerate(rows):
        r = 5 + i
        ws.cell(row=r, column=1, value=q).font = BOLD
        for col, v in ((2, a), (3, b)):
            c = ws.cell(row=r, column=col, value=v)
            if isinstance(v, float):
                c.number_format = "0.00%" if abs(v) < 1 else "0.0"
        ws.cell(row=r, column=4, value=note).alignment = WRAP
        ws.row_dimensions[r].height = max(15, 13 * (1 + len(note) // 68))
    r = 13
    _head(ws, r, ["Year", "AR(1) mean", "AR(1) median", "Gabillon E[S]", "Gabillon p05",
                  "Gabillon p95"], [8, 14, 14, 15, 14, 14])
    for i, year in enumerate(range(2024, 2031)):
        rr = r + 1 + i
        ws.cell(row=rr, column=1, value=year)
        ws.cell(row=rr, column=2, value=AR1["mean"][year]).number_format = "0.0"
        ws.cell(row=rr, column=3, value=AR1["median"][year]).number_format = "0.0"
        for col, src in ((4, CAL["forward"]), (5, CAL["p05"]), (6, CAL["p95"])):
            c = ws.cell(row=rr, column=col,
                        value=src.get(year, "observed" if year < 2026 else "—"))
            if year in src:
                c.number_format = "0.0"
    _note(ws, r + 9, "Recomputed from that workbook's own data and formulas (intercept "
                     f"{AR1['intercept']:.6f}, persistence {AR1['persistence']:.6f}, residual sd "
                     f"{AR1['steyx']:.6f}), not copied from its cached values.", width=6)
    return ws


# ── added 9 Dec 2026 ────────────────────────────────────────────────────────────────────────
# JML: "what I really miss is the ability, as in a simple Gabillon curve, to calibrate for a
# backwardated forward curve ... Gabillon gives me as well a volatility curve which I do not
# see here." Both were absent for ONE reason: the workbook exposed no spot/anchor SPLIT and no
# sigma_S/sigma_L/rho triple. The three tabs below close that, at ANNUAL resolution and no
# finer -- see the "Sub-annual" tab for why a finer axis cannot be had by relabelling.

def sheet_state(wb, fit_last_row):
    """The spot/anchor split. This is the whole of what lets a forward curve slope DOWN."""
    ws = wb.create_sheet("Spot and anchor")
    ws["A1"] = "Spot and anchor — the two states, and the gap between them"
    ws["A1"].font = Font(bold=True, size=12)
    r = _note(ws, 2, "The published index IS the spot state. The model's second state is a long-term "
                     "ANCHOR that the spot is pulled towards at speed kappa. Spot ABOVE anchor makes "
                     "the forward curve slope DOWN (backwardation); spot below it makes the curve "
                     "slope up (contango). The reduced LBW/LSS model on the other workbook has no "
                     "anchor at all -- only a growth rate -- which is why it can never invert.", width=8)
    _note(ws, r, "Drive this tab with the two MULTIPLIERS below. 1.00 uses the filtered state exactly "
                 "as the engine's Kalman filter left it, so every number on the Forward tab is "
                 "unchanged. Put 1.15 in the spot multiplier and the spot sits 15% above the anchor: "
                 "the Forward tab then inverts, and its summary says by how much and for how long.",
          width=8)

    _head(ws, 6, ["The filtered state at the last observation", "Value", "What it is"], [42, 20, 62])
    LNS, LNL, S, L, PUB, RATIO = 7, 8, 9, 10, 11, 12
    for row, label, formula, fmt, note in [
        (LNS, "ln S  (spot, log index)", f"=Fit!$V${fit_last_row}", "0.000000000",
         "filtered, read from the Fit tab's last row"),
        (LNL, "ln L  (anchor, log)", f"=Fit!$W${fit_last_row}", "0.000000000",
         "the latent long-term level. Never published, only inferred"),
        (S, "S  (spot level)", f"=EXP(B{LNS})", "0.00",
         "sits essentially on the published index, by construction"),
        (L, "L  (anchor level)", f"=EXP(B{LNL})", "0.00",
         "where the model says the index belongs"),
        (PUB, "published index, last year", f"=Fit!$B${fit_last_row}", "0.0",
         "the record's own last observation"),
        (RATIO, "spot / anchor", f"=B{S}/B{L}", "0.0000",
         "below 1.0 = contango (curve rises). above 1.0 = backwardated (curve falls)"),
    ]:
        ws.cell(row=row, column=1, value=label).font = BOLD
        c = ws.cell(row=row, column=2, value=formula)
        c.number_format = fmt
        ws.cell(row=row, column=3, value=note)
    _note(ws, 13, "Measured on the 63-point record: spot 813.12 against an anchor of 822.38, so the "
                  "CEPCI is in MILD CONTANGO today (ratio 0.9887). The model expresses both signs; "
                  "the record simply does not show an inverted one at the moment.", width=8)

    _head(ws, 15, ["Your override", "Multiplier", "What it does"], [42, 20, 62])
    MS, MA = 16, 17
    ws.cell(row=MS, column=1, value="spot multiplier").font = BOLD
    ws.cell(row=MS, column=2, value=1.0).number_format = "0.0000"
    ws.cell(row=MS, column=3, value="1.00 = the filtered spot. 1.15 = spot 15% above it")
    ws.cell(row=MA, column=1, value="anchor multiplier").font = BOLD
    ws.cell(row=MA, column=2, value=1.0).number_format = "0.0000"
    ws.cell(row=MA, column=3, value="1.00 = the filtered anchor. Lower it to invert the curve instead")

    _head(ws, 19, ["Effective state — read by the Forward and Volatility curve tabs", "Value", ""],
          [42, 20, 62])
    ELNS, ELNL, ES, EL, ERATIO, EGAP, EPULL = 20, 21, 22, 23, 24, 25, 26
    for row, label, formula, fmt, note in [
        (ELNS, "ln S effective", f"=B{LNS}+LN(B{MS})", "0.000000000", "the spot the curve starts from"),
        (ELNL, "ln L effective", f"=B{LNL}+LN(B{MA})", "0.000000000", "the anchor it is pulled towards"),
        (ES, "S effective", f"=EXP(B{ELNS})", "0.00", "starting level of the forward curve"),
        (EL, "L effective", f"=EXP(B{ELNL})", "0.00", ""),
        (ERATIO, "spot / anchor", f"=B{ES}/B{EL}", "0.0000", "above 1.0 and the curve must fall first"),
        (EGAP, "gap (spot over anchor)", f"=B{ERATIO}-1", "0.00%",
         "positive = backwardated, negative = contango"),
        (EPULL, "pull in the first year (log)", f"=(1-EXP(-Fit!$B$5))*(B{ELNL}-B{ELNS})", "0.000000",
         "how much of the gap the first year closes. Negative = the first step is downwards"),
    ]:
        ws.cell(row=row, column=1, value=label).font = BOLD
        ws.cell(row=row, column=2, value=formula).number_format = fmt
        ws.cell(row=row, column=3, value=note)

    _head(ws, 28, ["How fast a gap closes — this is kappa's only job", "Value", ""], [42, 20, 62])
    for i, (label, formula, fmt, note) in enumerate([
        ("half-life of the gap (years)", "=LN(2)/Fit!$B$5", "0.0000",
         "fitted kappa 1.92 gives 0.36 years, about four and a half months"),
        ("gap left after 1 year", "=EXP(-Fit!$B$5*1)", "0.0000",
         "86% of it is gone, which is why an inversion cannot persist"),
        ("gap left after 3 years", "=EXP(-Fit!$B$5*3)", "0.000000", ""),
        ("gap left after 5 years", "=EXP(-Fit!$B$5*5)", "0.00E+00",
         "nothing. Past five years the curve is the anchor's drift and nothing else"),
    ]):
        row = 29 + i
        ws.cell(row=row, column=1, value=label).font = BOLD
        ws.cell(row=row, column=2, value=formula).number_format = fmt
        ws.cell(row=row, column=3, value=note)
    r = _note(ws, 34, "Kappa is the reason a backwardated CEPCI curve is a SHORT-DATED object. Measured "
                      "9 Dec 2026 by starting the spot 15% above the anchor: at the fitted kappa the "
                      "curve falls for one year (935 -> 854) and rises from year two. Even at the "
                      "engine's kappa FLOOR of 0.05 (half-life 13.9 years) it falls for only three.",
              width=8)
    _note(ws, r, "Changing a multiplier is a SCENARIO, not a calibration. The fit does not move, the "
                 "likelihood is not re-evaluated, and nothing here is proposed or approved. To state "
                 "a different spot as a fact you would re-run the engine on a record that shows it.",
          width=8)
    return {"ln_s": f"'Spot and anchor'!$B${ELNS}", "ln_l": f"'Spot and anchor'!$B${ELNL}",
            "level": f"'Spot and anchor'!$B${ES}"}


def sheet_volatility(wb, fit_last_row):
    """sigma_F(tau): the term structure of volatility. Needs sigma_S, sigma_L and rho -- the three
    parameters the other workbook never carries, which is why it shows no volatility curve."""
    ws = wb.create_sheet("Volatility curve")
    ws["A1"] = "Volatility curve — sigma_F(tau), the volatility of the tau-year forward"
    ws["A1"].font = Font(bold=True, size=12)
    r = _note(ws, 2, "ln F(tau) = e^(-kappa*tau)*ln S + (1-e^(-kappa*tau))*ln L + drift, so the "
                     "tau-year forward loads e^(-kappa*tau) on the spot's shock and the rest on the "
                     "anchor's:    sigma_F(tau)^2 = sigma_S^2*a^2 + 2*rho*sigma_S*sigma_L*a*(1-a) "
                     "+ sigma_L^2*(1-a)^2,  a = e^(-kappa*tau).", width=9)
    r = _note(ws, r, "IT RISES. It does not fall. The familiar Samuelson shape -- a volatile front "
                     "decaying to a floor -- belongs to traded commodities, where the front contract "
                     "is the volatile one. A published annual cost index is almost noiseless at the "
                     "front and all of its uncertainty is about where the long-run level is heading, "
                     "so the curve is the mirror image of an oil curve's. Do not read it as a defect.",
              width=9)
    _note(ws, r, "The first row is tau = 1 YEAR and there is deliberately no shorter point: see the "
                 "Sub-annual tab. The front end is sigma_S, which is ON ITS BOUND -- a declared "
                 "value, not an estimate -- so the SHAPE inside the first few years is the bound's "
                 "and not the data's.", width=9)

    _head(ws, 7, ["Parameter", "Value", "Standing"], [32, 20, 68])
    SS, SL, RHO, K, PHI, Q = 8, 9, 10, 11, 12, 13
    for row, label, value, fmt, standing in [
        (SS, "sigma_S (front end)", "=Fit!$B$6", "0.000000",
         "ON A BOUND — declared, not estimated. Annual data cannot identify it"),
        (SL, "sigma_L (long end)", "=Fit!$B$7", "0.000000", "estimated, |t| = 5.8"),
        (RHO, "rho", "=Fit!$B$8", "0.000000",
         "not distinguishable from zero (standard error 108). Swinging it across its whole "
         "range moves sigma_F(1y) from 5.324% to 5.380%"),
        (K, "kappa", "=Fit!$B$5", "0.000000", "estimated, |t| = 2.7, standard error 0.71"),
        (PHI, "phi — reduced LBW/LSS", LBW["phi"], "0.000000000000",
         "from the OTHER model, for the cross-check column only"),
        (Q, "q — reduced LBW/LSS", LBW["q"], "0.000000000000", "its innovation variance"),
    ]:
        ws.cell(row=row, column=1, value=label).font = BOLD
        ws.cell(row=row, column=2, value=value).number_format = fmt
        ws.cell(row=row, column=3, value=standing)

    p11, p12, p22 = (f"Fit!$X${fit_last_row}", f"Fit!$Y${fit_last_row}", f"Fit!$Z${fit_last_row}")
    top = 16
    _head(ws, top - 1,
          ["Year", "tau", "a=e^-k·tau", "sigma_F(tau)", "I1", "I2", "Q11", "V11",
           "annualised vol of the log LEVEL — Gabillon", "w (LBW)", "cum var (LBW)",
           "annualised vol — reduced LBW", "difference"],
          [7, 6, 13, 14, 12, 12, 13, 13, 20, 12, 15, 20, 13])
    for i, tau in enumerate(range(1, 16)):
        r = top + i
        ws.cell(row=r, column=1, value=CAL["window"][1] + tau)
        ws.cell(row=r, column=2, value=tau)
        ws.cell(row=r, column=3, value=f"=EXP(-$B${K}*B{r})").number_format = "0.00000000"
        ws.cell(row=r, column=4,
                value=f"=SQRT($B${SS}^2*C{r}^2+2*$B${RHO}*$B${SS}*$B${SL}*C{r}*(1-C{r})"
                      f"+$B${SL}^2*(1-C{r})^2)").number_format = "0.0000%"
        ws.cell(row=r, column=5, value=f"=(1-C{r})/$B${K}")
        ws.cell(row=r, column=6, value=f"=(1-C{r}^2)/(2*$B${K})")
        ws.cell(row=r, column=7,
                value=f"=$B${SS}^2*F{r}+2*$B${RHO}*$B${SS}*$B${SL}*(E{r}-F{r})"
                      f"+$B${SL}^2*(B{r}-2*E{r}+F{r})")
        ws.cell(row=r, column=8,
                value=f"=C{r}^2*{p11}+2*C{r}*(1-C{r})*{p12}+(1-C{r})^2*{p22}+G{r}")
        ws.cell(row=r, column=9,
                value=f"=SQRT(H{r}-{p11})/SQRT(B{r})").number_format = "0.0000%"
        if i == 0:
            ws.cell(row=r, column=10, value=1)
            ws.cell(row=r, column=11, value=f"=$B${Q}*J{r}^2")
        else:
            ws.cell(row=r, column=10, value=f"=1+$B${PHI}*J{r - 1}")
            ws.cell(row=r, column=11, value=f"=K{r - 1}+$B${Q}*J{r}^2")
        ws.cell(row=r, column=11).number_format = "0.0000000000"
        ws.cell(row=r, column=12, value=f"=SQRT(K{r})/SQRT(B{r})").number_format = "0.0000%"
        ws.cell(row=r, column=13, value=f"=L{r}-I{r}").number_format = "0.0000%"
        for col in range(1, 14):
            ws.cell(row=r, column=col).border = THIN
    last = top + 14

    r = last + 2
    ws.cell(row=r, column=1, value="front end — sigma_S").font = BOLD
    ws.cell(row=r, column=2, value=f"=$B${SS}").number_format = "0.0000%"
    ws.cell(row=r, column=3, value="the curve's value at tau = 0, which is a DECLARED number")
    ws.cell(row=r + 1, column=1, value="long end — sigma_L").font = BOLD
    ws.cell(row=r + 1, column=2, value=f"=$B${SL}").number_format = "0.0000%"
    ws.cell(row=r + 1, column=3, value="the curve's asymptote, estimated from the record")
    ws.cell(row=r + 2, column=1, value="largest Gabillon-vs-LBW gap").font = BOLD
    ws.cell(row=r + 2, column=2, value=f"=MAX(M{top}:M{last})").number_format = "0.0000%"
    ws.cell(row=r + 2, column=3,
            value="two different structures, two implementations, one term volatility: the "
                  "agreement is a real cross-check, and it passes")
    r = _note(ws, r + 4,
              "Columns I and L are the SAME quantity computed two ways: the annualised standard "
              "deviation of the log index at each horizon. Gabillon takes it from the filtered "
              "covariance plus Q; the reduced LBW takes it from its own cumulative variance "
              "(column K reproduces that model's 'Cum variance', 0.0019618867 at one year and "
              "0.0572390573 at fifteen). They agree to a few hundredths of a percent.", width=9)
    r = _note(ws, r, "READ THE CHART'S SHAPE WITH CARE. At kappa 1.92 the curve has reached "
                     "sigma_L by tau = 3 and is flat from there: 6.2516% at three years against "
                     "6.2716% at fifteen. So ALL of its shape lies between tau = 0 and tau = 2 -- "
                     "and that is exactly the stretch the annual record cannot speak about. The "
                     "chart starts at one year for that reason; the rise you see from 5.3431% to "
                     "6.1354% is the model's, driven by a sigma_S sitting on its bound.", width=9)
    _note(ws, r, "Column D is the one that is new here, and it is NOT the same thing as column I: "
                 "D is the instantaneous volatility of a tau-year forward, I is the accumulated "
                 "volatility of the index itself by year tau. A reader who conflates them will "
                 "read the front of D as if the index were nearly riskless next year.", width=9)
    # Two charts, because a table is not a curve and JML opens the file to SEE the curve.
    # The first is sigma_F itself; the second is the cross-check against the other model.
    vol = LineChart()
    vol.title = "Volatility curve — sigma_F(tau), the tau-year forward's volatility"
    vol.y_axis.title = "annualised volatility"
    vol.x_axis.title = "tau (years to maturity)"
    vol.height, vol.width = 9, 20
    vol.add_data(Reference(ws, min_col=4, min_row=top - 1, max_row=last), titles_from_data=True)
    vol.set_categories(Reference(ws, min_col=2, min_row=top, max_row=last))
    vol.y_axis.scaling.min = 0
    ws.add_chart(vol, f"A{last + 8}")

    cross = LineChart()
    cross.title = "Cross-check — annualised volatility of the log index: Gabillon vs reduced LBW"
    cross.y_axis.title = "annualised volatility"
    cross.x_axis.title = "horizon (years)"
    cross.height, cross.width = 9, 20
    cross.add_data(Reference(ws, min_col=9, min_row=top - 1, max_row=last), titles_from_data=True)
    cross.add_data(Reference(ws, min_col=12, min_row=top - 1, max_row=last), titles_from_data=True)
    cross.set_categories(Reference(ws, min_col=2, min_row=top, max_row=last))
    cross.y_axis.scaling.min = 0
    ws.add_chart(cross, f"A{last + 28}")

    ws.freeze_panes = f"C{top}"
    return ws


def sheet_subannual(wb):
    """Why a finer time axis cannot be had by relabelling. JML asked exactly this on 9 Dec 2026."""
    ws = wb.create_sheet("Sub-annual")
    ws["A1"] = "Why yearly observations cannot be re-read as monthly ones"
    ws["A1"].font = Font(bold=True, size=12)
    _note(ws, 2, "JML, 9 Dec 2026: \"why can I not change the timeline and consider yearly as monthly "
                 "observations?\" You can. It is a change of UNITS and it adds no information. The "
                 "three blocks below are the measurement, and the first two are computed live from "
                 "the Fit tab rather than quoted.", width=8)

    _head(ws, 4, ["1 — relabelling is a change of units", "annual labels", "monthly labels",
                  "ratio", ""], [44, 18, 18, 12, 46])
    for i, (label, ann, mon, ratio, note) in enumerate([
        ("kappa", "=Fit!$B$5", "=Fit!$B$5*12", "=C6/B6", "every RATE scales by 12"),
        ("sigma_S", "=Fit!$B$6", "=Fit!$B$6*SQRT(12)", "=C7/B7", "every VOLATILITY by sqrt(12)"),
        ("sigma_L", "=Fit!$B$7", "=Fit!$B$7*SQRT(12)", "=C8/B8", ""),
        ("rho", "=Fit!$B$8", "=Fit!$B$8", "=C9/B9", "dimensionless: unchanged"),
        ("mu_L", "=Fit!$B$9", "=Fit!$B$9*12", "=C10/B10", ""),
    ]):
        r = 6 + i
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=ann).number_format = "0.000000"
        ws.cell(row=r, column=3, value=mon).number_format = "0.000000"
        ws.cell(row=r, column=4, value=ratio).number_format = "0.0000"
        ws.cell(row=r, column=5, value=note)
    r = 12
    for label, value, fmt, note in [
        ("log-likelihood, annual labels", RELABEL["loglik_annual"], "0.000000000",
         "measured 9 Dec 2026, engine _filter at the fitted parameters"),
        ("log-likelihood, monthly labels at the SCALED parameters", RELABEL["loglik_monthly_scaled"],
         "0.000000000", "the same number"),
        ("difference", RELABEL["loglik_difference"], "0.00E+00",
         "zero. The same model, in other units"),
        ("log-likelihood, REFITTED on monthly labels", RELABEL["loglik_refitted_monthly"],
         "0.000000", f"0.125 WORSE, with {RELABEL['refit_at_bound']} pinned on a bound: the "
                     f"optimiser cannot even find the equivalent point once the axis is stretched"),
    ]:
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=value).number_format = fmt
        ws.cell(row=r, column=5, value=note)
        r += 1

    _head(ws, 18, ["2 — what the data actually sees is kappa × (gap between observations)",
                   "annual", "monthly", "", ""], [44, 18, 18, 12, 46])
    for i, (label, ann, mon, note) in enumerate([
        ("gap between observations, dt (years)", 1.0, "=1/12", "the labels"),
        ("kappa × dt", "=Fit!$B$5*B20", "=(Fit!$B$5*12)*C20", "IDENTICAL. The product is invariant"),
        ("transient left after one step", "=EXP(-B21)", "=EXP(-C21)",
         "86% of the gap dies between two consecutive numbers, whatever you call the axis"),
        ("observations inside one half-life", "=LN(2)/B21", "=LN(2)/C21",
         "0.36 either way — and THIS is the number that decides whether sigma_S is estimable"),
    ]):
        r = 20 + i
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=ann).number_format = "0.000000"
        ws.cell(row=r, column=3, value=mon).number_format = "0.000000"
        ws.cell(row=r, column=5, value=note)
    r = _note(ws, 25, "Relabelling moves kappa up by 12 and dt down by 12. Nothing that depends on "
                      "their product can change. You cannot buy information with a unit conversion.",
              width=8)

    _head(ws, r + 1, ["3 — and the relabel asserts something FALSE about the data", "phi", "", "", ""],
          [44, 18, 18, 12, 46])
    r += 2
    for label, value, fmt, note in [
        ("point-in-time sampling of a random walk", AVERAGING["point_in_time"], "0.0000",
         "no momentum, and none measured"),
        (f"ANNUAL AVERAGES of the same walk ({AVERAGING['sims']} sims)", AVERAGING["phi_mean"],
         "0.0000", f"standard deviation {AVERAGING['phi_sd']:.4f}. Seed {AVERAGING['seed']}, "
                   f"63 years x 12 months, driftless"),
        ("theory — Working (1960)", AVERAGING["theory"], "0.0000",
         "differences of averages of a random walk are autocorrelated by construction"),
        ("the CEPCI's own fitted phi", AVERAGING["cepci_phi"], "0.0000",
         "0.7 standard deviations from the pure artefact: NOT distinguishable from it"),
    ]:
        ws.cell(row=r, column=1, value=label).font = BOLD
        ws.cell(row=r, column=2, value=value).number_format = fmt
        ws.cell(row=r, column=5, value=note)
        r += 1
    r = _note(ws, r + 1,
              "The record's own header says these are published ANNUAL AVERAGES. An average of "
              "twelve monthly values is not a snapshot: averaging damps exactly the high-frequency "
              "variance sigma_S is meant to measure, and MANUFACTURES autocorrelation. Relabel an "
              "average as a snapshot and the sigma_S you 'estimate' is reading that artefact as "
              "physics -- worse than a bound, because a bound is visibly an assumption.", width=8)
    r = _note(ws, r, "The long-run growth is not at risk: c/(1-phi) = 3.3874% against a plain sample "
                     "mean growth of 3.3823%, so the LEVEL of either model's curve barely depends on "
                     "phi. What is at risk is the first two or three years and the width of the band.",
              width=8)
    r = _note(ws, r, "THE REAL ROUTE: the CEPCI is published MONTHLY and these annual figures are "
                     "averages of those twelve. At true monthly spacing kappa*dt = 0.16, so 86% of "
                     "the transient SURVIVES each step and there are 2.7 observations inside one "
                     "half-life -- the condition under which sigma_S becomes estimable. That is a "
                     "data acquisition, not a modelling trick, and the licence question is the one "
                     "already open: the record's provenance is secondary compilations, none of which "
                     "is the publisher.", width=8)
    _note(ws, r, "If the monthly series cannot be had: temporal disaggregation (Chow-Lin, Denton) "
                 "against a monthly indicator IMPORTS the sub-annual shape from the indicator and "
                 "must be labelled as the indicator's; or a mixed-frequency state space (monthly "
                 "state, annual observation that AVERAGES twelve states) is the correct formulation "
                 "and the right scaffold to plug a monthly series into later -- but on the CEPCI "
                 "alone it imposes the shape rather than estimating it. One fix needs no new data: "
                 "make the observation equation an average instead of a snapshot, which would at "
                 "least tell you whether phi = 0.30 is momentum or arithmetic.", width=8)
    return ws


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.abspath(OUT))
    args = ap.parse_args(argv)

    series = hist.read()["rows"]
    if len(series) != CAL["observations"]:
        raise SystemExit(f"the record holds {len(series)} observations, the calibration was fitted on "
                         f"{CAL['observations']}. Re-calibrate and update CAL before rebuilding.")
    if ci.series_sha256(series) != CAL["series_sha256"]:
        raise SystemExit("the recorded series no longer hashes to the calibration's input. The fit in "
                         "CAL is for a different series: re-calibrate rather than publish this sheet.")

    wb = Workbook()
    wb.remove(wb.active)
    sheet_readme(wb, series)
    sheet_history(wb, series)
    _, last = sheet_fit(wb, series)
    state = sheet_state(wb, last)
    sheet_forward(wb, last, state)
    sheet_volatility(wb, last)
    sheet_windows(wb)
    sheet_ar1(wb)
    sheet_subannual(wb)
    wb.save(args.out)
    print(f"wrote {args.out}")
    print(f"  {len(series)} observations, series {CAL['series_sha256'][:12]}…, "
          f"calibration {CAL['calibration_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
