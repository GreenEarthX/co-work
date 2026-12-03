"""Management subprojects and their internal transfers (India demo E1, 27 Nov 2026).

Revision ID: 133
Revises: 132
Create Date: 2026-11-27

One legal entity can run two activities that are each a GEX project (a hydrogen plant, and an
e-methanol unit fed by half its hydrogen). Nothing connected them, so the hydrogen the methanol unit
takes from the parent was either counted twice or shown as bought from outside.

  · project_subproject_link  a subproject names its parent. Same owner (checked), one level only (a
                             parent is never itself a subproject, a subproject never a parent),
                             one parent per subproject. A link is a record: insert-only.
  · internal_transfer        what the parent supplies the subproject, as versions: each stream (e.g.
                             hydrogen t/yr, electricity MWh/yr) with its quantity, unit, basis and an
                             optional management transfer price. A management allocation, not a sale:
                             the consolidated view eliminates it. Insert-only; a change is a new version.

Both FORCED RLS: the owning company (and GEX staff) read and write; nobody else.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "133"
down_revision: Union[str, None] = "132"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CURRENT = "current_setting('app.current_company_id'::text, true)"
ADMIN = f"({CURRENT} = 'PLATFORM_ADMIN'::text)"
L, X = "project_subproject_link", "internal_transfer"


def _q(sql: str):
    return op.get_bind().execute(sa.text(sql))


def _owner(col: str) -> str:
    return f"({ADMIN} OR app_company_owns_project({col}, {CURRENT}))"


def _lock(t: str, cols: set) -> None:
    _q(f"""
        CREATE FUNCTION {t}_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION '{t} is a record and cannot be changed or removed; record a new version';
        END $$""")
    _q(f"CREATE TRIGGER {t}_immutable BEFORE UPDATE OR DELETE ON {t} FOR EACH ROW EXECUTE FUNCTION {t}_immutable()")
    _q(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
    _q(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
    _q(f"CREATE POLICY {t}_owner_read ON {t} FOR SELECT USING {_owner('parent_project_id')}")
    _q(f"CREATE POLICY {t}_owner_insert ON {t} FOR INSERT WITH CHECK {_owner('parent_project_id')}")
    _q(f"REVOKE ALL ON {t} FROM gex_app")
    _q(f"GRANT SELECT, INSERT ON {t} TO gex_app")
    granted = {r[0] for r in _q("SELECT privilege_type FROM information_schema.role_table_grants "
                                f"WHERE grantee = 'gex_app' AND table_name = '{t}'")}
    if granted != cols:
        raise RuntimeError(f"gex_app must hold exactly {sorted(cols)} on {t}; holds {sorted(granted)}")


def upgrade() -> None:
    _q(f"""
        CREATE TABLE {L} (
            subproject_id     TEXT PRIMARY KEY REFERENCES projects(project_id),
            parent_project_id TEXT NOT NULL REFERENCES projects(project_id),
            relation          TEXT NOT NULL DEFAULT 'MANAGEMENT_SUBPROJECT'
                              CHECK (relation = 'MANAGEMENT_SUBPROJECT'),
            note              TEXT,
            linked_by         TEXT NOT NULL CHECK (length(trim(linked_by)) > 0),
            linked_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
            CHECK (subproject_id <> parent_project_id)
        )""")
    _q(f"CREATE INDEX idx_{L}_parent ON {L}(parent_project_id)")
    # Same owner, one level. SECURITY DEFINER so the check sees both projects whoever inserts.
    _q(f"""
        CREATE FUNCTION {L}_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
        DECLARE po text; so text;
        BEGIN
          SELECT owner_tenant_id INTO po FROM projects WHERE project_id = NEW.parent_project_id;
          SELECT owner_tenant_id INTO so FROM projects WHERE project_id = NEW.subproject_id;
          IF po IS NULL OR so IS NULL OR po <> so THEN
            RAISE EXCEPTION 'a subproject has the same owner as its parent (% vs %)', po, so;
          END IF;
          IF EXISTS (SELECT 1 FROM {L} WHERE subproject_id = NEW.parent_project_id) THEN
            RAISE EXCEPTION 'one level only: % is itself a subproject', NEW.parent_project_id;
          END IF;
          IF EXISTS (SELECT 1 FROM {L} WHERE parent_project_id = NEW.subproject_id) THEN
            RAISE EXCEPTION 'one level only: % already has subprojects', NEW.subproject_id;
          END IF;
          RETURN NEW;
        END $$""")
    _q(f"CREATE TRIGGER {L}_guard BEFORE INSERT ON {L} FOR EACH ROW EXECUTE FUNCTION {L}_guard()")
    _lock(L, {"SELECT", "INSERT"})

    _q(f"""
        CREATE TABLE {X} (
            transfer_id       TEXT PRIMARY KEY,
            parent_project_id TEXT NOT NULL REFERENCES projects(project_id),
            subproject_id     TEXT NOT NULL REFERENCES {L}(subproject_id),
            version_number    INTEGER NOT NULL CHECK (version_number > 0),
            streams           JSONB NOT NULL CHECK (jsonb_typeof(streams) = 'array' AND jsonb_array_length(streams) > 0),
            note              TEXT,
            recorded_by       TEXT NOT NULL CHECK (length(trim(recorded_by)) > 0),
            recorded_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (subproject_id, version_number)
        )""")
    _q(f"""
        CREATE FUNCTION {X}_guard() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM {L} WHERE subproject_id = NEW.subproject_id
                         AND parent_project_id = NEW.parent_project_id) THEN
            RAISE EXCEPTION '% is not a subproject of %', NEW.subproject_id, NEW.parent_project_id;
          END IF;
          RETURN NEW;
        END $$""")
    _q(f"CREATE TRIGGER {X}_guard BEFORE INSERT ON {X} FOR EACH ROW EXECUTE FUNCTION {X}_guard()")
    _lock(X, {"SELECT", "INSERT"})


def downgrade() -> None:
    for t in (X, L):
        n = _q(f"SELECT count(*) FROM {t}").scalar()
        if n:
            raise RuntimeError(f"{n} row(s) in {t}; refusing to drop them. Dump the table first.")
    _q(f"DROP TABLE {X}")
    _q(f"DROP FUNCTION {X}_guard()")
    _q(f"DROP FUNCTION {X}_immutable()")
    _q(f"DROP TABLE {L}")
    _q(f"DROP FUNCTION {L}_guard()")
    _q(f"DROP FUNCTION {L}_immutable()")
