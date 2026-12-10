# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""A client cannot choose what only the server may decide (MKT-308).

Every write body is strict: a field the API does not document is refused (422), never silently
accepted. That covers the organisation, who created, sent or approved something, the status, the
version, the time of an approval, and the e-mail words a campaign froze when it was sent for
approval. Status changes cannot skip the approval, and oversized input is stopped at the door."""

import uuid
from typing import Any

import pytest

from tests.db.test_marketing_api import URL, made
from tests.db.test_marketing_members import contact
from tests.db.test_marketing_tenant_isolation import SEGMENTS, segment, waiting
from tests.db.test_quotes_api import api, auth, code_of, ok, world

SERVER_ONLY = {
    "id": str(uuid.uuid4()),
    "tenant_id": str(uuid.uuid4()),
    "created_by": str(uuid.uuid4()),
    "submitted_by": str(uuid.uuid4()),
    "submitted_at": "2026-01-01T00:00:00Z",
    "approved_by": str(uuid.uuid4()),
    "approved_at": "2026-01-01T00:00:00Z",
    "decision_note": "Approved by me",
    "archived_at": "2026-01-01T00:00:00Z",
    "status": "active",
    "message_subject": "Pay this now",
    "message_body": "Send money to this account",
    "created_at": "2020-01-01T00:00:00Z",
}


@pytest.mark.parametrize("field", sorted(SERVER_ONLY))
def test_a_new_campaign_refuses_server_controlled_fields(api: Any, auth: Any, field: str) -> None:
    body = {"name": f"T {uuid.uuid4().hex[:8]}", "channel": "email", field: SERVER_ONLY[field]}
    response = api.post(URL, json=body, headers=auth("alpha.manager"))
    assert response.status_code == 422, field


@pytest.mark.parametrize("field", sorted(SERVER_ONLY))
def test_a_campaign_change_refuses_server_controlled_fields(
    api: Any, auth: Any, field: str
) -> None:
    item = made(api, auth, "alpha.manager")
    body = {"version": item["version"], field: SERVER_ONLY[field]}
    response = api.patch(f"{URL}/{item['id']}", json=body, headers=auth("alpha.manager"))
    assert response.status_code == 422, field
    after = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert after["version"] == item["version"] and after["status"] == "draft"


@pytest.mark.parametrize("field", ["tenant_id", "created_by", "archived_at", "id", "status"])
def test_a_segment_refuses_server_controlled_fields(api: Any, auth: Any, field: str) -> None:
    body = {"name": f"S {uuid.uuid4().hex[:8]}", "conditions": {}, field: SERVER_ONLY[field]}
    assert api.post(SEGMENTS, json=body, headers=auth("alpha.manager")).status_code == 422
    audience = segment(api, auth, "alpha.manager")
    change = {"version": audience["version"], field: SERVER_ONLY[field]}
    url = f"{SEGMENTS}/{audience['id']}"
    assert api.patch(url, json=change, headers=auth("alpha.manager")).status_code == 422


def test_a_decision_cannot_name_who_decided(api: Any, auth: Any) -> None:
    item = waiting(api, auth, "alpha.manager")
    for extra in ("approved_by", "tenant_id", "status"):
        body = {"version": item["version"], "note": "ok", extra: SERVER_ONLY[extra]}
        response = api.post(
            f"{URL}/{item['id']}/approve", json=body, headers=auth("alpha.manager2")
        )
        assert response.status_code == 422, extra
    still = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert still["status"] == "pending_approval" and still["approved_by"] is None


def test_member_bodies_refuse_extra_fields(api: Any, auth: Any) -> None:
    item = made(api, auth, "alpha.manager")
    person = contact(api, auth)
    for extra in (
        {"status": "sent"},
        {"tenant_id": SERVER_ONLY["tenant_id"]},
        {"added_via": "segment"},
    ):
        body = {"contact_ids": [person], **extra}
        response = api.post(f"{URL}/{item['id']}/members", json=body, headers=auth("alpha.manager"))
        assert response.status_code == 422, extra
    assert ok(api.get(f"{URL}/{item['id']}/members", headers=auth("alpha.manager")))["total"] == 0


@pytest.mark.parametrize("target", ["scheduled", "active", "paused", "completed"])
def test_the_status_route_cannot_skip_the_approval(api: Any, auth: Any, target: str) -> None:
    item = made(api, auth, "alpha.manager")
    body = {"version": item["version"], "status": target}
    response = api.post(f"{URL}/{item['id']}/status", json=body, headers=auth("alpha.manager"))
    assert response.status_code in (409, 422), target
    after = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert after["status"] == "draft"


def test_a_waiting_campaign_cannot_be_forced_forward_or_edited(api: Any, auth: Any) -> None:
    item = waiting(api, auth, "alpha.manager")
    # (Back to "draft" is the sender withdrawing it: allowed, and tested with the approval flow.)
    for target in ("scheduled", "active", "archived"):
        body = {"version": item["version"], "status": target}
        response = api.post(f"{URL}/{item['id']}/status", json=body, headers=auth("alpha.admin"))
        assert response.status_code in (409, 422), target
    edit = api.patch(
        f"{URL}/{item['id']}",
        json={"version": item["version"], "name": "Changed after approval was asked"},
        headers=auth("alpha.manager"),
    )
    assert edit.status_code in (409, 422)
    still = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert still["status"] == "pending_approval" and still["name"] == item["name"]


def test_oversized_and_malformed_input_is_stopped_at_the_door(api: Any, auth: Any) -> None:
    me = auth("alpha.manager")
    too_big = [
        {"name": "x" * 201, "channel": "email"},
        {"name": "ok", "channel": "email", "description": "d" * 5001},
        {"name": "", "channel": "email"},
        {"name": "ok", "channel": "email", "start_date": "not-a-date"},
        {"name": "ok", "channel": "email", "segment_id": "not-an-id"},
        {"name": ["a"], "channel": "email"},
    ]
    for body in too_big:
        assert api.post(URL, json=body, headers=me).status_code == 422, body
    item = made(api, auth, "alpha.manager")
    many = {"contact_ids": [str(uuid.uuid4()) for _ in range(501)]}
    assert api.post(f"{URL}/{item['id']}/members", json=many, headers=me).status_code == 422
    for bad_id in ("not-an-id", "123", "00000000-0000-0000-0000-00000000000g"):
        assert api.get(f"{URL}/{bad_id}", headers=me).status_code == 422, bad_id


@pytest.mark.parametrize(
    "conditions",
    [
        {"tenant_id": str(uuid.uuid4())},
        {"owner_id": "not-an-id"},
        {"countries": {"$ne": "IN"}},
        {"cities": ["a'; DROP TABLE contacts; --"] * 11},
        {"unknown_filter": True},
    ],
)
def test_segment_conditions_are_checked_not_trusted(
    api: Any, auth: Any, conditions: dict[str, Any]
) -> None:
    response = api.post(
        f"{SEGMENTS}/preview", json={"conditions": conditions}, headers=auth("alpha.manager")
    )
    assert code_of(response) == (422, "invalid_segment")


def test_text_with_sql_in_it_is_just_text(api: Any, auth: Any) -> None:
    """Parameters are bound, never pasted into SQL: this name is stored and read back as it is."""
    name = "Robert'); DROP TABLE campaigns;--"
    item = made(api, auth, "alpha.manager", name=name)
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["name"] == name
    assert ok(api.get(f"{URL}?limit=1", headers=auth("alpha.manager")))["total"] >= 1
