# How GEX calculates: the three engines

*24 Dec 2026. For the GEX programming team. No financial background assumed. Written from the code in `gex-platform-enhanced` and `gex_pf_engine` as of 21 Dec 2026.*

A project goes through three engines, in this order. Each one answers one question, and the next one uses the previous one's answer.

```
1. TEA engine                  What does one tonne cost to make?
        |  capital cost, operating cost per year
        v
2. Construction finance engine How much money is needed each quarter until the plant runs, and who pays it?
        |  total to fund, interest and fees before start-up
        v
3. Returns engine              Is it worth it for the project, the shareholders and the lenders?
```

## The words you need

| Word | Meaning |
|---|---|
| CAPEX / FCI | Money spent once to build the plant. FCI (fixed capital investment) is the CAPEX committed at FID. |
| OPEX | Money spent every year to run it. *Variable* OPEX moves with output (power, feedstock); *fixed* OPEX does not (staff, insurance). |
| FID | Final investment decision: the date the project commits to build. Lenders start lending from here. |
| COD | Commercial operation date: the plant starts selling. |
| Equity / debt | Shareholders' money / lenders' money. Lenders are repaid first; shareholders get what is left. |
| Tranche | One loan, with its own amount, interest rate, fees and length (tenor). |
| IDC | Interest during construction: interest owed on loans before the plant earns anything. |
| DSRA | Debt service reserve account: cash put aside at COD so lenders are paid in a bad month. |
| Discount rate | The yearly return money could earn elsewhere. Future cash is worth less than cash today by this rate. |
| NPV | Net present value: all future cash in and out, converted to today's value at the discount rate. Above zero: worth doing at that rate. |
| IRR | Internal rate of return: the discount rate at which NPV is exactly zero. |
| DSCR | Debt service coverage ratio: cash available in a year ÷ loan payments due that year. Lenders usually require 1.2 to 1.4. Below 1.0: the project cannot pay. |
| LLCR | Loan life coverage ratio: the same test over the whole loan life, in today's value. |
| LCOP | Levelised cost of product: the price per tonne at which the plant exactly recovers its building and running costs over its life. |
| Unlevered / levered | Without loans (the project alone) / with loans (what the shareholders get). |

---

## Engine 1: TEA (techno-economic assessment)

**Question it answers.** What does one tonne cost to make, before tax and before any loan?

**Where the code is.**
- `tea_engine/compute/openpytea_runner.py` runs the open-source library OpenPyTEA (pinned at 3.2.3 in `tea_engine/requirements.txt`). It is a separate service on port 8002.
- The backend calls it through `backend/app/api/v1/routes_tea.py`.

**What goes in.**
- The plant: either a standard equipment list for the fuel, or the project's own priced lines from a saved Cost Basis ("quote mode").
- Daily consumption and price of each input stream: electricity, water, CO₂, feedstock.
- Utilisation (capacity factor), plant life, discount rate.
- Currency, the USD-to-currency exchange rate, cost base year and the CEPCI cost index.

**What it does, step by step.**
1. **Prices each piece of equipment.** OpenPyTEA has cost formulas in US dollars for a reference year. GEX moves each cost to the project's cost year with the CEPCI index (a published index of plant construction prices), then converts it to the project currency at a dated rate. In quote mode it uses the project's own installed prices instead.
2. **Adds the rest of the build cost** (installation, outside-battery-limits, design and engineering, contingency) to get the fixed capital.
3. **Computes OPEX per year**: variable cost (consumption × price × utilisation) plus fixed cost.
4. **Computes the LCOP**: capital spread over the life at the discount rate, plus yearly OPEX, divided by yearly output. Sales of a by-product (oxygen) are revenue and are deducted per tonne.
5. **Optional runs**: sensitivity (each input at a low and a high value), Monte Carlo (thousands of random combinations), and the cost-index band.

**What comes out.** The LCOP, a cost breakdown, cost by year, and the list of defaults that applied (`defaults_used`). It also returns a result status (SCREENING, PROVISIONAL or IMPLAUSIBLE) and `cost_basis_hash`, a fingerprint of every input plus the engine version.

**Rules it enforces.**
- An unknown input field is refused, not ignored.
- Every default used is reported.
- A run is stored as unverified evidence. Only an independent engineer or CFO approval turns it into the base case, and nothing downstream may use an unapproved one.

**What it does not do.**
- No tax, no loans, no NPV or IRR. That is engine 3's job.
- If an input is not stated, a default applies, for example electricity EUR 60/MWh, utilisation 60 %, location Netherlands, discount rate 8 %. The default is reported, but the number is only a screening figure.

**Changes needed.**
- One: the online system must run the same OpenPyTEA version as the code. The online TEA reports reviewed in December ran 3.1.0; the code pins 3.2.3.
- The check that blocks an electrolyser quoted without its power consumption already exists (`test_an_electrolysis_quote_without_its_power_blocks`). That is exactly the error the example workbook made, and GEX already catches it.

---

## Engine 2: construction finance

**Question it answers.** Between the first spend and COD, how much money is needed each quarter, who pays it, and what does borrowing cost before the plant earns anything?

**Where the code is.** `gex_pf_engine/backend/pf_engine/core/construction_finance.py` (added 21 Dec 2026). The screen is under each financing case: "Calculate interest during construction and fees".

**What goes in.**
- The number of quarters, the FID quarter and the COD quarter.
- The uses: each cost item with its amount, start quarter and duration.
- The tranches: each loan's amount, rate, upfront fee and commitment fee.
- The grant total, the share equity pays first, construction inflation, the reserve and working-capital amounts, and the currency.

**What it does, each quarter.**
1. **Spreads each cost** evenly over its quarters and adds construction inflation as a separate line.
2. **Grants** pay their share of the quarter's cost.
3. **Equity** pays everything before FID. After FID it continues until its agreed share is in.
4. **Loans pay the rest**, each in proportion to its size, up to its limit. Anything the loans cannot cover is *sponsor shortfall*: extra equity, shown separately so it is never hidden.
5. **Interest and fees.** Interest and the commitment fee (charged on the part of a loan not yet drawn) are computed on the balance at the *start* of the quarter, so a quarter never depends on its own result: no circular calculation. Upfront fees are paid in the FID quarter. Interest is added to the amount to be funded (capitalised).
6. **In the quarter before COD**, equity pays the reserve (DSRA) and working capital.
7. **Check:** money in minus money out must be zero in every quarter.

**What comes out.** Uses, sources, interest, fees and the check, by quarter and by year, in the stated currency.

**Rules it enforces.**
- A blank is never zero: a missing loan rate is refused.
- Amounts are never converted between currencies.

**What it does not do** (from its own `LIMITATIONS` list).
- Loans are drawn in proportion, not against construction milestone certificates.
- One rate per loan: no step-ups, no hedging.
- Grants arrive with spend, not on their award dates.
- It does not size the reserve or working capital; the caller states them.

**Changes needed.** None for correctness. Drawing against certified milestones is a feature still to build. Note that engine 3 computes its own, simpler interest during construction. A published returns version shows both figures and their difference.

---

## Engine 3: returns

**Question it answers.** Over the plant's life:
- Is it worth building (project)?
- Is it worth investing in (shareholders)?
- Can it pay its lenders?

**Where the code is.**
- `gex_pf_engine/backend/pf_engine/core/returns.py`, version 1.3.0, function `compute_returns`.
- The calculation chain in `backend/app/core/calculation_chain.py` calls it and publishes versions.

**What goes in.**
- The capital and its schedule by construction year, plus development spend before FID.
- Year-1 revenue and OPEX, and their yearly growth.
- Operating years, ramp-up, and the variable share of OPEX.
- Debt amount, rate and tenor; grant; tax rate (**must be stated**); depreciation years.
- Yearly maintenance capital, residual value, the COD month, and the inputs to the cost of equity.

**What it does.**
1. **Lays out a timeline.** Year 0 is FID. Development spend comes before it, construction years after it, then N operating years from COD. If COD falls inside a year, the first and last operating years are part years.
2. **Each operating year** it computes:
   - EBITDA = revenue − OPEX;
   - depreciation (the build cost spread evenly over the stated years, used only to compute tax);
   - tax;
   - interest and loan repayment (a fixed yearly payment, the annuity).
3. **Builds two cash-flow lines** and never mixes them:
   - **project** (no loans): −build cost, then EBITDA − tax − maintenance;
   - **equity** (with loans): −shareholders' money, then the same minus interest and repayment.
4. **From those lines** it computes:
   - IRR and NPV for each;
   - payback (years until cumulative cash turns positive), ROI and ROE;
   - DSCR and LLCR each year;
   - the hurdle rates they are tested against.
5. **Runs standard downside cases**: COD 6 or 12 months late, OPEX +10 % or +20 %, and others.

**What comes out.** Every figure with its definition (`DEFINITIONS`) and its limits (`LIMITATIONS`). The result is published as a hashed version that points to its inputs.

**What it does not do** (from its own `LIMITATIONS` list).
- Yearly periods only.
- The loan is a plain fixed yearly payment from the first operating year: no grace period, no reserve, no fees, no sculpting.
- Interest during construction is paid by equity, not capitalised.
- **Losses are not carried forward.** A loss-making year pays no tax, and the next profitable year pays tax as if the loss never happened.
- **One tax rate for every year.**
- Maintenance is the same amount every year. There is no electrolyser stack replacement every 5–7 years.
- No working capital, no price indexation, no decommissioning cost.

**Changes needed, in order.**
1. **Carry losses forward.** This is a small change in the yearly loop. A bank will spot its absence at once, because German law allows losses to be carried forward.
2. **Tax rate by year.** Germany's corporate tax falls from 15 % to 10 % between 2028 and 2032. One rate cannot show that.
3. **Remove the 21 % defaults.** They are the US federal rate and sit in side routes only:
   - `routes_finance_model.py` (multi-currency CFADS);
   - the older `pf_engine/core/cfads.py` and `engine.py`.

   The main returns already require a stated rate. Make the side routes require one too.
4. **A replacement schedule**: an amount every N years, not a flat yearly amount.
5. **Grace period, reserve and fees in the debt**, or take them from engine 2. This is the largest of the five.

Every change to this engine is a model change: record it in `gex_pf_engine/backend/docs/MODEL_CHANGE_REGISTER.md`, and update `gex_pf_engine/backend/tests/test_returns_expectations.py`.
