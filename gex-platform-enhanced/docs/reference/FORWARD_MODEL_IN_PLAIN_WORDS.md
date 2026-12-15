# The cost-index forward, in plain words

*The model that actually prices a GEX cost run — Gabillon two-factor, fitted to the CEPCI record
— and, in §8, the three variables of the reduced model beside it.*

Measured 6 December 2026 against the 63-point CEPCI record in force
(`backend/data/reference/cepci_annual.csv`, series `cbf025bf616c…`, engine `pf_engine 1.0.0`).
Every number below was computed by running the model, not recalled.

> **This is the model in force.** §1–§7 describe the Gabillon two-factor model, which produced
> every calibration on record and every forward row, approved or proposed. §8 describes JML's
> three-parameter reduced model the same way: it lives in the engine, has no caller anywhere in
> the platform, and cannot currently even be recorded. `CEPCI_model_and_forward_explained.md`
> describes that reduced model and should not be read as describing the model in force. If the
> documents disagree about "the model", the code is here.
>
> **§4 was corrected on 6 December 2026** after an independent governance review. Its
> single-parameter sensitivities are kept — they explain what each variable is for — but they
> cannot bound the forecast error, and the profile-likelihood table that can is beside them.

---

## 1 · The problem, in one paragraph

A project takes its investment decision in 2028. Its cost basis is built from quotations and
catalogue prices given in 2024 and 2025. To say what the plant will cost at the decision date you
need the plant-cost index at that future date — and nobody publishes it. So it has to be
estimated, with a range honest enough that a lender can see what it is being asked to carry.

---

## 2 · The picture: a boat on a tide

Think of the published index as **a boat**, and of the cost level it belongs to as **the tide**.

- The **tide** is the real cost of building a plant — wages, steel, productivity, regulation,
  everything slow. It rises over the years. Nothing pulls it back down: when the tide comes up,
  it stays up. You cannot see the tide directly. You have never seen it.
- The **boat** is the published index. It sits roughly at the water line, but waves push it up and
  down around that line. A wave passes; the boat settles back.
- You take **one photograph of the boat per year**, and that is the entire data set.

The model's whole job is to look at that stack of photographs and decide, for the latest one, **how
much of where the boat is is tide and how much is wave** — because only the tide carries forward.
Five years out, every wave has passed. Only the tide is left.

That single distinction — permanent against temporary — is the model. Everything else is
bookkeeping.

### Your rope, and what it gets right

The rope tied to a distant tree is the right analogy for a different part of this, and it is worth
keeping, because it identifies the real weakness before the mathematics does.

You never see the tree. You shake your end and read what comes back, and the *shape* of the
returning wave tells you about the thing you cannot see. That is exactly what the fit does: the
hidden long-run level is inferred from the *pattern* by which the visible index returns towards
it. (Formally, a Kalman filter: a running best guess at where the tree is, updated by every
reading.)

And the analogy predicts the honest failure. **If you only listen once a year, you never hear the
returning wave.** The index's pull-back has a half-life of 4.3 months, so by the time the next
annual reading is taken the wave has already died to 15 % of itself. You cannot measure what you
cannot observe — which is precisely why two of the five parameters below come back unestimated.
The rope analogy gets to that conclusion faster than the algebra does.

---

## 3 · The model itself

Two quantities, written in logs because costs compound and must never go negative. `S` is the
published index, `L` is the hidden long-run level it belongs to.

```text
d lnL = ( mu_L − sigma_L²/2 ) dt  +  sigma_L dW_L        the tide: drifts up, never pulled back
d lnS = ( kappa (lnL − lnS) − sigma_S²/2 ) dt + sigma_S dW_S    the boat: pulled towards the tide
corr( dW_S , dW_L ) = rho
```

In words: **the long-run level wanders upwards with no anchor; the published index is tethered to
it and gets pulled back whenever it strays.** A shock to the tide is permanent. A shock to the boat
is temporary and decays at speed `kappa`.

The two lines are not symmetrical and that asymmetry is the content. The tide has no `kappa`
pulling it anywhere, which is what makes its shocks permanent. The index has one, which is what
makes its shocks temporary.

---

## 4 · The five parameters: what each is for

For each: what it means, why it has to be in the model, what the 63-year record actually said about
it, and — the test that matters — **what moves if it is wrong.** The counterfactuals are measured:
the parameter named is changed, everything else held, and the 2030 forward recomputed.

### `mu_L` = 3.567 % / yr  (± 0.80 pp, t = 4.4 — well estimated)

**What it is.** The average rate at which the tide rises. Where the forecast ends up once every
wave has passed.

**Why it must be there.** It is the only parameter that compounds. Without it there is no
escalation at all and a 2028 decision priced off a 2024 quote shows zero cost growth.

**What the record said.** Precisely estimated, and for a good reason: sixty-three years of
cumulative growth pin down an average rate very well even when they say little about anything else.
Realised growth over the window is 3.342 %/yr, against a fitted long-run 3.567 % — close, as it
should be.

**What moves if it is wrong.** Everything. Set it to zero and 2030 falls from **964.7 to 822.2** —
the forward collapses onto today's level. 17 % of the 2030 figure is this one number.

### `sigma_L` = 0.0627  (± 0.0108, t = 5.8 — well estimated)

**What it is.** The size of a permanent shock: how far the tide can move in a year and stay moved.

**Why it must be there.** It *is* the uncertainty. Permanent shocks accumulate, so the band widens
roughly with the square root of the horizon. Without it there is no range worth quoting, and
`funding.index_exposure` — which prices construction at the 95th percentile — would report an
exposure near zero.

**What moves if it is wrong.** The band and nothing else. Drop it to its floor and the 2030 range
collapses from **43.2 % of the central value to 8.7 %**, while the central value does not move
(965.2 against 964.7). This parameter sets the width; it does not set the level.

### `kappa` = 1.920 / yr  (± 0.713, t = 2.7 — estimated, imprecisely)

**What it is.** How hard the tether pulls — how fast a wave dies. At 1.920 the half-life is **4.3
months**: 15 % of a shock survives one year, 2 % survives two, 0.3 % survives three.

**Why it must be there — two reasons, and the second is the one people miss.**

1. It decides *how much of today's reading to believe*. A spike this year is mostly wave, so do not
   extrapolate it. This is also why the model's starting point is not the published number: the
   filter puts the hidden level at **822.4** against a published 813.1, i.e. it reads 2025 as
   sitting about 1.1 % *below* its own anchor, and the forward begins by closing that gap.
2. **It is the only channel through which the drift reaches the published index at all.** The
   growth `mu_L` lives in the hidden level, not in the index. The index only rises because it is
   being pulled towards something that is rising. Cut the tether — set `kappa` to its lower bound —
   and 2030 drops from **964.7 to 831.3**, barely above today, because the boat is no longer
   following the tide anywhere.

**What moves if it is wrong.** Both the level and the band, in opposite directions: a tighter
tether (`kappa` = 5) gives 976.1 and a 45.5 % band; a slack one gives 831.3 and a 6.2 % band. This
is the parameter whose imprecision (±0.71 on 1.92) matters most, and it is not propagated into the
band. See §7.

### `sigma_S` = 0.0020 — **on its floor. Not estimated.**

**What it is.** The size of a temporary shock: how big the waves are.

**Why it is in the model.** A published annual average is not the anchor level. There genuinely is
a transient component, and a model that denied it would be claiming the index is the long-run level
exactly.

**What the record said: nothing.** It sat on its lower bound with no standard error. This is not a
defect in the fit, it is the rope analogy made arithmetic — with one reading a year, and a wave that
decays to 15 % within that year, the data cannot tell a small wave from no wave.

**What moves if it is wrong — and this is the reassuring part.** Almost nothing. Set it *thirty
times larger*, as big as the permanent shock, and the 2030 band widens from 43.2 % to **43.6 %**
and the central value moves from 964.7 to 963.9. A four-month transient contributes essentially
nothing to a five-year forecast. **The parameter the data cannot see is the parameter the answer
does not need.** That is the right response to "only three of five parameters are identified".

### `rho` = −0.301  (standard error **108** — not distinguishable from zero at all)

**What it is.** Whether a wave and a tide movement tend to arrive together.

**Why it is in the model.** In a traded commodity they usually do — a supply disruption lifts both
the spot and the long-run level. Omitting it would be asserting independence.

**What the record said: nothing whatsoever.** A standard error of 108 on a quantity bounded in
[−1, 1] means the likelihood is flat in this direction. **Do not quote the −0.301.** It is where
the optimiser stopped, not a finding.

**What moves if it is wrong.** Nothing measurable. Swing it from −0.30 to +0.95 and 2030 moves from
964.7 to 964.7, the 95th percentile from 1187.1 to 1187.7 — six hundredths of one per cent. It is
inert because it can only act *through* `sigma_S`, which is itself at a floor.

### The five, ranked by what they actually do

| Parameter | Estimated? | 2030 central if wrong | 2030 band if wrong | Mechanical role |
| --- | --- | --- | --- | --- |
| `mu_L` 3.567 %/yr | yes, t = 4.4 | 822.2 at zero | unchanged | **sets the level** |
| `sigma_L` 0.0627 | yes, t = 5.8 | unchanged | 43.2 % → 8.7 % | **sets the band** |
| `kappa` 1.920 | yes, t = 2.7 | 831.3 … 976.1 | 6.2 % … 45.5 % | **the channel for both** |
| `sigma_S` 0.0020 | no — on floor | 963.9 at 30× | 43.2 % → 43.6 % | inert at this horizon |
| `rho` −0.301 | no — SE 108 | 964.7 | 43.2 % → 43.3 % | inert, do not quote |

Each row above changes **one** parameter and holds the other four where the fit left them. That
answers "what is this variable *for*", which is what this document is about, and it is the right
table for understanding the machine. It is the **wrong** table for asking how wrong the forecast
could be, and it must never be quoted for that purpose. See the correction below.

### Correction: the parameters are far less identified than those standard errors suggest

An independent governance review (6 Dec 2026) made the right objection: freezing four parameters
and moving the fifth cannot show a parameter does not matter, because on a **refit** the others
compensate. Measured — pin one parameter, re-maximise the likelihood over the other four, 63
points. The 95 % one-parameter profile threshold is Δ log L = −1.921:

| Pinned at | Δ log L | Inside 95 %? | What the refit does | 2030 central |
| --- | --- | --- | --- | --- |
| `sigma_S` 0.040 (20×) | −0.136 | **yes** | `kappa` 1.92 → **0.231**, `sigma_L` → 0.088, `rho` → −0.95 | **961.9** |
| `sigma_S` 0.060 (30×) | −5.756 | no | — | 949.7 |
| `rho` anywhere in ±0.90 | < 0.001 | yes | *nothing moves at all* | **964.7** |
| `kappa` 0.10 (19× slower) | −0.372 | **yes** | `mu_L` → 4.60 %, `sigma_L` → 0.140 | **968.6** |
| `kappa` 5.00 | −1.615 | yes | `sigma_L` → 0.051 | 966.7 |
| `mu_L` 0 % | −2.989 | **no — rejected** | `kappa` → 0.078, `sigma_L` → 0.203 | 875.4 |
| `mu_L` 1.35 % | −1.852 | just inside | `kappa` → 0.114 | 896.4 |
| `mu_L` 15 % (its bound) | −1.511 | yes | `kappa` → 0.09 | 992.4 |

Three things follow, and the first two are corrections to this document:

1. **The `kappa` row in the table above is misleading and I withdraw its reading.** "Slacken the
   tether and 2030 falls to 831.3" is true only if `mu_L` is held still. On a refit, a slower
   `kappa` is paid for by a larger `mu_L` and the forward moves by **+0.4 %**, not −14 %. `kappa`
   is barely identified at all — its whole range 0.1 to 5.0 sits inside the 95 % region, so the
   ±0.713 standard error flatters it. What survives is the *statement* in §4: the drift reaches
   the index only through the pull. What does not survive is the number.
2. **`sigma_S` really can be twenty times larger** and the data would not notice (Δ log L
   −0.136). The honest claim is not "σ_S is 0.002"; it is "σ_S is somewhere below about 0.05 and
   the forward does not care which".
3. **But the forward is identified even though the parameters are not.** Across every
   configuration the data admits, the 2030 central value stays in **896 … 992** — and most of
   that spread is `mu_L` alone. The parameters trade along a ridge that runs almost parallel to
   the answer's level set. *That* is the defence of this model, and it is a better one than the
   frozen-parameter table gave: not "the weak parameters are irrelevant", but "the quantity the
   data pins down is the one the forward needs".

**And it has a price, which is the review's real win.** The published band (770 … 1187 for 2030)
is conditional on the five parameters being exact. Widened over the parameter vectors the data
admits it becomes **661 … 1317**. So the band as published is too narrow, and the 95th percentile
that `funding.index_exposure` prices construction at is understated by **11 %**.

### The widening is now computed, not just noted

`history.parameter_envelope` (6 Dec 2026). For every parameter vector inside the 95 %
profile-likelihood region it computes that vector's own band, and reports the lowest 5th
percentile and the highest 95th percentile found. Opt-in on `POST /pf/index/forward`
(`parameter_envelope: true`, ~70 s), and the propose script now sends it, so a proposed
`index_forward_CEPCI_<year>` row carries the widened band as its `value_low` / `value_high` while
`value_base` stays the point estimate.

The envelope is recorded beside the fit that produced it (migration 140:
`index_calibration.band_basis` and `forward_envelope`), so "why is `value_high` 1317?" has an
answer on record rather than only in a note. A calibration may not claim a `PARAMETER_ENVELOPE`
band without the envelope stored; and the six calibrations already on record carry `band_basis`
NULL — they predate this, and stamping them `CONDITIONAL` would assert a choice nobody was
offered.

| Year | conditional band | parameter envelope | widening |
| --- | --- | --- | --- |
| 2026 | 778.2 … 899.2 | 767.8 … 916.9 | −1.4 % / +2.0 % |
| 2027 | 765.0 … 976.9 | 739.7 … 991.2 | −3.4 % / +1.5 % |
| 2028 | 762.2 … 1048.7 | 716.8 … 1085.1 | −6.3 % / +3.5 % |
| 2029 | 764.7 … 1118.1 | 689.4 … 1193.0 | −10.9 % / +6.7 % |
| 2030 | 770.5 … 1187.1 | **661.3 … 1317.1** | **−16.5 % / +11.0 %** |

The point estimate itself is uncertain over **894.5 … 992.4** at 2030, before any process noise.
The widening grows with the horizon, which is exactly why it matters: the money is committed years
before it is spent.

**Say three things whenever this band is shown.**

1. **It is not a 95 % interval.** A 95 % confidence region on the parameters combined with a 90 %
   predictive band is a conservative *envelope*, not one coherent confidence statement. The field
   is called `PARAMETER_ENVELOPE` and carries its own `caveat` for this reason.
2. **It is a floor, not a ceiling.** Only the single-parameter profile paths are explored, so the
   true extremum over the region could be wider still.
3. **On this series, both edges are produced by parameters at their DECLARED BOUNDS** — `kappa` on
   its 0.05 floor, `rho` at −0.95, `mu_L` at its 15 % ceiling, all three at once. At that corner
   `kappa` is so small that the index is barely coupled to the latent level and the model has
   stopped being a two-factor model in any useful sense. So the width is set by the bounds rather
   than by the data, the output says so in `edges_on_declared_bounds`, and **tightening those
   bounds would narrow this band — which is a judgement to record, never a quiet correction.**

**The reduced model is the cross-check that this is not a bounds artefact.** Its profile region is
two-sided and determined by the data, with no parameter on any bound: `alpha` 0.61 … 2.84,
`theta` 1.84 … 3.74 %. Its envelope for 2030 is **681.8 … 1264.0**, i.e. −13.1 % / +6.7 % — within
a few per cent of the two-factor figure on both sides. Two models with different geometry agree
that the honest band is roughly a sixth wider below and a tenth wider above. That is the finding;
the exact edges are the looser model's bounds.

### The bounds are now an approved value, not a constant in a source file

Finding 3 above changed what the bounds *are*. They were written as a guard against a degenerate
optimum, and the comment in `history.py` still says so. Once both edges of a band that prices
capital are produced by vectors resting on three of them at once, they are a **judgement about
how the model may behave**, and a judgement that moves a capital figure belongs on the record
beside the estimation window.

Since 6 December 2026 each endpoint is a reference row a named person approves:

```text
index_bound_GABILLON2F_KAPPA_min      0.05     index_bound_GABILLON2F_KAPPA_max      5.0
index_bound_GABILLON2F_SIGMA_S_min    0.002    index_bound_GABILLON2F_SIGMA_S_max    0.5
index_bound_GABILLON2F_SIGMA_L_min    0.002    index_bound_GABILLON2F_SIGMA_L_max    0.5
index_bound_GABILLON2F_RHO_min       −0.95     index_bound_GABILLON2F_RHO_max        0.95
index_bound_GABILLON2F_MU_L_min      −0.05     index_bound_GABILLON2F_MU_L_max       0.15
```

One row per **endpoint**, because a reference row's `value_base` has to be a number somebody
decided and the midpoint of an admissible interval is not one. The ten were proposed *unchanged*
(`scripts/propose_calibration_bounds_20261206.py`), with the honest provenance — "declared in the
engine since the module was written, no recorded source". Approving them does not certify that
they are right; it puts the status quo on the record so that **changing** it has a before and an
after. Tightening `MU_L_max` from 15 % would narrow the band and lower the capital exposure the
funding plan carries, which is precisely why it must not happen quietly.

Two deliberate differences from the window, which fails closed:

- **These fail OPEN, and loudly.** The engine has a working default, every calibration already on
  record was made under it, and the window-preview screen plus both propose scripts would have
  stopped answering the moment the rows existed. So a run still happens and *says which region
  produced it*: `index_calibration.bounds_basis` is `APPROVED` or `ENGINE_DEFAULT` (migration
  141), the engine reports `calibration.bounds_supplied_by_caller` as a plain fact about the call,
  and the platform refuses to record the two disagreeing.
- **A PARTIAL set is not used at all.** Three approved endpoints silently topped up with seven
  engine defaults would price a run in a region nobody chose — and let it be recorded as
  `APPROVED`.

The ten rows are `proposed` and awaiting a person on `/gex-console`. Until then every fit runs in
the engine's own declared region and records that it did.

---

## 5 · Three more numbers that are declared, not fitted

These are *statements*, and they belong in a document rather than in a regression.

- **`lambda_S = 0` — the market price of risk.** For a traded commodity you read the forward off
  market quotes, which include a risk premium. **Nobody trades the CEPCI.** There is no quote and
  no arbitrage, so there is no risk-neutral measure to extract. The forward is the plain real-world
  expectation `E[S_T]`. Fixing this at zero declares that GEX quotes an *expected cost*, not a
  tradeable price. It is the honest choice and it is the only available one.
- **`measurement_sd = 0.002` — a published level is itself a noisy read.** An annual average is not
  a point measurement of anything. Declaring 0.2 % of log noise stops the filter chasing each
  published number as if it were exact.
- **`prior_L_sd = 0.5` — how little we claim to know in 1963.** Deliberately diffuse: the model
  should not be told where the hidden level started.

These three are **not** in the registry alongside the bounds, and the distinction is worth
stating: a bound says how far a fitted parameter may go, so changing it changes the admissible
region and the band's width. Changing `lambda_S`, `measurement_sd` or `prior_L_sd` changes the
*model*, not its region. Each run carries them in `provenance.fixed`, where a reader can see
exactly what was declared.

---

## 6 · From the fit to the number on the screen

```text
expected = exp( m + v/2 )      median = exp( m )
p05 / p95 = exp( m ∓ 1.6448536 · √v )
```

where `m` and `v` are the filter's mean and variance for the log index at the target year, carried
forward with the exact (Van Loan) discretisation of the two equations above. The platform records
the **expected** value as the central figure.

Two things worth knowing about that line:

- **The mean exceeds the median** whenever there is any uncertainty, because the index is the
  exponential of something symmetric. 2030: 964.7 against 956.4. They are different quantities and
  a consumer should know which one it has.
- **The band is 5th/95th, z = 1.6449.** `funding.index_exposure` reads the high value as the
  capital a plan must still cover. A reference that tabulates an 80 % interval (z = 1.2816) must be
  re-expressed before it is recorded, or construction exposure is understated.

**Where the 2030 uncertainty comes from:** 96 % of it is shocks still to arrive, 4 % is present
ignorance about where the hidden level is today (±2.6 % on the anchor). The forward is dominated by
the future, not by measurement.

### The forward on the 63-point window

| Year | 5th | Expected | Median | 95th |
| --- | --- | --- | --- | --- |
| 2026 | 778.2 | 837.3 | 836.5 | 899.2 |
| 2027 | 765.0 | 866.9 | 864.5 | 976.9 |
| 2028 | 762.2 | 898.3 | 894.1 | 1048.7 |
| 2029 | 764.7 | 930.9 | 924.7 | 1118.1 |
| 2030 | 770.5 | 964.7 | 956.4 | 1187.1 |

Anchored on 813.1 for 2025. **These rows are `proposed`, not approved.** The forward in force is an
earlier fit whose 2030 central value is **914.8**.

**State the direction and the denominator.** 914.8 is 5.17 % *below* 964.7; but the quantity that
matters for exposure is the **increase on the figure in force**, which is 49.9 / 914.8 = **+5.45 %**.
That is the number to use when asking what adopting the proposed curve would add to a capital
requirement — and it is the one `funding.index_exposure` would feel. Quoting 5.2 % there understates
it. (Correction prompted by the governance review, 6 Dec 2026.)

Approval is blocked while four estimation windows stand approved for one index, which the platform
treats as a conflict and refuses to resolve on its own.

---

## 7 · What to say out loud when quoting a figure from this

- **The published band is conditional on the fit, and the widened one is now computed.**
  `parameter_envelope` gives **661 … 1317** for 2030 against the conditional **770 … 1187** —
  −16.5 % / +11.0 %. Since `funding.index_exposure` prices construction at the 95th percentile,
  the conditional band understates capital exposure by 11 %. Proposed rows now carry the widened
  band; the six `cepci_forward_*` rows **in force do not**, so anything priced from them today is
  still on the conditional figure. Both edges sit on declared bounds (§4) — report that with the
  number.
- **Say which admissible region the figure was produced in.** Every calibration now records it
  (`bounds_basis`: `APPROVED` or `ENGINE_DEFAULT`). While the ten `index_bound_GABILLON2F_*` rows
  are awaiting approval that reads `ENGINE_DEFAULT`, which means the band's width rests on five
  intervals nobody has yet approved. Not a defect in the figure — a fact that belongs beside it.
- **Do not read the §4 table as a forecast error bound.** It freezes four parameters and moves one,
  which answers what a variable is *for*. The refit column in §4's correction is what answers how
  wrong the number could be, and the two disagree sharply for `kappa`.
- **The forecasting gain over a naive rule is small, and measured.** On rolling one-step-ahead
  tests across 45 origins the model's RMSE on log growth is 0.0541, against **0.0510** for simply
  assuming each year's growth is an independent draw from the historical mean. The naive rule wins.
  **The model does not earn its place by predicting next year.** It earns it by producing a
  defensible band, a long-run anchor, and an audit trail from a published series to an approved
  number.
- **Two of the five parameters are not estimated from the data** — `sigma_S` on a floor, `rho`
  indistinguishable from zero. §4's correction shows `rho` is *completely* flat (pinning it
  anywhere in ±0.90 changes the likelihood by under 0.001 and moves nothing else), while `sigma_S`
  could honestly be twenty times larger. Both facts should travel together with the inertness;
  either one alone misleads.
- **`kappa` is weakly identified too, despite its standard error.** Its entire admissible range,
  0.1 to 5.0, sits inside the 95 % profile region. The ±0.713 Hessian standard error flatters it.
- **Annual data cannot see within-year movement.** This is not a fixable deficiency of the fit. It
  is the sampling rate.
- **2025 is derived, not published.** The publisher reported a 1.6 % change and printed no level;
  800.3 × 1.016 = 813.1. It is approved for use (4 December 2026) and it is the anchor of the entire
  forward. Confirm the provenance with the publisher before relying on it.
- **The window is a judgement, and it is the largest single lever.** Starting in 1963 against 1990
  against 2016 gives 2030 central values of 964.7, 922.7 and 1158.2. That is why the choice is a
  recorded, approved decision rather than a line of code.
- **It is a US index.** Six European component series are on record. Nothing blends them, and the
  composite weights would themselves be a judgement requiring approval.
- **No multistart record.** The search uses six fixed starting points. The optimum looks
  well-behaved; deterministic multistart with a recorded outcome is not implemented.

---

## 8 · The other model, the same way: three variables

JML's reduced model fits a different thing, and the picture changes with it. The two-factor model
watches the **boat and the tide**. The reduced model watches only **how fast the water rose last
year**, and asks how much of that rise is likely to persist into this year.

> **The picture.** A cyclist on a long climb. You cannot see the gradient of the road ahead; you
> can feel how hard you are working this year. Some of that effort is the mountain — the climb
> really does go up at a steady average — and some is a gust of wind that will be gone in months.
> The model says: today's effort is partly last year's effort carried over, partly the mountain,
> partly a new gust. Fit those three shares and the mountain's average gradient is what you
> extrapolate.

Where the two-factor model carries a *level* forward, this one carries a *growth rate* forward.
There is no latent state to infer and no filter: the growth rates are observed directly, so what
is being estimated is simply how fast a growth shock dies out and what it dies out *towards*.

```
dg = (H2 − alpha·g) dt + H1 dW
```

`g` is the annual log growth of the index. Three parameters, fitted on the same 63 CEPCI points.

### `alpha` = 1.199 / yr  (sandwich SE 0.529, t = 2.27)

**What it is.** How quickly an unusual year's growth is forgotten. `phi = exp(−alpha)` = **0.301**,
so about 30 % of this year's surprise growth carries into next year and the rest is gone. Half-life
**0.578 years**, 6.9 months.

**Why it must be there.** Without it the model is one of two useless extremes: either every growth
rate persists forever (a random walk in growth, which explodes) or none persists at all (growth is
white noise around a constant, which is the IID benchmark). `alpha` is the dial between them, and
the data puts it firmly in the interior — the profile rejects both `alpha` = 0.6 and `alpha` = 3.0.

**What moves if it is wrong.** On its own, a great deal: `alpha` = 0.1 sends 2030 to 1584. But that
is the frozen-parameter illusion again, because **`alpha` and `H2` only ever appear together as
their ratio** for the level. On a refit, pinning `alpha` anywhere from 1.0 to 2.0 moves `H2` in
lockstep and leaves 2030 at **962.7 … 966.4**. This is the model's one genuine confounding, and it
is an *honest* one, because the identified combination has a name of its own.

### `H2` = 0.0406  (sandwich SE 0.0188, t = 2.16) — and `theta = H2 / alpha`, the number that matters

**What it is.** `H2` is the pull *towards* something; `theta = H2 / alpha` is **what** it pulls
towards: **3.387 % / yr**, the long-run log growth. This is the reduced model's counterpart to the
two-factor model's `mu_L`, and the two agree closely — 3.387 % against 3.567 %, both against a
realised 3.342 % over the 63 years.

**Why it must be there.** It is the whole forecast. Everything else decides how fast the index gets
back to this rate and how wide the band is; `theta` decides where it is going.

**What moves if it is wrong.** `H2` = 0 (no drift at all) is **rejected** by the data, Δ log L
−5.232, and would put 2030 at 842.5. The 95 % profile admits `theta` from about **2.4 % to 3.7 %**,
which carries 2030 across **920 … 984**. So the honest statement is the same as for the other
model: *the long-run growth rate is pinned to roughly a percentage point, and that is the dominant
uncertainty in the central figure.*

**The one thing to insist on.** Quote `theta`, not `H2`. `H2` on its own is meaningless — it is
3.4 %/yr multiplied by whatever `alpha` happens to be. A screen showing `H2 = 0.0406` tells a
reader nothing; `long_run_log_growth = 3.387 %` tells them everything. The engine already derives
it (`derived.long_run_log_growth`); use that field.

### `H1` = 0.0719  (sandwich SE 0.0195, t = 3.69 — the best-estimated of the three)

**What it is.** The size of a new growth shock. It sets the one-step innovation standard deviation
to **4.43 %**, i.e. a typical year's growth comes in about 4.4 points away from where the model
expected it.

**Why it must be there.** It is the band, and nothing else is. With `H1` near zero the forward is a
line with a 0.6 % band — a forecast claiming near-certainty about plant costs five years out, which
would be a lie. It is also the only parameter the data sees sharply, because it is essentially the
residual standard deviation: the profile moves **−4.25** at `H1` = 0.05 and **−149** at `H1` = 0.02.
You cannot argue about this one.

**What moves if it is wrong.** Tripling it leaves the central path at 1032 but takes the band from
43 % to 128 %. Like `sigma_L` in the other model, it is a band parameter, not a level parameter.

### The three, ranked

| Parameter | Estimated? | Job | 95 % profile | Effect on 2030 central |
| --- | --- | --- | --- | --- |
| `theta = H2/alpha` 3.387 %/yr | yes (as a ratio) | **where it is going** | 2.4 … 3.7 % | **920 … 984** |
| `H1` 0.0719 | yes, t = 3.69, sharply | **the band** | tight | ~nil |
| `alpha` 1.199 | yes, t = 2.27 | how fast a shock dies | 0.62 … 2.95 | 963 … 966 |
| `H2` 0.0406 | only via `theta` | *do not quote alone* | — | — |

### What this comparison is and is not evidence of

- **The two models agree on the answer.** 2030 central **963.9** (reduced) against **964.7**
  (two-factor), bands 42.9 % and 43.2 %. Two different stochastic structures, two independent
  implementations, one number. That is a real check and it passed.
- **It is not evidence that either forecasts well.** Rolling-origin, 45 one-year-ahead origins,
  both refitted at each: RMSE 0.05149 (reduced) against 0.05412 (two-factor), paired t −1.57 —
  and **0.05103 for simply forecasting the historical mean growth**, which beats both. Neither
  model earns its keep on accuracy. What the band earns its keep on is stating the spread.
- **The reduced model is better *conditioned*, and that is its actual advantage.** All three of
  its parameters are distinguished from zero, its confounding is a single named ratio, and its
  profile has two-sided bounds. The two-factor fit leaves `sigma_S` on a floor, `rho` entirely
  flat, and `mu_L` running to its upper bound while the forward saturates. Parsimony is a
  governance property, not a forecasting one — but on an approval screen it is the one that lets a
  reader check the number.
- **Nothing in the platform calls it.** `pf_engine.pricing.cost_index_lbw`, `POST
  /pf/index/forward-lbw`. No caller in `backend/app` or `frontend/src`, and
  `index_calibration.one_per_input` cannot hold two models on one series at one horizon, so it
  cannot even be recorded. It prices nothing today.

---

## 9 · Reproducing any figure here

Series: `backend/data/reference/cepci_annual.csv`, 63 rows, read through `cost_index_observation`.
Model: `gex_pf_engine/backend/pf_engine/pricing/gabillon/history.py` — `calibrate`, then
`p_forward`. Recorded fits: `index_calibration` where `index_code = 'CEPCI'` (the basis row is the
1963–2025 nominal one; the others are marked `SENSITIVITY`). Forward rows: `reference_parameter`
where the key is `index_forward_CEPCI_<year>`. Counterfactuals in §4: change the named field of the
fitted `GabillonParams`, hold the filtered state, re-run `p_forward`. Profile likelihoods in §4's
correction and in §8: pin one parameter at the stated value and re-maximise over the rest
(`_filter` / `nll` with that coordinate's bounds collapsed), then compare `2 ΔlogL` with
`chi2(1)` at 95 % = 3.841, i.e. ΔlogL = −1.921. Reduced model:
`gex_pf_engine/backend/pf_engine/pricing/cost_index_lbw.py` — `calibrate`, then `forward`.

*Documentation only. No value is approved by appearing here; approval happens on the staff console
and is recorded against a named person.*
