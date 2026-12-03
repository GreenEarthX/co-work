"""
Correct the TEST project's CO2 balance through the live platform (JML, 26 Nov 2026).
====================================================================================
proj_TEST_workbook_journey stated its CO2 capture at the unit's full rating (50,000 t/yr) while the
plant runs 60% of the year, so on-site supply covered the whole requirement (41,250 t/yr) and the
run still bought 45 t/day ("self-supplied in full" beside a purchase). Hydrogen was already stated
at the run time. This states CO2 the same way and buys only the shortfall:

    on site   50,000 t/yr x 0.6 = 30,000 t/yr ("capture unit rating 50,000 t/yr at 60% run time")
    bought    41,250 - 30,000 = 11,250 t/yr = 51.37 t/day over 365 x 0.6 days, at the registry price

As the CFO would: download the workbook filled from what GEX holds, change the CO2 row, preview,
save the Cost Basis tab (cost basis v2), run the TEA from v2 with the workbook's inputs. Nothing is
written to the database directly. Same credentials as the journey (JOURNEY_EMAIL, JOURNEY_PASSWORD).

    cd backend && ./venv/bin/python scripts/fix_journey_co2_balance_20261126.py [--execute]
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core import cost_workbook as cw                                     # noqa: E402
from scripts.workbook_journey_20261119 import (FEEDS, P, blob, chain, client,  # noqa: E402
                                               commit, preview, rows, table, wb_from)


def main(execute: bool) -> int:
    c = client()
    filled = c.get(f"/api/v1/cost-basis/{P}/workbook/template")
    filled.raise_for_status()
    wb = wb_from(filled.content)
    feeds = table(wb, "TEA inputs", "feedstocks.header", cw.FEED_COLUMNS)
    want = {f["stream"]: f for f in FEEDS}
    new = [{**f, **want.get(f["stream"], {})} for f in feeds]
    print("CO2 now:   ", next((f for f in feeds if f["stream"] == "co2"), None))
    print("CO2 stated:", next((f for f in new if f["stream"] == "co2"), None))
    rows(wb, "TEA inputs", "feedstocks.header", cw.FEED_COLUMNS, new)
    data = blob(wb)
    pv = preview(c, data)
    print("preview blocking:", {k: t["summary"]["blocking"] for k, t in pv["tabs"].items()})
    if not execute:
        print("DRY RUN — nothing saved. Add --execute.")
        return 0
    r = commit(c, data, pv["file_sha256"], "cost_basis")
    print("save cost basis:", r.status_code, (r.json().get("detail") if r.status_code >= 400 else ""))
    if r.status_code != 201:
        return 1
    cb = chain(c)["cost_bases"][-1]
    tea = c.post(f"/api/v1/cost-basis/{P}/{cb['version_id']}/tea", json={"stated_from_workbook": True})
    print("TEA run:", tea.status_code)
    if tea.status_code != 201:
        print(tea.json().get("detail"))
        return 1
    base = tea.json()["base_case"]
    bal = next((b for b in (base.get("tea_inputs") or {}).get("feedstock_balance") or [] if b.get("feedstock") == "co2"), {})
    print(f"cost basis v{cb['version_number']} · run {base['claim_id']} · LCOP {base['lcop']} · CO2 balance {bal}")
    return 0


if __name__ == "__main__":
    sys.exit(main("--execute" in sys.argv))
