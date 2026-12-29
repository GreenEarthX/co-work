# GEX master workbook: the steps and the logic

*21 Dec 2026, corrected 24 Dec 2026. The reference project is the **HamburgOne e-Methanol Plant** of HamburgOne.com (Hamburg, Germany). Figures marked HamburgOne are read from its GEX project record. Every other figure is illustrative. In the first version several were tuned so the example reached a set return; those were corrected on 23–24 Dec 2026 (section 5). What matters is the sequence of events and the financial logic.*

**File.** `docs/Workbook-integration-GEX-spreadsheet/GEX_Master_Inception_to_COD_Workbook.xlsx`: 13 sheets and 5,138 formulas, stored with their values so it shows numbers in a previewer. Excel recalculates when it opens it. The first version is kept in `docs/Workbook-integration-GEX-spreadsheet/_before_2026-12-24/`.

**Rebuild.** `backend/scripts/make_master_workbook_20261221.py` writes the corrected inputs since 24 Dec 2026: the `DERIVATIONS` list, and findings F-07 to F-22. A rebuild therefore reproduces this file, not the first version.

**Checks.**
- `backend/tests/test_master_workbook.py`: 21 tests; 20 pass, and 1 is skipped when the reference spreadsheets are absent.
- Two tests guard the corrections. `test_the_corrected_inputs_stay_corrected_and_give_the_independent_result` fails if a corrected input becomes a typed number again or the result moves. `test_no_cell_name_reads_as_a_cell_address` fails on a name such as `FX2022`, which Excel would refuse. Run against the first version of the script, three tests fail.
- All formulas were recalculated in LibreOffice and agree with the values GEX's own evaluator stores.
- An independent Python model (`wbmodel.py`, verification kit of 24 Dec) reproduces the key results in six test cases. The file has not been opened in Microsoft Excel.

## 1. What it is for

The workbook is one place that lists every event a green-fuel project needs between its first idea and COD. For each event it shows:
- which of the 12 GEX gates it belongs to;
- who acts and who may verify it;
- what cash it moves;
- whether the GEX software already does it.

It was built from the GEX gate registry and software. Several project spreadsheets were reviewed for structure only; their sheets are traced in `MASTER_WORKBOOK_SOURCE_TRACE.md` (archived in `files/_retired_docs_2026-12-29/`), and no figure, name or parameter from them is in the workbook.

## 2. The sheets

| Sheet | Holds |
|---|---|
| Inputs | One control panel; every value names its source. Rows 79–96 show how each corrected input is derived, with its source |
| Packages | Plant packages and owner team (uses), timing, and the share each capital source may fund |
| **Events** | 172 events: 94 gate items read from the running engine (rules 4.9.0) plus 78 further events a project needs. Phase, gate, owner, independent verifier, cash effect, target quarter, status, GEX coverage |
| Gates | The 12 gates: what each unlocks, who verifies, dependency, target quarter, progress that follows the Events statuses, and what GEX holds for HamburgOne at each gate |
| **Quarterly** | 24 quarters of pre-COD cash with gate markers |
| **Operations** | Calendar-year cash after COD, debt, tax, DSCR, LLCR, returns |
| **Statements** | Projected income statement, balance sheet and IAS 7 cash flow in IFRS format; every line carries its IFRS reference and an indicative PCG account. Two check rows: balance sheet (row 61) and cash against reserve (row 62) |
| **Accounting_Policies** | Fifteen treatments with the IFRS reference, where US GAAP differs, the indicative PCG account, and each departure or limitation |
| Metrics | Lender bridge metrics and bank tests, shown as Pass or Review |
| Funding_Sequence | Which capital becomes available at which phase and gate (no amounts) |
| **Coverage** | 81 capabilities, each checked against the GEX code |
| Findings | 22 findings: F-01 to F-06 in the GEX software, F-07 to F-22 in this workbook |

## 3. The steps (inception to COD)

Phases and their gates (the 12 gates are in the Gates sheet):

0. **Inception**: create the project, choose the pathway, state the currency and one discount rate, declare the plant boundary, open the evidence ledger.
1. **Development (G0 to G3)**:
   - site rights, power and utilities, certification pathway (RFNBO, origin, LCA), feedstock;
   - build the cost basis, run the TEA and have it reviewed by someone else;
   - package the plant by estimate class, file grants, screen development banks, sign a first offtake letter.
2. **Pre-FID structuring (G4 to G9)**:
   - binding offtake and its five tests, EPC priced, independent engineer sign-off, insurance, an audited financial model, permits;
   - build the financing case, reconcile sources and uses, publish returns, run downside cases, define covenants, size the reserve.
3. **Financial close (G10)**: conditions precedent met, equity committed, security perfected, first draw.
4. **Construction**: notice to proceed, milestones, certified drawdowns, interest capitalised each quarter.
5. **Commissioning and COD (G11)**: acceptance tests, reserve and working capital funded, custody period opened, first certified product and first delivery.
6. **Stabilisation**: ramp to nameplate, debt service after grace, covenant tests, twelve stable months, refinancing.

A gate is a waypoint earned by verified evidence, not a barrier. The Events status column is yours; "Verified" only means something when an independent reviewer confirmed it in GEX. The workbook never decides that.

## 4. The cash logic

**Uses by quarter.** Each package is spread evenly over its start quarter and duration. Construction inflation is a visible separate line. Owner-team cost is added.

**Sources, in this order each quarter.**
1. *Grants* arrive in proportion to spend.
2. *Equity* pays everything before FID. After FID it continues until the stated share of the need (net of grants) is in.
3. *Debt* is drawn in proportion to each lender's commitment, up to that commitment.
4. What the debt cannot cover is *sponsor shortfall*: equity, shown apart.
5. The reserve (DSRA) and working capital are paid by equity in the quarter before COD.

Equity is the balancing item, so the Check row (sources minus uses) is zero in every quarter by construction. A zero check therefore proves the arithmetic, not that the money is committed (F-22).

**Financing costs, with no circularity.**
- Interest and commitment fees use each tranche's *opening* balance, so a quarter never depends on its own result.
- Interest accrues from FID to COD and is capitalised: it is a use funded by the same sources.
- Upfront fees fall in the FID quarter on the commitment; commitment fees run on the undrawn part.

**After COD.**
- **Output** follows the ramp (year 1, year 2, then availability). Periods are calendar years; the COD quarter only selects the first year (F-12).
- **Production** depends on the stated tonnes per year, not on the electrolyser size (F-20).
- **Price and costs** escalate at one rate.
- **Fixed operating cost** is a share of the total installed cost, which includes financing costs (F-19).
- **Depreciation** is straight line over 15 years on the whole installed cost, land included (F-08).
- **Debt:** each tranche is interest-only through its grace period, then an annuity to its tenor.
- **Tax** is charged on EBITDA less interest less depreciation, with losses carried forward, at one rate for every year (F-18).
- **Ratios:** CFADS is EBITDA less tax. DSCR is CFADS over debt service. LLCR is the present value of CFADS over the loan life, at the blended debt rate, divided by the opening debt.
- **Distributions** stop when DSCR is below the minimum; the cash is held and paid out once the test is met again.
- **Returns:** equity and project IRR and NPV use the single stated rate.
- **Not modelled:** the reserve is never drawn or released, working capital is never recovered (F-07), and there is no stack replacement (F-10).

**Reconciliation.**
- The tax and loss carry-forward logic was checked against an independent reference cash-flow case and reproduces it.
- The GEX engine reproduces the quarterly funding arithmetic quarter by quarter (seven series across 24 quarters).
- On 24 Dec the independent model `wbmodel.py` reproduced the operating results in six cases, two of them with cash held and then released. The first version of that model omitted the release; it was found by an outside review and fixed.

## 5. The inputs: what was wrong and what changed (23–24 Dec 2026)

The first version stated its own weakness: the unit costs and the price were set so the example reached an equity IRR of about 8 % and a minimum DSCR of about 2.0. Checking it found worse:

| Input | First version | Corrected | Why |
|---|---|---|---|
| Variable cost | EUR 150/t | **EUR 811/t** | Electricity was missing. 0.18875 t of hydrogen per t of methanol × 57.0 kWh/kg × EUR 61.48/MWh (German wind PPA) = EUR 661/t |
| Electrolyser cost | EUR 580/kW ("set so the example closes") | **EUR 1,028/kW** | DOE reference installed cost, direct share only, converted from 2022 USD and indexed by CEPCI. A benchmark estimate, not a quote |
| Tax rate | 30 % | **27.00 %** | German corporate tax from 2032 plus solidarity surcharge plus Hamburg trade tax. The rate falls from 31.22 % in 2028 (KStG § 23) |
| Senior and DFI loan length | 12 and 15 years | **10 years** | They outlasted the 10-year sales contract. Typed values, not linked to the contract length |
| Price | EUR 875/t | **Unchanged** | Kept so the gap is visible. It was tuned and is not a market or contract price |

Each corrected input is a formula on Inputs rows 79–96, with its source. In the script these rows are the `DERIVATIONS` list; a name never looks like a cell address (`FX_2022`, not `FX2022`).

**Result.** At EUR 875/t the corrected case does not work:
- Minimum DSCR falls from 2.06 to −0.34.
- Levelised cost rises from EUR 1,000/t to EUR 1,976/t.
- From 2028 cash falls below the reserve, and from 2029 total cash is negative (F-15).

Break-even prices, from the independent model for this file only:

| Test | Price needed |
|---|---|
| Minimum DSCR 1.30 | about EUR 1,633/t |
| Project NPV zero at 9 % | about EUR 1,852/t |
| Equity IRR 11 % | about EUR 1,914/t |

None of this is a market view.

**Financial statements.**
- The Statements sheet turns the cash model into IFRS-format statements.
- **Plant:** construction cost plus capitalised borrowing costs (IAS 16, IAS 23).
- **Grants:** deferred and released over the plant's life (IAS 20).
- **Deferred tax:** an asset is recognised on the whole loss pool (IAS 12). In the corrected case that is not supportable, because future profit is not probable (F-17).
- **Reserve:** shown as restricted cash.
- **Departures** stated in the policy table: a single useful life instead of components, fees capitalised instead of amortised under IFRS 9, no impairment test, no decommissioning provision, and land depreciated (F-08).

**The statements are illustrative, not audited and not reviewed by an accountant, and the PCG accounts are indicative: have a qualified accountant confirm them before a bank sees them.** GEX itself produces no statements (Coverage FIN_STATEMENTS).

## 6. What the GEX software does about it

Of 81 capabilities a project spreadsheet relies on (status of 21 Dec): **38 built, 31 partial, 8 not built, 1 demo data, 2 by design, 1 planned.**

- **Built:** all 94 gate items, evidence review and reviewer appointment, the cost basis and TEA chain, financing case, returns, offtake, market, custody, RFNBO correlation, DFI criteria, capital eligibility.
- **Added on 21 Dec:** a quarterly construction-finance engine with a screen under each financing case ("Calculate interest during construction and fees").
  - It computes interest, upfront and commitment fees, equity-first funding and the reserve.
  - It saves the three calculated lines and the inputs behind them as a new draft; a draft must be promoted again.
  - Sources and Uses is the authority for what must be funded. The returns engine states its own interest as equity cash, and a published returns version shows both with their difference.
- **Not built:**
  - four lender bridge metrics: funding match, de-risking efficiency, revenue anchor score, technology exposure;
  - construction progress tracking;
  - refinancing mechanics;
  - importing this workbook as a whole.
- **Present but not what it looks like:**
  - operating KPIs return a fixed preset list;
  - debt sculpting exists, but no route calls it;
  - the milestone templates are demos;
  - the waypoint reform is a plan, not code.
- **The returns engine's own limits:**
  - no loss carry-forward;
  - one tax rate;
  - no grace period, reserve or fees in its debt;
  - flat maintenance, with no stack replacement.

  See `GEX_Engines_Explained.md`, engine 3.

## 7. Round trip and rights

The GEX template (`gex-cost-tea-1`) is generated by the software on request, not stored as a file. It is xlsx only: a CSV file is refused (`NOT_A_WORKBOOK`), and this workbook is refused as not a GEX template (`NOT_A_GEX_TEMPLATE`).

On Calculation Chain step 1 there are buttons to download a filled or blank workbook, upload one, preview every entry, and save each tab separately.

Rights are per tab:
- **Cost basis:** the owner's engineering functions, or an appointed delegate.
- **Financing:** the owner's CEO or CFO.
- **Offtake:** commercial, finance or executive.

**Tested 23 Dec.** A filled template opened and saved in LibreOffice reads back with the same values on all three tabs. A formula is accepted once a spreadsheet program has calculated it. An unmodified download read back shows no change. Microsoft Excel itself has not been tested.

**What is not kept.** The upload keeps the file's fingerprint and the keyed cells, not the file. The download carries no time stamp. The import log (time, user, hash) has no screen yet.

## 8. Known limits

- The workbook does not carry offtake-test tables, a document register or sensitivity cases; Coverage lists them as gaps.
- The quarterly engine draws debt in proportion to commitments, not against milestone certificates.
- The funding sequence carries no amounts, because no source for them exists.
- The plant cost is a benchmark estimate and is not the project record's. The workbook's levelised cost (EUR 1,976/t) and the HamburgOne record's effective cost (EUR 2,049/t) have not been reconciled.
- Findings F-07 to F-22 list the model's limits. They are disclosed, not repaired. A repair goes in the rebuild script, with a test, and changes the expected figures in `test_the_corrected_inputs_stay_corrected_and_give_the_independent_result`.
