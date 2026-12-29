# Model change register — pf_engine

A change to a calculation, or to an expected value in
`tests/validation/returns_expectations.json`, is recorded here before it ships: what
changed, why, the expected values before and after, and who approved it.

| Date | Model | Change | Expected values | Approved |
|---|---|---|---|---|
| 2026-11-17 | returns 1.3.0 | Added `valuation_boundary` (FULL_PROJECT / FROM_FID), `scenario`, debt metrics (DSCR per operating year, LLCR at COD), downside sensitivities, calculation provenance. LLCR status set to VALIDATED against the three independent cases. Existing figures unchanged (46 pre-existing tests pass unchanged). | Created: 3 cases × 15 metrics | Pending JML review |
| 2026-11-20 | Gabillon index forward (new) | Gabillon two-factor model fitted to a cost-index history; P-measure forward with a 90% band (`/pf/index/forward`). | Not covered by the expected values | Not recorded |
| 2026-11-26 | Gabillon curves | A calibration answers its caller only and never rewrites the seed; a calibration carries its real date. | Unchanged | Not recorded |
| 2026-11-27 | Returns: flow metrics (new) | NPV, IRR and payback of a flow series the caller holds (`/returns/flow-metrics`), including flows that start before FID. | Unchanged | Not recorded |
| 2026-11-29 | Returns | A stated currency (echoed, never converted) and the owner's evaluation rate for unlevered NPV and IRR comparison; cash profile added to each result. With neither sent, the result is as before. | Unchanged | Not recorded |
| 2026-12-24 | Construction finance (new) | Interest during construction, upfront and commitment fees by quarter (`/construction/finance`). | Not covered by the expected values | Not recorded |
| 2026-12-29 | Returns, cost-index models | Committed 29 Dec, built 4–9 Dec: unlevered returns at the top of the cost-index band; parameter envelope and caller-supplied bounds on the Gabillon fit; second growth model (`/pf/index/forward-lbw`); per-fuel Gabillon routes refused. | Unchanged | Not recorded |

The rows from 20 November to 29 December were entered on 29 December 2026 from the commit history, after the changes had shipped. "Not recorded" means this file holds no approval of the change as a model change; the reviewer of the model should confirm each one. "Unchanged" means `tests/validation/returns_expectations.json` was not edited.
