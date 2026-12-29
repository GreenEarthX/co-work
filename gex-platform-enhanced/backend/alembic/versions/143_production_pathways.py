"""
143 — production pathways: the molecule x pathway catalogue of app.greenearthx.io (14 Dec 2026).
=================================================================================================
The online platform lists eight molecules (Hydrogen, Methane, Ammonia, Methanol, Ethanol, Kerosene,
Diesel, Gasoline) and, for each, its production pathways with feedstock origin, TRL range and cohort
(Hydrogen Plants, E-Fuel Plants, Bio-Fuels; no cohort = "Modeled, outside current cohorts").
Local development had no pathway registry: `production_pathway` was free text and
reference_catalog.PATHWAYS a third, unrelated vocabulary.

This table is the single source for pathways on PostgreSQL. Rows are transcribed from the online
screens of 14 Dec 2026 (46 rows). `catalog_fuel_id` links a pathway to one of the ten products of
fuel_catalog where one exists; NULL means the online pathway has no local product yet (bio-methane,
bio-methanol, ethanol, FAME / BtL / pyrolysis / HTL diesel, bio-gasoline). That gap is a product
decision, not a data error, and is left visible on purpose.

Kerosene list confirmed complete (JML, 14 Dec 2026). Decision of the same day: the product becomes the
molecule, and e- / bio- / fossil is read from the pathway (origin_class). catalog_fuel_id is the bridge
to the ten legacy products until the molecule migration retires them.
"""
import json
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "143"
down_revision: Union[str, None] = "142"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

H, E, B = "HYDROGEN_PLANTS", "E_FUEL_PLANTS", "BIO_FUELS"
SYN_CO2 = "Synthetic (H2) / Biogenic, Fossil, or Atmospheric (CO2)"
VIA_MEOH = "Synthetic or Biogenic (via Methanol)"

# (pathway_id, molecule, label, feedstock_origin, trl_min, trl_max, cohorts, catalog_fuel_id, origin_class)
# origin_class: SYNTHETIC (e-), BIOGENIC (bio-), FOSSIL, or MIXED. MIXED pathways (methanol-to-jet,
# methanol-to-gasoline, syngas fermentation) take their class from the project's declared feedstock,
# never from the pathway alone. The CO2 source of a SYNTHETIC pathway is likewise a project attribute.
ROWS = [
    ("H2_ELECTROLYSIS", "HYDROGEN", "Hydrogen via Electrolysis", "Synthetic", 8, 9, [H], "H2", "SYNTHETIC"),
    ("H2_SMR", "HYDROGEN", "Hydrogen via Steam Methane Reforming", "Fossil", 9, 9, [H], "H2", "FOSSIL"),
    ("H2_SMR_CCS", "HYDROGEN", "Hydrogen via Steam Methane Reforming & Carbon Capture", "Fossil", 8, 9, [H], "H2", "FOSSIL"),
    ("H2_ATR_CCS", "HYDROGEN", "Hydrogen via Autothermal Reforming & Carbon Capture", "Fossil", 7, 8, [H], "H2", "FOSSIL"),
    ("H2_METHANE_PYROLYSIS", "HYDROGEN", "Hydrogen via Methane Pyrolysis", "Fossil", 4, 6, [H], "H2", "FOSSIL"),
    ("H2_BIOMASS_GASIFICATION", "HYDROGEN", "Hydrogen via Biomass Gasification", "Biogenic", 6, 8, [H], "H2", "BIOGENIC"),
    ("H2_SCWG", "HYDROGEN", "Hydrogen via Supercritical Water Gasification", "Biogenic", 4, 6, [H], "H2", "BIOGENIC"),
    ("H2_DARK_FERMENTATION", "HYDROGEN", "Hydrogen via Dark Fermentation", "Biogenic", 3, 5, [H], "H2", "BIOGENIC"),
    ("H2_COAL_GASIFICATION", "HYDROGEN", "Hydrogen via Coal Gasification", "Fossil", 8, 9, [H], "H2", "FOSSIL"),

    ("CH4_ANAEROBIC_DIGESTION", "METHANE", "Methane via Anaerobic Digestion & Biogas Upgrading", "Biogenic", 8, 9, [B], None, "BIOGENIC"),
    ("CH4_CATALYTIC_METHANATION", "METHANE", "Methane via Catalytic Methanation", SYN_CO2, 6, 8, [E], "E_METHANE", "SYNTHETIC"),
    ("CH4_BIOLOGICAL_METHANATION", "METHANE", "Methane via Biological Methanation", "Synthetic (H2) / Biogenic or Atmospheric (CO2)", 5, 7, [E], "E_METHANE", "SYNTHETIC"),
    ("CH4_BIOMASS_GASIFICATION", "METHANE", "Methane via Biomass Gasification & Methanation", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("CH4_SCWG", "METHANE", "Methane via Supercritical Water Gasification", "Biogenic", 4, 6, [B], None, "BIOGENIC"),

    ("NH3_ELECTROLYSIS_HB", "AMMONIA", "Ammonia via Electrolysis & Haber-Bosch", "Synthetic (H2 from water) / Atmospheric (N2 from air)", 7, 8, [E], "E_NH3", "SYNTHETIC"),
    ("NH3_SMR_HB", "AMMONIA", "Ammonia via Steam Methane Reforming & Haber-Bosch", "Fossil (H2 from natural gas) / Atmospheric (N2 from air)", 7, 9, [], "NH3", "FOSSIL"),
    ("NH3_BIOMASS_HB", "AMMONIA", "Ammonia via Biomass Gasification & Haber-Bosch", "Biogenic (H2 from biomass) / Atmospheric (N2 from air)", 5, 7, [B], "NH3", "BIOGENIC"),

    ("MEOH_CO2_HYDROGENATION", "METHANOL", "Methanol via Carbon Dioxide Hydrogenation", SYN_CO2, 6, 8, [E], "E_METHANOL", "SYNTHETIC"),
    ("MEOH_BIOMASS_GASIFICATION", "METHANOL", "Methanol via Biomass Gasification", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("MEOH_BLACK_LIQUOR", "METHANOL", "Methanol via Black Liquor Gasification", "Biogenic", 5, 7, [B], None, "BIOGENIC"),
    ("MEOH_BIOGAS_SR", "METHANOL", "Methanol via Biogas Steam Reforming", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("MEOH_SMR", "METHANOL", "Methanol via Steam Methane Reforming", "Fossil", 9, 9, [], None, "FOSSIL"),

    ("ETOH_1G_SUGAR", "ETHANOL", "Ethanol via 1st Gen Sugar Fermentation", "Biogenic", 9, 9, [B], None, "BIOGENIC"),
    ("ETOH_1G_STARCH", "ETHANOL", "Ethanol via 1st Gen Starch Fermentation", "Biogenic", 9, 9, [B], None, "BIOGENIC"),
    ("ETOH_2G_LIGNOCELLULOSIC", "ETHANOL", "Ethanol via 2nd Gen Lignocellulosic Fermentation", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("ETOH_SYNGAS_FERMENTATION", "ETHANOL", "Ethanol via Syngas Fermentation", "Biogenic / Fossil (industrial off-gas)", 7, 8, [B], None, "MIXED"),

    ("KERO_BTL_FT", "KEROSENE", "Kerosene via Biomass to Liquid Fischer-Tropsch", "Biogenic", 6, 8, [B], "SAF", "BIOGENIC"),
    ("KERO_PTL_FT", "KEROSENE", "Kerosene via Power to Liquid Fischer-Tropsch", SYN_CO2, 5, 7, [E], "SAF", "SYNTHETIC"),
    ("KERO_HEFA", "KEROSENE", "Kerosene via HEFA", "Biogenic", 8, 9, [B], "SAF", "BIOGENIC"),
    ("KERO_CATALYTIC_HYDROTHERMOLYSIS", "KEROSENE", "Kerosene via Catalytic Hydrothermolysis", "Biogenic", 5, 7, [B], "SAF", "BIOGENIC"),
    ("KERO_ATJ", "KEROSENE", "Kerosene via Alcohol to Jet", "Biogenic", 6, 8, [B], "SAF", "BIOGENIC"),
    ("KERO_MTJ_PARAFFINIC", "KEROSENE", "Kerosene via Methanol to Jet Paraffinic", VIA_MEOH, 4, 6, [E, B], "SAF", "MIXED"),
    ("KERO_MTJ_CYCLOPARAFFINIC", "KEROSENE", "Kerosene via Methanol to Jet Cycloparaffinic", VIA_MEOH, 3, 5, [E, B], "SAF", "MIXED"),
    ("KERO_HFS", "KEROSENE", "Kerosene via Hydroprocessed Fermented Sugars", "Biogenic", 5, 7, [B], "SAF", "BIOGENIC"),
    ("KERO_PYROLYSIS", "KEROSENE", "Kerosene via Pyrolysis & Hydrotreatment", "Biogenic", 4, 6, [B], "SAF", "BIOGENIC"),
    ("KERO_HTL", "KEROSENE", "Kerosene via Hydrothermal Liquefaction & Hydrotreatment", "Biogenic", 4, 6, [B], "SAF", "BIOGENIC"),

    ("DIESEL_BTL_FT", "DIESEL", "Diesel via Biomass to Liquid Fischer-Tropsch", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("DIESEL_PTL_FT", "DIESEL", "Diesel via Power to Liquid Fischer-Tropsch", SYN_CO2, 5, 7, [E], None, "SYNTHETIC"),
    ("DIESEL_HEFA", "DIESEL", "Diesel via HEFA", "Biogenic", 8, 9, [B], "HVO", "BIOGENIC"),
    ("DIESEL_TRANSESTERIFICATION", "DIESEL", "Diesel via Transesterification", "Biogenic / Synthetic or Fossil (methanol)", 9, 9, [B], None, "BIOGENIC"),
    ("DIESEL_PYROLYSIS", "DIESEL", "Diesel via Pyrolysis & Hydrotreatment", "Biogenic", 4, 6, [B], None, "BIOGENIC"),
    ("DIESEL_HTL", "DIESEL", "Diesel via Hydrothermal Liquefaction & Hydrotreatment", "Biogenic", 4, 6, [B], None, "BIOGENIC"),

    ("GASOLINE_BTL_FT", "GASOLINE", "Gasoline via Biomass to Liquid Fischer-Tropsch", "Biogenic", 6, 8, [B], None, "BIOGENIC"),
    ("GASOLINE_PTL_FT", "GASOLINE", "Gasoline via Power to Liquid Fischer-Tropsch", SYN_CO2, 5, 7, [E], "E_GASOLINE", "SYNTHETIC"),
    ("GASOLINE_MTG", "GASOLINE", "Gasoline via Methanol to Gasoline", VIA_MEOH, 7, 9, [E, B], "E_GASOLINE", "MIXED"),
    ("GASOLINE_PYROLYSIS", "GASOLINE", "Gasoline via Pyrolysis & Hydrotreatment", "Biogenic", 4, 6, [B], None, "BIOGENIC"),
]

MOLECULE_ORDER = ["HYDROGEN", "METHANE", "AMMONIA", "METHANOL", "ETHANOL", "KEROSENE", "DIESEL", "GASOLINE"]


def upgrade() -> None:
    op.create_table(
        "production_pathways",
        sa.Column("pathway_id", sa.Text(), primary_key=True),
        sa.Column("molecule", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("feedstock_origin", sa.Text(), nullable=False),
        sa.Column("trl_min", sa.Integer(), nullable=False),
        sa.Column("trl_max", sa.Integer(), nullable=False),
        sa.Column("cohorts_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("catalog_fuel_id", sa.Text(), nullable=True),
        sa.Column("origin_class", sa.Text(), nullable=False),
        sa.Column("molecule_order", sa.Integer(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.CheckConstraint("trl_min BETWEEN 1 AND 9 AND trl_max BETWEEN trl_min AND 9", name="ck_pp_trl"),
        sa.CheckConstraint("origin_class IN ('SYNTHETIC', 'BIOGENIC', 'FOSSIL', 'MIXED')", name="ck_pp_origin"),
    )
    op.create_index("idx_pp_molecule", "production_pathways", ["molecule"])
    op.create_index("idx_pp_fuel", "production_pathways", ["catalog_fuel_id"])

    conn = op.get_bind()
    conn.execute(sa.text("ALTER TABLE production_pathways ENABLE ROW LEVEL SECURITY"))
    conn.execute(sa.text("ALTER TABLE production_pathways FORCE ROW LEVEL SECURITY"))
    conn.execute(sa.text(
        "CREATE POLICY production_pathways_reference_data ON production_pathways FOR SELECT USING (true)"))
    conn.execute(sa.text("""
        CREATE POLICY production_pathways_admin_writes ON production_pathways
        FOR ALL USING (current_setting('app.current_company_id', true) = 'PLATFORM_ADMIN')"""))
    conn.execute(sa.text("GRANT SELECT, INSERT, UPDATE, DELETE ON production_pathways TO gex_app"))

    conn.execute(sa.text("SELECT set_config('app.current_company_id', 'PLATFORM_ADMIN', true)"))
    for i, (pid, mol, label, origin, lo, hi, cohorts, fuel, oclass) in enumerate(ROWS, start=1):
        conn.execute(sa.text("""
            INSERT INTO production_pathways
              (pathway_id, molecule, label, feedstock_origin, trl_min, trl_max, cohorts_json,
               catalog_fuel_id, origin_class, molecule_order, sort_order, source)
            VALUES (:pid, :mol, :label, :origin, :lo, :hi, :cohorts, :fuel, :oclass, :mo, :i,
                    'app.greenearthx.io pathway catalogue, transcribed 2026-12-14')"""),
            {"pid": pid, "mol": mol, "label": label, "origin": origin, "lo": lo, "hi": hi,
             "cohorts": json.dumps(cohorts), "fuel": fuel, "oclass": oclass,
             "mo": MOLECULE_ORDER.index(mol) + 1, "i": i})

    # Added after the rows, NOT VALID: on an empty database fuel_catalog is filled by the
    # cutover copiers after Alembic, so the rows must keep their links. NOT VALID still
    # checks every later write. Validate now where the fuels are already there.
    conn.execute(sa.text(
        "ALTER TABLE production_pathways ADD CONSTRAINT fk_pp_fuel "
        "FOREIGN KEY (catalog_fuel_id) REFERENCES fuel_catalog (fuel_id) NOT VALID"))
    missing = conn.execute(sa.text(
        "SELECT count(*) FROM production_pathways p WHERE p.catalog_fuel_id IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM fuel_catalog f WHERE f.fuel_id = p.catalog_fuel_id)")).scalar()
    if not missing:
        conn.execute(sa.text("ALTER TABLE production_pathways VALIDATE CONSTRAINT fk_pp_fuel"))


def downgrade() -> None:
    op.drop_table("production_pathways")
