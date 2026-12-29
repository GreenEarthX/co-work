"""The platform proxy for quarterly construction finance (21 Dec 2026): same release gate and governance
stamp as /returns, forwarded to the engine's /construction/finance. No database, no engine."""
import asyncio

import pytest

from app.api.v1 import routes_finance_model as m


def test_the_route_is_registered_beside_returns():
    paths = {r.path for r in m.router.routes}
    assert "/construction-finance" in paths and "/returns" in paths


def test_it_forwards_to_the_engine_path_through_the_release_gate(monkeypatch):
    seen = {}

    async def gate(project_id):
        seen["gate_for"] = project_id
        return {"gate": "ok"}

    async def call(path, method="GET", json_data=None, request=None):
        seen.update(path=path, method=method, body=json_data)
        return {"check": 0.0}

    monkeypatch.setattr(m, "_require_release_ready", gate)
    monkeypatch.setattr(m, "_call_model", call)
    out = asyncio.run(m.calculate_construction_finance({"quarters": 12}, project_id="p1"))
    assert seen == {"gate_for": "p1", "path": "/construction/finance", "method": "POST", "body": {"quarters": 12}}
    assert out["check"] == 0.0


def test_a_refused_gate_stops_the_call(monkeypatch):
    async def gate(project_id):
        raise m.HTTPException(status_code=409, detail="not release ready")

    async def call(*a, **k):
        raise AssertionError("the engine must not be called")

    monkeypatch.setattr(m, "_require_release_ready", gate)
    monkeypatch.setattr(m, "_call_model", call)
    with pytest.raises(m.HTTPException):
        asyncio.run(m.calculate_construction_finance({}, project_id="p1"))
