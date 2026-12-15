"""
137 — the calibration itself is a record, not only its output (R6, 4 Dec 2026).
===================================================================================================
Before this, a calibrated forward reached the registry as five numbers (low / base / high per year)
with the fit written out in PROSE in `reference_parameter.source_name`. That answers a reader; it
does not answer a query. "Why 2.77 %?" needed the window, n, the log-likelihood, every parameter
with its standard error, which parameters sat on a bound, and the exact series — and none of it
could be selected, compared between calibrations, or checked for drift.

`index_calibration` holds one row per calibration run, APPEND-ONLY. A re-calibration is a new row;
nothing is ever corrected in place, because a calibration is a historical fact about what was
computed on a day from a stated input.

THE SERIES HASH IS THE LOAD-BEARING FIELD. The estimation window is chosen by choosing which points
to send — there is no window parameter — and it moves the answer (CEPCI: 1963 vs 1990 moves the
2030 forward by ~8.5 %). But naming a first and last year is not enough either: a RESTATED level
inside the window changes the fit while leaving both years identical, which is exactly what
happened to 1987, 2003 and 2024 on 3 Dec 2026. `series_sha256` is computed by the engine over the
series it actually fitted (`pricing/gabillon/history.series_sha256`).

A run is BASIS or SENSITIVITY. The window is the decision, so the window that was considered and
rejected is evidence too — it is recorded, marked, and never proposed from.

`produced_keys` records the `index_forward_<CODE>_<PERIOD>` keys the run was calibrated to produce,
so a calibration with no approved row yet is still traceable. The reverse link is on the proposal:
`reference_parameter.source_name` begins with the calibration's id. Two directions, no change to
the registry's own schema — `reference_parameter` is generic (prices, policies, forwards) and does
not get a calibration column.

Not approved by this migration, and nothing gates on a calibration: it is evidence for the person
approving the forward rows it produced, not a gate of its own.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "137"
down_revision: Union[str, None] = "136"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
CAL = "index_calibration"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def _assert_grants(table: str, expected: set[str]) -> None:
    held = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                             f"WHERE grantee = 'gex_app' AND table_name = '{table}'")}
    if held != expected:
        raise RuntimeError(f"gex_app must hold exactly {sorted(expected)} on {table}; holds {sorted(held)}")


def upgrade() -> None:
    _q(f"""
        CREATE TABLE {CAL} (
            calibration_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            index_code      TEXT NOT NULL REFERENCES cost_index(index_code),
            -- the window, as the points sent, not as a parameter the engine takes
            window_first    TEXT NOT NULL CHECK (window_first ~ '^[0-9]{{4}}(-Q[1-4]|-(0[1-9]|1[0-2]))?$'),
            window_last     TEXT NOT NULL CHECK (window_last ~ '^[0-9]{{4}}(-Q[1-4]|-(0[1-9]|1[0-2]))?$'),
            observations    INTEGER NOT NULL CHECK (observations >= 10),
            series_sha256   TEXT NOT NULL CHECK (series_sha256 ~ '^[0-9a-f]{{64}}$'),
            -- the fit
            model           TEXT NOT NULL CHECK (length(trim(model)) > 0),
            method          TEXT NOT NULL CHECK (length(trim(method)) > 0),
            loglik          DOUBLE PRECISION NOT NULL,
            params          JSONB NOT NULL,
            standard_errors JSONB NOT NULL,
            on_a_bound      JSONB NOT NULL,          -- the parameters the optimiser left on a bound
            bounds          JSONB NOT NULL,
            fixed           JSONB NOT NULL,          -- lambda_S and the filter's priors
            observed_growth DOUBLE PRECISION,
            filtered_level  DOUBLE PRECISION,
            last_observed   DOUBLE PRECISION,
            -- what it was run by, and for
            engine          TEXT NOT NULL,
            -- BASIS: the fit the proposed rows carry. SENSITIVITY: a window run to inform the
            -- choice and quoted beside it, never proposed. Both belong in the record -- the
            -- window is the decision, so the rejected alternative is evidence too.
            standing        TEXT NOT NULL DEFAULT 'BASIS'
                            CHECK (standing IN ('BASIS', 'SENSITIVITY')),
            horizon_years   INTEGER NOT NULL CHECK (horizon_years BETWEEN 1 AND 15),
            produced_keys   JSONB NOT NULL,
            forward         JSONB NOT NULL,          -- the table it produced, as produced
            note            TEXT,
            calibrated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            recorded_by     TEXT NOT NULL,
            CONSTRAINT {CAL}_window_ordered CHECK (window_first <= window_last),
            -- A calibration is identified by what it was fitted on and asked for. The same series
            -- and horizon run twice is the same calibration, not two.
            CONSTRAINT {CAL}_one_per_input UNIQUE (index_code, series_sha256, horizon_years)
        )""")
    _q(f"CREATE INDEX {CAL}_by_index ON {CAL}(index_code, calibrated_at DESC)")
    _q(f"CREATE INDEX {CAL}_by_keys ON {CAL} USING gin (produced_keys)")

    # Append-only, in the database: a historical fact about a computation is never edited.
    _q(f"""
        CREATE OR REPLACE FUNCTION {CAL}_append_only() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'index_calibration is append-only: record a new calibration';
        END $$ LANGUAGE plpgsql""")
    _q(f"CREATE TRIGGER {CAL}_append_only_trg BEFORE UPDATE OR DELETE ON {CAL} "
       f"FOR EACH STATEMENT EXECUTE FUNCTION {CAL}_append_only()")

    # A window must lie inside the index's own recorded history, and hold the points it claims.
    # PUBLISHED and DERIVED both count: a derived level is part of the record and a calibration
    # may legitimately be fitted on one (CEPCI 2025 is derived, and the forward says so). What
    # the guard refuses is a window claiming more points than the record holds at all -- a
    # calibration fitted on numbers nobody can find. A revised observation is not counted twice.
    _q(f"""
        CREATE OR REPLACE FUNCTION {CAL}_guard() RETURNS trigger AS $$
        DECLARE have INTEGER;
        BEGIN
            SELECT count(*) INTO have FROM cost_index_observation o
             WHERE o.index_code = NEW.index_code AND o.kind IN ('PUBLISHED', 'DERIVED')
               AND o.period >= NEW.window_first AND o.period <= NEW.window_last
               AND NOT EXISTS (SELECT 1 FROM cost_index_observation r
                                WHERE r.revision_of = o.obs_id);
            IF have < NEW.observations THEN
                RAISE EXCEPTION 'calibration claims % observations in % %..%, but the record holds % (published or derived)',
                    NEW.observations, NEW.index_code, NEW.window_first, NEW.window_last, have;
            END IF;
            RETURN NEW;
        END $$ LANGUAGE plpgsql""")
    _q(f"CREATE TRIGGER {CAL}_guard_trg BEFORE INSERT ON {CAL} "
       f"FOR EACH ROW EXECUTE FUNCTION {CAL}_guard()")

    _q(f"ALTER TABLE {CAL} ENABLE ROW LEVEL SECURITY")
    _q(f"ALTER TABLE {CAL} FORCE ROW LEVEL SECURITY")
    # Readable by all: a calibration is the evidence behind a reference value every tenant prices
    # with. Written by GEX only, like the index and its observations.
    _q(f"CREATE POLICY {CAL}_read ON {CAL} FOR SELECT USING (true)")
    _q(f"CREATE POLICY {CAL}_admin_insert ON {CAL} FOR INSERT WITH CHECK {ADMIN}")
    _q(f"REVOKE ALL ON {CAL} FROM gex_app")
    _q(f"GRANT SELECT, INSERT ON {CAL} TO gex_app")
    _assert_grants(CAL, {"SELECT", "INSERT"})


def downgrade() -> None:
    n = _q(f"SELECT count(*) FROM {CAL}").scalar()
    if n:
        raise RuntimeError(f"{n} calibration(s) recorded; refusing to drop an append-only record. "
                           f"Delete them deliberately as the superuser first if that is really meant.")
    _q(f"DROP TRIGGER IF EXISTS {CAL}_guard_trg ON {CAL}")
    _q(f"DROP FUNCTION IF EXISTS {CAL}_guard()")
    _q(f"DROP TRIGGER IF EXISTS {CAL}_append_only_trg ON {CAL}")
    _q(f"DROP FUNCTION IF EXISTS {CAL}_append_only()")
    _q(f"DROP TABLE IF EXISTS {CAL}")
