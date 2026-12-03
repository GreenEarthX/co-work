"""The India demo world: organisations, users, projects and the pack's figures in GEX units.

Every figure here comes from the research pack (inputs/GEX_India_Demo/*.json) or from a decision JML made
on 27 Nov 2026, and says which. Nothing is tuned: the seed states these values with their sources and lets
the platform compute the rest.

JML's decisions (27 Nov 2026):
  - 5 MW is the AC ceiling of the hydrogen train at its system boundary.
  - Debt share 0.70 of total initial uses (the xlsx instruction), not the pack's 0.40.
  - (v4, 28-29 Nov) USD throughout, the pack's own currency: nothing is converted. One rate, 10 % nominal USD,
    stated by the producer's CFO as each project's evaluation basis (D1/D2). The 27 Nov EUR/USD 1.10 is retired.
  - The six organisations are TEST fixtures that bypass vetting (activated_by = MARKER).
  - GEX staff appoint the engineer and the certifier (here a TEST staff account, through the same route).
  - The producer LISTS the methanol; the buyers raise the RFQs.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACK = HERE / "inputs" / "GEX_India_Demo"
DOCS = HERE / "documents"
ENV_FILE = HERE / ".env.demo"

MARKER = "TEST_FIXTURE_INDIA_DEMO"
EMAIL_DOMAIN = "india-demo.test"          # RFC 2606 reserved: no real mailbox can receive anything
GEX_TENANT = "greenearthx"

CURRENCY = "USD"                           # v4 brief §0.1 (JML 28 Nov): the film is in USD; the pack is USD
RATE = 0.10                                # v4 brief §0.1: one 10 % nominal USD project rate
FX_SOURCE = "JML v4 brief 2026-11-28: USD throughout (the pack's currency); nothing converted"
BASIS = {"currency": CURRENCY, "rate": RATE, "rate_basis": "nominal",
         "source": "Research pack GEX_India_Demo (26 Nov 2026) discount_rate 10 % nominal USD, sponsor screening "
                   "hurdle assumption, not lender policy; one rate for TEA, NPV, IRR and the consolidated case (v4 brief)"}
DEBT_SHARE = 0.70                          # JML 27 Nov 2026 (pack: 0.40)
DEBT_SOURCE = "JML decision 2026-11-27: debt 70% of total initial uses (xlsx instruction); illustrative, uncommitted"


def usd(amount: float) -> float:
    """A pack amount as stated (USD), rounded to the cent. Nothing is converted."""
    return round(amount, 2)


def pack(name: str):
    return json.loads((PACK / name).read_text())


HEADLINE = pack("headline.json")
FIN = pack("financial_screening.json")
EQUIPMENT = pack("equipment_budget.json")
REGISTER = {r["key"]: r for r in pack("input_register.json")} if isinstance(pack("input_register.json"), list) \
    else {r["key"]: r for r in pack("input_register.json")["records"]}

# ── organisations (all fictional; the bank is an illustrative account) ─────────────────────────

NAMES = {
    "PRODUCER": "TEST — Kutch Coastal Renewables Demo Private Limited",
    "EPC": "TEST — Coastal EPC Demo",
    "IE": "TEST — Independent Engineer Demo",
    "CERT": "TEST — Certification Reviewer Demo",
    "BANK": "Macquarie (illustrative demo account) — Sydney",
    "BUYER": "TEST — Arabian Sea Methanol Buyer Demo",
    "BUYER_X1": "TEST — Konkan Specialty Chemicals Demo",
    "BUYER_X2": "TEST — North Sea Bunker Fuels Demo",
}


def _slug(name: str) -> str:
    """The platform's own company id for a name (project create derives the owner from it)."""
    from app.core.project_registry import company_slug
    return company_slug(name)


PRODUCER, EPC, IE, CERT, BANK, BUYER, BUYER_X1, BUYER_X2 = (_slug(NAMES[k]) for k in NAMES)

BANK_NOTICE = "Illustrative — not affiliated with or endorsed by Macquarie"

ORGS = {
    PRODUCER: (NAMES["PRODUCER"], "PRODUCER", "IN"),
    EPC: (NAMES["EPC"], "THIRD_PARTY", "IN"),
    IE: (NAMES["IE"], "THIRD_PARTY", "IN"),
    CERT: (NAMES["CERT"], "THIRD_PARTY", "IN"),
    BANK: (NAMES["BANK"], "THIRD_PARTY", "AU"),
    BUYER: (NAMES["BUYER"], "OFFTAKER", "IN"),
    BUYER_X1: (NAMES["BUYER_X1"], "OFFTAKER", "IN"),
    BUYER_X2: (NAMES["BUYER_X2"], "OFFTAKER", "NL"),
}
NOTICES = {BANK: BANK_NOTICE}
FIRMS = {
    IE: ("ENGINEERING", ["INDEPENDENT_ENGINEER"],
         "TEST engineering firm for the India demo: pre-construction technical review (synthetic; not a real firm)."),
    CERT: ("CERTIFICATION", ["CERTIFIER"],
           "TEST certification reviewer for the India demo: evidence assessment and readiness only; issues no "
           "certificate for future production (synthetic; not a real body)."),
}

# key -> (company, display name, business function, service type, platform admin)
USERS = {
    "producer_ceo": (PRODUCER, "Demo CEO", "EXECUTIVE", None, False),
    "producer_cfo": (PRODUCER, "Demo CFO", "FINANCE_TREASURY", None, False),
    "producer_commercial": (PRODUCER, "Demo Commercial Lead", "COMMERCIAL", None, False),
    "epc_engineer": (EPC, "Demo EPC Engineer", "ENGINEERING", "ENGINEER", False),
    "ie_engineer": (IE, "Demo Independent Engineer", "ENGINEERING", "ENGINEER", False),
    "cert_reviewer": (CERT, "Demo Certification Reviewer", "COMPLIANCE_LEGAL", "CERTIFIER", False),
    "bank_analyst": (BANK, "Demo Credit Analyst", "FINANCE_TREASURY", "BANK", False),
    "buyer_commercial": (BUYER, "Demo Methanol Buyer", "COMMERCIAL", None, False),
    "buyer_ceo": (BUYER, "Demo Buyer CEO", "EXECUTIVE", None, False),
    "x1_commercial": (BUYER_X1, "Demo Chemicals Buyer", "COMMERCIAL", None, False),
    "x2_commercial": (BUYER_X2, "Demo Bunker Buyer", "COMMERCIAL", None, False),
    "gex_staff": (GEX_TENANT, "TEST GEX demo staff", "EXECUTIVE", "PLATFORM", True),
}


def email(key: str) -> str:
    return f"{key.replace('_', '.')}@{EMAIL_DOMAIN}"


def user_id(key: str) -> str:
    return email(key).replace("@", "_").replace(".", "_").replace("-", "_")


# ── the two projects (one SPV; the methanol unit is a management subproject) ──────────────────

SITE = "Kandla / Deendayal Port area, Kutch, Gujarat (reference point 23.03 N, 70.22 E, not a land parcel)"
PARENT_NAME = "Kutch Solar Hydrogen Demo"
SUB_NAME = "Kutch e-Methanol Demo"
LAT, LNG = 23.03, 70.22

H2_T = HEADLINE["h2_t"]                          # 268.02 t/yr usable
H2_EXT_T = HEADLINE["external_h2_t"]             # 134.01
H2_INT_T = round(H2_T - H2_EXT_T, 4)             # 134.01, to methanol
MEOH_T = HEADLINE["methanol_t"]                  # 670.049
CO2_T = HEADLINE["co2_delivered_t"]              # 971.571
ELEC_MWH = HEADLINE["electrolyser_mwh"]          # 14,741.08
MEOH_MWH = round(MEOH_T * 4 / 3.6, 1)            # 744.5 MWh/yr, pack methanol_specific_electricity
H2_NAMEPLATE = round(5 * 8760 * 1000 / 55 / 1000, 2)    # 796.36 t/yr: 5 MW AC / 55 kWh/kg
MEOH_NAMEPLATE = round(0.15 * 8760, 1)                   # 1,314 t/yr
H2_CF = round(H2_T / H2_NAMEPLATE, 6)
MEOH_CF = round(MEOH_T / MEOH_NAMEPLATE, 6)

USD_INR = 92.4799                                # pack usd_inr (RBI/FBIL reference, 26 Nov 2026)
H2_PRICE_T = round(550 / USD_INR * 1000, 2)     # USD/t: INR 550/kg at the pack's INR/USD 92.4799 (an assumption)
MEOH_PRICE_T = 1200.0                            # USD/t uncontracted target
CO2_PRICE_T = 120.0                              # USD/t delivered, screening allowance
WATER_M3 = 2.0                                   # USD/m3
H2_FX_NOTE = ("INR 550/kg converted at INR/USD 92.4799 (pack usd_inr, RBI/FBIL reference 26 Nov 2026; future FX "
              "held flat) = USD 5.947/kg: a stated assumption, not a market rate")
AS_OF = "2026-11-26"
PACK_SRC = "Research pack GEX_India_Demo (26 Nov 2026)"
