#!/usr/bin/env python
"""Verify GEX_Gabillon_Curves.bas against the GEX engine, WITHOUT Excel.

    gex_pf_engine/micro_service/bin/python -I docs/reference/verify_gabillon_bas.py

Why this exists. The .bas beside it carries the Gabillon forward and volatility curves as
VBA, for a workbook that holds the reduced LBW model and cannot produce either. VBA cannot be
executed on the machine that wrote it, so "I believe the formulas are right" would have been
the only assurance. Instead this reads the .bas AS TEXT, pulls its constants and the bodies of
its arithmetic functions, mechanically translates the subset of VBA they use (Exp/Sqr/Log,
line continuations, one-line guards, the filter's For loop) to Python, runs it on the recorded
63-point CEPCI history, and compares every result with
pf_engine.pricing.gabillon.history. It checks the FILE, not the intention behind it.

Measured 9 Dec 2026: 24/24 checks agree to machine precision -- log-likelihood 1.9e-15,
the filtered state exactly, and all fifteen forward/p05/p95 figures at or below 1.2e-14.
It also checks that the constants GEX_SelfCheck hard-codes agree with what the module's own
code computes, so the self-check a person runs in Excel cannot fail on a transcription slip.

Negative-verified with six deliberate breaks to the .bas: the sign of the correlation term in
sigma_F, the wrong covariance in the Kalman update of P22, the sign of the log-likelihood
increment, a band switched from p05/p95 to P10/P90, the drift written as a plain mu*tau, and a
typo in a self-check constant. Five were caught as numeric mismatches. The P22 break was
caught by a LOUD CRASH instead -- it drives the predicted variance negative and the log
refuses, which is also what VBA would do (run-time error 5), not a quietly wrong number. The
constant typo at the last digit was a NO-OP: 1.3e-16 relative is inside the module's own
1e-10 tolerance, so a person's self-check would still pass, and correctly. At a material
magnitude (1.5e-03) it is caught.

NOT wired into a test suite, deliberately: the .bas is a document artefact rather than
platform code, and this needs the sibling engine repo's interpreter on sys.path, which no
platform test takes as a dependency. Run it by hand after any edit to the .bas.

This is a transliteration, not an emulator. It covers the arithmetic. It says nothing about
the macro that draws the sheet and the charts (GEX_BuildGabillonCurves), which only Excel can
exercise -- that is what GEX_SelfCheck and running the macro are for.
"""
import csv, io, math, re, sys
BAS = "/Users/jean-marie.lamay/GreenEarthX-Front-Jan26/files/gex-platform-enhanced/docs/reference/GEX_Gabillon_Curves.bas"
sys.path.insert(0, "/Users/jean-marie.lamay/GreenEarthX-Front-Jan26/files/gex_pf_engine/backend")
from pf_engine.pricing.gabillon import history as H

src = open(BAS).read()

# ---- join VBA line continuations, drop comments -------------------------------------------
joined, buf = [], ""
for ln in src.splitlines():
    s = ln.rstrip()
    if s.rstrip().endswith("_"):
        buf += s.rstrip()[:-1]
        continue
    joined.append(buf + s); buf = ""
def strip_comment(s):
    out, q = "", False
    for ch in s:
        if ch == '"': q = not q
        if ch == "'" and not q: break
        out += ch
    return out
body = [strip_comment(l) for l in joined]

CONSTS = {}
for l in body:
    m = re.match(r'\s*(?:Public|Private) Const (\w+)\s+As \w+ = (.+?)\s*$', l)
    if m:
        try: CONSTS[m.group(1)] = float(m.group(2))
        except ValueError: pass          # the String consts (sheet names) are not numbers
print("constants read from the file:", {k: v for k, v in CONSTS.items() if not k.startswith(("HIST","CALIB","OUT","TAU"))})

def vba_expr(e):
    e = e.replace("Exp(", "math.exp(").replace("Sqr(", "math.sqrt(")
    e = re.sub(r'\bLog\(', "math.log(", e)
    e = re.sub(r'\bAbs\(', "abs(", e)
    e = re.sub(r'\bCDbl\(', "float(", e)
    for k in CONSTS: e = re.sub(rf'\b{k}\b', f'C["{k}"]', e)
    e = re.sub(r'\byr\((i - 1)\)', 'yr[i-1]', e)
    e = re.sub(r'\byr\(i\)', 'yr[i]', e)
    e = re.sub(r'\by\((\d+)\)', lambda m: f'y[{m.group(1)}]', e)
    e = re.sub(r'\by\(i\)', 'y[i]', e)
    return e

def grab(fname):
    """The assignment lines of one Function, in order, as Python."""
    out, inside = [], False
    for l in body:
        if re.match(rf'\s*(?:Public|Private) Function {fname}\b', l): inside = True; continue
        if inside and re.match(r'\s*End Function', l): break
        if not inside: continue
        s = l.strip()
        if not s or s.startswith("Dim ") or s.startswith("If IsMissing"): continue
        if s.startswith("If ") and s.endswith("Then"): continue
        if s in ("End If", "Else"): continue
        if s.startswith("If ") and " Then " in s:               # one-line guard
            cond, act = s[3:].split(" Then ", 1)
            out.append(f'if {vba_expr(cond).replace("<", "<").replace(" = ", " == ")}: '
                       f'{vba_expr(act)}')
            continue
        if "=" in s and not s.startswith(("For ", "Next", "Select", "Case")):
            lhs, rhs = s.split("=", 1)
            lhs = lhs.strip()
            out.append(f'{"__ret" if lhs == fname else lhs} = {vba_expr(rhs.strip())}')
            continue
        if s.startswith("For ") or s.startswith("Next"): out.append("#" + s)
    return out

C = CONSTS
def run(fname, env):
    code = grab(fname)
    g = dict(env); g.update({"math": math, "C": C})
    for line in code:
        if line.startswith("#"): continue
        exec(line, g)
    return g["__ret"]

# ---- the pure-math functions, straight out of the file ------------------------------------
sigmaF_1 = run("GEX_SigmaF", dict(tau=1.0, kappa=C["GEX_KAPPA"], sigmaS=C["GEX_SIGMA_S"],
                                  sigmaL=C["GEX_SIGMA_L"], rho=C["GEX_RHO"]))
decay_1 = run("GEX_Decay", dict(tau=1.0, kappa=C["GEX_KAPPA"]))

# ---- the filter: init lines + loop body, taken from the file ------------------------------
def filter_from_file(years, values):
    init, loop, state = [], [], 0
    inside = False
    for l in body:
        if re.match(r'\s*Public Function GEX_GabillonFilter\b', l): inside = True; continue
        if inside and re.match(r'\s*End Function', l): break
        if not inside: continue
        s = l.strip()
        if s.startswith("R = MEASUREMENT_SD"): state = 1
        if state == 1 and not s.startswith("For i = 2"):
            if s and not s.startswith(("Dim","If","End","ReDim","'")) and "=" in s:
                init.append(s)
        if s.startswith("For i = 2 To n"): state = 2; continue
        if state == 2:
            if s.startswith("Next i"): state = 3; continue
            if s and "=" in s and not s.startswith(("Dim", "If", "End")):
                loop.append(s)
    g = {"math": math, "C": C, "y": [math.log(v) for v in values],
         "yr": [float(x) for x in years],
         # the function's own arguments, which the loop body refers to by name
         "kappa": C["GEX_KAPPA"], "sigmaS": C["GEX_SIGMA_S"], "sigmaL": C["GEX_SIGMA_L"],
         "rho": C["GEX_RHO"], "muL": C["GEX_MU_L"]}
    for s in init:
        for part in s.split(":"):
            if part.strip(): exec(vba_expr(part.strip()).replace("y[1]", "y[0]"), g)
    for i in range(1, len(values)):
        g["i"] = i
        for s in loop:
            for part in s.split(":"):
                if part.strip(): exec(vba_expr(part.strip()), g)
    return g, len(init), len(loop)

raw = open("/Users/jean-marie.lamay/GreenEarthX-Front-Jan26/files/gex-platform-enhanced/backend/data/reference/cepci_annual.csv").read()
rows = list(csv.DictReader(io.StringIO("\n".join(
    l for l in raw.splitlines() if l.strip() and not l.lstrip().startswith("#")))))
yrs = [int(r["year"]) for r in rows]; vals = [float(r["value"]) for r in rows]

g, ni, nl = filter_from_file(yrs, vals)
print(f"\nfilter reconstructed from the file: {ni} init statements, {nl} loop statements")
fit = H.calibrate(yrs, vals)
eng = H.p_forward(fit, 5)

print(f"\n{'check':34s} {'from the .bas file':>22s} {'engine':>22s} {'rel diff':>10s}")
def cmp(label, got, want, tol):
    d = abs(got - want) / (abs(want) if want else 1)
    print(f"{label:34s} {got:>22.12f} {want:>22.12f} {d:>10.2e}  {'OK' if d <= tol else 'MISMATCH'}")
    return d <= tol
ok = []
ok.append(cmp("log-likelihood", g["ll"], float(fit["loglik"]), 1e-10))
ok.append(cmp("ln S (filtered spot)", g["m1"], float(fit["state_mean"][0]), 1e-12))
ok.append(cmp("ln L (filtered anchor)", g["m2"], float(fit["state_mean"][1]), 1e-12))
ok.append(cmp("P11", g["P11"], float(fit["state_cov"][0,0]), 1e-10))
ok.append(cmp("P22", g["P22"], float(fit["state_cov"][1,1]), 1e-10))

for tau, row in enumerate(eng, 1):
    e = dict(tau=float(tau), lnS=g["m1"], lnL=g["m2"], kappa=C["GEX_KAPPA"],
             sigmaS=C["GEX_SIGMA_S"], sigmaL=C["GEX_SIGMA_L"], rho=C["GEX_RHO"],
             muL=C["GEX_MU_L"], P11=g["P11"], P12=g["P12"], P22=g["P22"], z=None)
    code = [l for l in grab("GEX_Fwd")]
    gg = dict(e); gg.update({"math": math, "C": C})
    for line in code:
        if line.startswith("#") or "IsMissing" in line: continue
        if "float(z)" in line:          # the percentile branch, run separately below
            continue
        exec(line, gg)
    ok.append(cmp(f"forward {row['year']} expected", gg["__ret"], row["expected"], 1e-12))
    for zz, key in ((-C["Z95"], "p05"), (C["Z95"], "p95")):
        gh = dict(e); gh["z"] = zz; gh.update({"math": math, "C": C})
        for line in code:
            if line.startswith("#") or "IsMissing" in line: continue
            if line.strip().startswith("__ret = math.exp(m + V / 2)"): continue
            exec(line, gh)
        ok.append(cmp(f"forward {row['year']} {key}", gh["__ret"], row[key], 1e-12))

print(f"\nsigma_F(1 yr) from the file: {sigmaF_1!r}")
print(f"e^(-kappa) from the file:    {decay_1!r}")
print(f"\nSELF-CHECK CONSTANTS the file hard-codes, against what the file itself computes:")
for name, got in (("E_SIGMA_F1", sigmaF_1), ("E_LOGLIK", g["ll"]),
                  ("E_LNS", g["m1"]), ("E_LNL", g["m2"])):
    m = re.search("Const " + name + chr(92) + "s+As Double = ([-" + chr(92) + "d.E+]+)", src)
    want = float(m.group(1))
    d = abs(got - want)/(abs(want) or 1)
    print(f"  {name:12s} declared {want!r:24s} computed {got!r:24s} diff {d:.2e}"
          f"  {'OK' if d < 1e-12 else 'MISMATCH'}")
    ok.append(d < 1e-12)
print(f"\n{'ALL CHECKS PASS' if all(ok) else '*** SOME CHECKS FAILED ***'}  ({sum(ok)}/{len(ok)})")
