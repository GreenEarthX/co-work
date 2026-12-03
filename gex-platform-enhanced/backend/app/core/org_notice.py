"""An organisation's display notice (alembic 131, India demo E6, 27 Nov 2026).

One text per company, e.g. "Illustrative — not affiliated with or endorsed by Macquarie", shown with
the company's name wherever GEX shows it: the signed-in top bar (`company_notice` in the role payload)
and every people map (`tea_display.read_people` -> `organisation_notice`). GEX staff set it; nobody
else can (131's policies). It is display text and grants nothing.
"""
from __future__ import annotations

import logging
from typing import Optional

log = logging.getLogger(__name__)


def notice_for(company_id: Optional[str]) -> Optional[str]:
    """The company's notice, or None. An unreadable store is logged, not hidden as 'no notice'."""
    if not company_id:
        return None
    from sqlalchemy import text
    from app.db.session import get_sync_engine
    try:
        with get_sync_engine().connect() as conn:
            return conn.execute(text("SELECT notice FROM organisation_notice WHERE company_id = :c"),
                                {"c": company_id}).scalar()
    except Exception as exc:
        log.warning("organisation_notice unreadable for %s: %s", company_id, type(exc).__name__)
        return None
