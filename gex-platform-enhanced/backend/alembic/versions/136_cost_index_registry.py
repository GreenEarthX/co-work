"""A cost index is a record, not a hardcoded series (R2, 3 Dec 2026).

Revision ID: 136
Revises: 135
Create Date: 2026-12-03

Before this, the only cost index GEX held was the CEPCI, and it lived in two places that were
neither reviewable nor extensible: openpytea's shipped `data/cepci_values.csv`, patched in memory
at import by `tea_engine/cepci_extension.py`, and a closed set of year-shaped registry keys
`cepci_forward_2025..2030`. A European index -- the Preisindex Chemieanlagen Deutschland (PCD,
formerly the ProcessNet Chemieanlagenindex), or a Eurostat producer-price or construction-cost
series -- could not be added at all: there was nowhere to put it and no way for a cost-basis line
to name which index it escalates by.

  · cost_index              one row per index: its code, publisher, LICENCE, basis, region,
                            frequency and currency. GEX staff register one (PLATFORM_ADMIN) and a
                            person approves it; every signed-in tenant reads them, because a
                            figure's index is part of the figure. `licence` is NOT NULL on purpose:
                            Eurostat and the DECHEMA/ProcessNet series do not carry the same
                            redistribution terms, and GEX must not learn that after publishing.

  · cost_index_observation  one row per period per index. APPEND-ONLY: a correction is a new row
                            with `revision_of` pointing at the one it supersedes, so a figure that
                            was computed on a since-revised value can still be explained. `kind`
                            is PUBLISHED or DERIVED -- a level computed from a published rate of
                            change is DERIVED and is never reported as published. That distinction
                            is the reason this table exists rather than another CSV: openpytea's
                            in-memory frame has no room for it, so a derived value injected there
                            was served as PUBLISHED.

Two triggers, because the rule belongs in the database: a period must match its index's declared
frequency, and a revision must target the same index and period.

This migration creates the tables and registers the CEPCI itself. The observations are loaded by
`scripts/load_cost_index_observations_20261203.py` from `data/reference/cepci_annual.csv` --
**re-run it after an Alembic rebuild** (a dump restore already carries the rows).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "136"
down_revision: Union[str, None] = "135"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
IX, OBS = "cost_index", "cost_index_observation"
FREQ = ("ANNUAL", "QUARTERLY", "MONTHLY")
KINDS = ("PUBLISHED", "DERIVED")
STATES = ("proposed", "approved", "retired")


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def _assert_grants(table: str, expected: set[str]) -> None:
    held = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                             f"WHERE grantee = 'gex_app' AND table_name = '{table}'")}
    if held != expected:
        raise RuntimeError(f"gex_app must hold exactly {sorted(expected)} on {table}; holds {sorted(held)}")


def upgrade() -> None:
    freq = ", ".join(f"'{f}'" for f in FREQ)
    kinds = ", ".join(f"'{k}'" for k in KINDS)
    states = ", ".join(f"'{s}'" for s in STATES)

    _q(f"""
        CREATE TABLE {IX} (
            index_code   TEXT PRIMARY KEY CHECK (index_code ~ '^[A-Z][A-Z0-9_]{{1,39}}$'),
            label        TEXT NOT NULL CHECK (length(trim(label)) > 0),
            publisher    TEXT NOT NULL CHECK (length(trim(publisher)) > 0),
            licence      TEXT NOT NULL CHECK (length(trim(licence)) > 0),
            basis        TEXT NOT NULL CHECK (length(trim(basis)) > 0),
            region       TEXT NOT NULL CHECK (region ~ '^([A-Z]{{2}}|EU|ROW|ANY)$'),
            frequency    TEXT NOT NULL CHECK (frequency IN ({freq})),
            currency     TEXT CHECK (currency IS NULL OR currency ~ '^[A-Z]{{3}}$'),
            source_url   TEXT,
            note         TEXT,
            state        TEXT NOT NULL DEFAULT 'proposed' CHECK (state IN ({states})),
            proposed_by  TEXT NOT NULL,
            proposed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
            approved_by  TEXT,
            approved_at  TIMESTAMPTZ,
            CONSTRAINT {IX}_approved_names_a_person
                CHECK ((state <> 'approved') OR (approved_by IS NOT NULL AND approved_at IS NOT NULL))
        )""")

    _q(f"""
        CREATE TABLE {OBS} (
            obs_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            index_code    TEXT NOT NULL REFERENCES {IX}(index_code),
            period        TEXT NOT NULL CHECK (period ~ '^[0-9]{{4}}(-Q[1-4]|-(0[1-9]|1[0-2]))?$'),
            value         NUMERIC NOT NULL CHECK (value > 0),
            kind          TEXT NOT NULL CHECK (kind IN ({kinds})),
            source        TEXT NOT NULL CHECK (length(trim(source)) > 0),
            published_at  DATE,
            revision_of   UUID REFERENCES {OBS}(obs_id),
            note          TEXT,
            recorded_by   TEXT NOT NULL,
            recorded_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT {OBS}_derived_says_how CHECK (kind <> 'DERIVED' OR length(trim(coalesce(note, ''))) > 0)
        )""")
    # One ORIGINAL observation per period. A correction is a new row pointing at it, so the
    # supersession chain survives and a figure computed on the old value can still be explained.
    _q(f"CREATE UNIQUE INDEX {OBS}_one_original_per_period ON {OBS}(index_code, period) "
       "WHERE revision_of IS NULL")
    _q(f"CREATE INDEX {OBS}_by_index_period ON {OBS}(index_code, period)")
    _q(f"CREATE INDEX {OBS}_by_revision ON {OBS}(revision_of) WHERE revision_of IS NOT NULL")

    # The rules are the database's: a period must fit its index's frequency, and a revision must
    # target the same index and period. Neither can be expressed as a single-row CHECK.
    _q(f"""
        CREATE OR REPLACE FUNCTION {OBS}_guard() RETURNS trigger AS $$
        DECLARE f TEXT; prev {OBS}%ROWTYPE;
        BEGIN
            SELECT frequency INTO f FROM {IX} WHERE index_code = NEW.index_code;
            IF f = 'ANNUAL'    AND NEW.period !~ '^[0-9]{{4}}$'        THEN
                RAISE EXCEPTION 'index % is ANNUAL; period % must be YYYY', NEW.index_code, NEW.period;
            ELSIF f = 'QUARTERLY' AND NEW.period !~ '^[0-9]{{4}}-Q[1-4]$' THEN
                RAISE EXCEPTION 'index % is QUARTERLY; period % must be YYYY-Qn', NEW.index_code, NEW.period;
            ELSIF f = 'MONTHLY'   AND NEW.period !~ '^[0-9]{{4}}-(0[1-9]|1[0-2])$' THEN
                RAISE EXCEPTION 'index % is MONTHLY; period % must be YYYY-MM', NEW.index_code, NEW.period;
            END IF;
            IF NEW.revision_of IS NOT NULL THEN
                SELECT * INTO prev FROM {OBS} WHERE obs_id = NEW.revision_of;
                IF prev.index_code <> NEW.index_code OR prev.period <> NEW.period THEN
                    RAISE EXCEPTION 'a revision must target the same index and period (% % revises % %)',
                        NEW.index_code, NEW.period, prev.index_code, prev.period;
                END IF;
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql""")
    _q(f"CREATE TRIGGER {OBS}_guard_trg BEFORE INSERT ON {OBS} "
       f"FOR EACH ROW EXECUTE FUNCTION {OBS}_guard()")

    for t in (IX, OBS):
        _q(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        _q(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        _q(f"CREATE POLICY {t}_read ON {t} FOR SELECT USING (true)")
        _q(f"CREATE POLICY {t}_admin_insert ON {t} FOR INSERT WITH CHECK {ADMIN}")
        _q(f"REVOKE ALL ON {t} FROM gex_app")
    # An index's state moves (proposed -> approved -> retired); an observation never changes.
    _q(f"CREATE POLICY {IX}_admin_update ON {IX} FOR UPDATE USING {ADMIN} WITH CHECK {ADMIN}")
    _q(f"GRANT SELECT, INSERT, UPDATE ON {IX} TO gex_app")
    _q(f"GRANT SELECT, INSERT ON {OBS} TO gex_app")
    _assert_grants(IX, {"SELECT", "INSERT", "UPDATE"})
    _assert_grants(OBS, {"SELECT", "INSERT"})

    # The CEPCI itself. Registered 'proposed': a PERSON approves it on the GEX staff console, as
    # for every other reference value (no script and no migration approves).
    _q(f"""
        INSERT INTO {IX} (index_code, label, publisher, licence, basis, region, frequency,
                          currency, source_url, note, state, proposed_by)
        VALUES ('CEPCI', 'Chemical Engineering Plant Cost Index',
                'Chemical Engineering (Access Intelligence)',
                'Proprietary. Subscriber access; GEX holds annual averages for internal cost '
                'escalation. Redistribution of the series to clients is NOT established -- confirm '
                'before publishing values on a client-facing screen.',
                '1957-59 = 100', 'ANY', 'ANNUAL', NULL,
                'https://www.chemengonline.com/pci',
                'The index openpytea escalates equipment cost with. GEX''s authoritative annual '
                'history is backend/data/reference/cepci_annual.csv (1963-2025), loaded into '
                'cost_index_observation by scripts/load_cost_index_observations_20261203.py.',
                'proposed', 'MIGRATION_136')""")


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {OBS}").scalar()
    if n:
        raise RuntimeError(f"{n} cost index observation(s) recorded; refusing to drop an append-only "
                           "record. Dump the table first.")
    _q(f"DROP TRIGGER IF EXISTS {OBS}_guard_trg ON {OBS}")
    _q(f"DROP FUNCTION IF EXISTS {OBS}_guard()")
    _q(f"DROP TABLE {OBS}")
    _q(f"DROP TABLE {IX}")
