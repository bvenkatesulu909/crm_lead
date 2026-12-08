# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Campaign members through the real API (MKT-303): add one or many, list, read, remove.

All or nothing for unknown people, no duplicates, only drafts and scheduled campaigns (a scheduled
one goes back to draft), managers and administrators only, and nothing across organisations."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.auth.principal import Principal
from app.core.db import bind_tenant
from app.core.errors import ForbiddenError
from app.modules.marketing import member_service
from tests.db.test_marketing_api import URL, made, moved
from tests.db.test_quotes_api import api, auth, code_of, ok, world


def members(campaign: dict[str, Any]) -> str:
    return f"{URL}/{campaign['id']}/members"


def contact(api: Any, auth: Any, who: str = "alpha.manager", last: str = "Rao") -> str:
    body = {"first_name": "Asha", "last_name": f"{last} {uuid.uuid4().hex[:6]}"}
    created: dict[str, Any] = ok(api.post("/api/v1/contacts", json=body, headers=auth(who)), 201)
    return str(created["id"])


def lead(api: Any, auth: Any, who: str = "alpha.manager") -> str:
    body = {"first_name": "Ravi", "last_name": f"Lead {uuid.uuid4().hex[:6]}", "source": "web"}
    created: dict[str, Any] = ok(api.post("/api/v1/leads", json=body, headers=auth(who)), 201)
    return str(created["id"])


def add(api: Any, auth: Any, item: dict[str, Any], who: str = "alpha.manager", **body: Any) -> Any:
    return api.post(members(item), json=body, headers=auth(who))


def listed(api: Any, auth: Any, item: dict[str, Any], query: str = "") -> dict[str, Any]:
    body: dict[str, Any] = ok(api.get(members(item) + query, headers=auth("alpha.manager")))
    return body


def current(api: Any, auth: Any, item: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    return body


def test_add_one_contact_and_read_it_back(api: Any, auth: Any) -> None:
    item, person = made(api, auth), contact(api, auth)
    result = ok(add(api, auth, item, contact_ids=[person]))
    assert (result["added"], result["restored"], result["already_members"]) == (1, 0, 0)
    page = listed(api, auth, item)
    assert page["total"] == 1
    row = page["items"][0]
    assert row["contact_id"] == person and row["lead_id"] is None
    assert row["status"] == "pending" and row["added_via"] == "manual"
    assert row["name"].startswith("Asha Rao")
    assert "email" not in row
    one = ok(api.get(f"{members(item)}/{row['id']}", headers=auth("alpha.manager")))
    assert one == row


def test_add_contacts_and_leads_in_bulk_without_duplicates(api: Any, auth: Any) -> None:
    item = made(api, auth)
    first, second, third = contact(api, auth), contact(api, auth), lead(api, auth)
    ok(add(api, auth, item, contact_ids=[first]))
    result = ok(add(api, auth, item, contact_ids=[first, second, second], lead_ids=[third]))
    assert (result["added"], result["already_members"]) == (2, 1)
    page = listed(api, auth, item)
    assert page["total"] == 3
    assert {r["lead_id"] for r in page["items"]} == {None, third}


@pytest.mark.parametrize("kind", ["contact_ids", "lead_ids"])
def test_one_unknown_person_means_nobody_is_added(api: Any, auth: Any, kind: str) -> None:
    item = made(api, auth)
    body: dict[str, Any] = {"contact_ids": [contact(api, auth)]}
    body[kind] = [*body.get(kind, []), str(uuid.uuid4())]
    response = add(api, auth, item, **body)
    assert code_of(response) == (404, "recipient_not_found")
    assert listed(api, auth, item)["total"] == 0


def test_another_organisations_person_is_not_found(api: Any, auth: Any) -> None:
    item = made(api, auth)
    foreign = contact(api, auth, "beta.admin")
    assert code_of(add(api, auth, item, contact_ids=[foreign])) == (404, "recipient_not_found")
    assert listed(api, auth, item)["total"] == 0


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"contact_ids": [], "lead_ids": []},
        {"contact_ids": ["not-an-id"]},
        {"contact_ids": [str(uuid.uuid4()) for _ in range(501)]},
        {"contact_ids": [str(uuid.uuid4())], "tenant_id": str(uuid.uuid4())},
    ],
)
def test_bad_requests_are_refused(api: Any, auth: Any, body: dict[str, Any]) -> None:
    item = made(api, auth)
    assert add(api, auth, item, **body).status_code == 422


def test_remove_then_add_again_restores_the_same_row(api: Any, auth: Any) -> None:
    item, person = made(api, auth), contact(api, auth)
    ok(add(api, auth, item, contact_ids=[person]))
    row = listed(api, auth, item)["items"][0]
    url = f"{members(item)}/{row['id']}/remove"
    removed = ok(api.post(url, headers=auth("alpha.manager")))
    assert removed["status"] == "removed"
    assert code_of(api.post(url, headers=auth("alpha.manager"))) == (409, "member_not_removable")
    result = ok(add(api, auth, item, contact_ids=[person]))
    assert (result["added"], result["restored"]) == (0, 1)
    again = listed(api, auth, item)
    assert again["total"] == 1 and again["items"][0]["id"] == row["id"]
    assert again["items"][0]["status"] == "pending"


def test_filter_by_status_and_page(api: Any, auth: Any) -> None:
    item = made(api, auth)
    ok(add(api, auth, item, contact_ids=[contact(api, auth) for _ in range(3)]))
    first = listed(api, auth, item, "?limit=2")
    rest = listed(api, auth, item, "?limit=2&offset=2")
    assert (first["total"], len(first["items"]), len(rest["items"])) == (3, 2, 1)
    assert not {r["id"] for r in first["items"]} & {r["id"] for r in rest["items"]}
    ok(api.post(f"{members(item)}/{rest['items'][0]['id']}/remove", headers=auth("alpha.manager")))
    assert listed(api, auth, item, "?status=removed")["total"] == 1
    assert listed(api, auth, item, "?status=pending")["total"] == 2
    for bad in ("?status=nonsense", "?limit=101", "?offset=-1"):
        assert api.get(members(item) + bad, headers=auth("alpha.manager")).status_code == 422


def test_a_scheduled_campaign_goes_back_to_draft_only_when_members_change(
    api: Any, auth: Any
) -> None:
    item, person = made(api, auth), contact(api, auth)
    ok(add(api, auth, item, contact_ids=[person]))
    item = moved(api, auth, current(api, auth, item), "scheduled")
    ok(add(api, auth, item, contact_ids=[person]))
    assert current(api, auth, item)["status"] == "scheduled"
    ok(add(api, auth, item, contact_ids=[contact(api, auth)]))
    after = current(api, auth, item)
    assert after["status"] == "draft" and after["version"] > item["version"]


def test_removing_from_a_scheduled_campaign_also_sends_it_back(api: Any, auth: Any) -> None:
    item = made(api, auth)
    ok(add(api, auth, item, contact_ids=[contact(api, auth)]))
    item = moved(api, auth, current(api, auth, item), "scheduled")
    row = listed(api, auth, item)["items"][0]
    ok(api.post(f"{members(item)}/{row['id']}/remove", headers=auth("alpha.manager")))
    assert current(api, auth, item)["status"] == "draft"


def test_members_cannot_change_while_a_campaign_runs(api: Any, auth: Any) -> None:
    item = made(api, auth)
    ok(add(api, auth, item, contact_ids=[contact(api, auth)]))
    item = moved(api, auth, current(api, auth, item), "active")
    row = listed(api, auth, item)["items"][0]
    response = add(api, auth, item, contact_ids=[contact(api, auth)])
    assert code_of(response)[0] == 409
    removal = api.post(f"{members(item)}/{row['id']}/remove", headers=auth("alpha.manager"))
    assert removal.status_code == 409
    assert listed(api, auth, item)["total"] == 1


@pytest.mark.parametrize("who", ["alpha.agent1", "alpha.support", "alpha.customer"])
def test_only_managers_and_administrators(api: Any, auth: Any, who: str) -> None:
    item = made(api, auth)
    ok(add(api, auth, item, contact_ids=[contact(api, auth)]))
    row = listed(api, auth, item)["items"][0]
    assert add(api, auth, item, who, contact_ids=[str(uuid.uuid4())]).status_code == 403
    assert api.get(members(item), headers=auth(who)).status_code == 403
    assert api.get(f"{members(item)}/{row['id']}", headers=auth(who)).status_code == 403
    assert api.post(f"{members(item)}/{row['id']}/remove", headers=auth(who)).status_code == 403
    assert api.get(members(item)).status_code == 401


def test_another_organisation_and_mixed_up_ids_are_not_found(api: Any, auth: Any) -> None:
    item, other = made(api, auth), made(api, auth, name="Another campaign")
    ok(add(api, auth, item, contact_ids=[contact(api, auth)]))
    row = listed(api, auth, item)["items"][0]
    beta = auth("beta.admin")
    assert api.get(members(item), headers=beta).status_code == 404
    assert api.get(f"{members(item)}/{row['id']}", headers=beta).status_code == 404
    assert api.post(f"{members(item)}/{row['id']}/remove", headers=beta).status_code == 404
    mine = auth("alpha.manager")
    assert api.get(f"{members(other)}/{row['id']}", headers=mine).status_code == 404
    assert api.post(f"{members(other)}/{row['id']}/remove", headers=mine).status_code == 404
    assert api.get(f"{URL}/{uuid.uuid4()}/members", headers=mine).status_code == 404
    assert listed(api, auth, item)["items"][0]["status"] == "pending"


def test_changes_are_audited_with_ids_and_no_personal_data(
    api: Any, auth: Any, world: Any, db_session: Any
) -> None:
    item, person = made(api, auth), contact(api, auth, last="Secretname")
    ok(add(api, auth, item, contact_ids=[person]))
    row = listed(api, auth, item)["items"][0]
    ok(api.post(f"{members(item)}/{row['id']}/remove", headers=auth("alpha.manager")))
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    entries = db_session.scalars(
        select(AuditLog).where(AuditLog.entity_id == uuid.UUID(item["id"]))
    ).all()
    by_action = {e.action: e.changes for e in entries}
    assert by_action["campaign.members_added"]["added"] == [row["id"]]
    assert by_action["campaign.member_removed"]["member_id"] == row["id"]
    assert "Secretname" not in str(by_action)


def test_the_service_itself_refuses_people_without_the_permission(db_session: Any) -> None:
    """The router checks the permission too; this proves the rule does not depend on it."""
    nobody = Principal(
        subject="nobody",
        issuer="test",
        user_type="staff",
        user_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        roles=frozenset(),
        permissions=frozenset(),
    )
    with pytest.raises(ForbiddenError):
        member_service.list_members(
            db_session, nobody, uuid.uuid4(), status=None, limit=1, offset=0
        )
