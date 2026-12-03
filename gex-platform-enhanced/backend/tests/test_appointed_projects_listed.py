"""An appointed reviewer finds its project in its list (27 Nov 2026, found filming the India demo: the
appointed engineer and certifier saw 0 projects). Offline, no database."""
import asyncio

from app.api.v1 import routes_projects as rp


def _payload(roles, audits):
    return {"user_id": "u_ie", "company_name": "TEST IE", "actor_type_per_project": roles, "assigned_audits": audits}


def test_only_a_reviewer_role_on_an_assigned_project_counts():
    p = _payload({"p1": ["INDEPENDENT_ENGINEER"], "p2": "CERTIFIER", "p3": ["PRODUCER"], "p4": ["CERTIFIER"]},
                 ["p1", "p2", "p3"])
    assert rp.appointed_projects(p) == {"p1": ["Appointed: Independent engineer"], "p2": ["Appointed: Certifier"]}
    assert rp.appointed_projects({"user_id": "x"}) == {}


def test_the_list_shows_the_appointment_and_nothing_else(monkeypatch):
    monkeypatch.setattr(rp, "all_project_profiles", lambda: [])
    monkeypatch.setattr(rp, "shared_projects", lambda payload: {"p9": ["Published returns case"]})
    from app.core import projects_store
    monkeypatch.setattr(projects_store, "project_owner_record",
                        lambda pid: {"project_name": f"Name of {pid}"})
    monkeypatch.setattr("app.core.auth.get_user_payload_from_token",
                        lambda token: _payload({"p1": ["INDEPENDENT_ENGINEER"], "p9": ["CERTIFIER"]}, ["p1", "p9"]))
    out = {v.id: v for v in asyncio.run(rp.get_visible_projects(authorization="Bearer t", x_demo_user=None))}
    assert out["p1"].name == "Name of p1" and out["p1"].disclosure == {
        "basis": "appointment", "shared": ["Appointed: Independent engineer"]}
    assert not out["p1"].bankability.get("evaluated")                 # no gates disclosed by the listing
    assert out["p9"].disclosure["basis"] == "owner_share"             # a share and an appointment: both named
    assert out["p9"].disclosure["shared"] == ["Published returns case", "Appointed: Certifier"]
