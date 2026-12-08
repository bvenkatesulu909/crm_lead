# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Who in a campaign may be e-mailed, and why not (MKT-306). Missing consent is never a yes."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.db import bind_tenant
from app.core.errors import ForbiddenError
from app.modules.communications import api as communications_api
from app.modules.contacts.models import Contact
from app.modules.marketing import consent_check, send_gate
from app.modules.marketing.message_models import CampaignMember
from tests.db.test_marketing_api import URL, made
from tests.db.test_quotes_api import World, api, auth, code_of, ok, world

SEGMENTS = "/api/v1/marketing/segments"


def mail() -> str:
    return f"{uuid.uuid4().hex}@example.com"


def tenant(world: World, db_session: Session) -> uuid.UUID:
    found: uuid.UUID = world.users["alpha.manager"].tenant_id
    bind_tenant(db_session, found)
    return found


def contact(api: Any, auth: Any, company: str | None, **fields: Any) -> str:
    body = {"first_name": "Asha", "last_name": f"P{uuid.uuid4().hex[:8]}", **fields}
    if company:
        body["account_id"] = company
    headers = auth("alpha.manager")
    return str(ok(api.post("/api/v1/contacts", json=body, headers=headers), 201)["id"])


@pytest.fixture
def people(api: Any, auth: Any, world: World, db_session: Session) -> dict[str, Any]:
    """One company whose contacts cover every answer, and a segment that finds them."""
    headers = auth("alpha.manager")
    town = f"Town {uuid.uuid4().hex[:6]}"
    body = {"name": f"Co {uuid.uuid4().hex[:8]}", "city": town}
    company = str(ok(api.post("/api/v1/accounts", json=body, headers=headers), 201)["id"])
    blocked_address = mail()
    ids = {
        "yes": contact(api, auth, company, email=mail(), email_consent="granted"),
        "unknown": contact(api, auth, company, email=mail()),
        "withdrawn": contact(api, auth, company, email=mail(), email_consent="withdrawn"),
        "no_email": contact(api, auth, company, email_consent="granted"),
        "blocked": contact(api, auth, company, email=blocked_address, email_consent="granted"),
        "record_only": contact(api, auth, company, email=mail()),
    }
    tenant_id = tenant(world, db_session)
    communications_api.consent_service.suppress(
        db_session,
        tenant_id=tenant_id,
        address=blocked_address.upper(),
        reason="unsubscribed",
        source="unsubscribe_link",
    )
    # "Granted" written on the record with no answer in the consent history.
    db_session.execute(
        update(Contact)
        .where(Contact.id == uuid.UUID(ids["record_only"]))
        .values(email_consent="granted", email_consent_at=Contact.created_at)
    )
    db_session.flush()
    segment = ok(
        api.post(
            SEGMENTS,
            json={"name": f"S {uuid.uuid4().hex[:8]}", "conditions": {"cities": [town]}},
            headers=headers,
        ),
        201,
    )
    campaign = made(api, auth, name=f"C {uuid.uuid4().hex[:8]}", segment_id=segment["id"])
    return {"ids": ids, "segment": segment, "campaign": campaign}


EXPECTED = {
    "yes": None,
    "unknown": "consent_unknown",
    "withdrawn": "consent_withdrawn",
    "no_email": "no_email",
    "blocked": "suppressed",
    "record_only": "consent_unknown",
}


def check(api: Any, auth: Any, campaign: dict[str, Any], query: str = "") -> dict[str, Any]:
    url = f"{URL}/{campaign['id']}/consent-check{query}"
    body: dict[str, Any] = ok(api.get(url, headers=auth("alpha.manager")))
    return body


def by_id(page: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["contact_id"] or i["lead_id"]: i for i in page["items"]}


def test_every_case_matches_the_send_check(
    api: Any, auth: Any, world: World, db_session: Session, people: dict[str, Any]
) -> None:
    page = check(api, auth, people["campaign"])
    rows = by_id(page)
    tenant_id = tenant(world, db_session)
    for name, reason in EXPECTED.items():
        person = people["ids"][name]
        assert rows[person]["reason"] == reason, name
        assert rows[person]["reachable"] is (reason is None)
        single = send_gate.check(db_session, tenant_id, contact_id=uuid.UUID(person))
        assert single.reason == reason, name
    assert (page["total"], page["reachable"]) == (6, 1)
    assert page["reasons"] == {
        "no_record": 0,
        "no_email": 1,
        "consent_unknown": 2,
        "consent_withdrawn": 1,
        "suppressed": 1,
    }
    assert "@" not in str(page)


def test_segment_counts_and_people_say_the_same(
    api: Any, auth: Any, people: dict[str, Any]
) -> None:
    url = f"{SEGMENTS}/{people['segment']['id']}"
    headers = auth("alpha.manager")
    audience = ok(api.get(url, headers=headers))["audience"]
    assert (audience["matching"], audience["reachable"], audience["suppressed"]) == (6, 1, 1)
    assert audience["consent_unknown"] == 2
    listed = {
        i["contact_id"]: i["reason"] for i in ok(api.get(f"{url}/people", headers=headers))["items"]
    }
    assert listed == {people["ids"][n]: r for n, r in EXPECTED.items()}


def test_members_and_leads_are_included_once(
    api: Any, auth: Any, world: World, db_session: Session, people: dict[str, Any]
) -> None:
    headers = auth("alpha.manager")
    lead = ok(
        api.post(
            "/api/v1/leads",
            json={"first_name": "Ravi", "last_name": "Lead", "email": mail()},
            headers=headers,
        ),
        201,
    )
    outsider = contact(api, auth, None, email=mail(), email_consent="granted")
    removed = contact(api, auth, None, email=mail(), email_consent="granted")
    tenant_id = tenant(world, db_session)
    campaign_id = uuid.UUID(people["campaign"]["id"])

    def member(status: str = "pending", **who: str) -> CampaignMember:
        values = {k: uuid.UUID(v) for k, v in who.items()}
        return CampaignMember(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            status=status,
            added_via="manual",
            **values,
        )

    db_session.add_all(
        [
            member(contact_id=people["ids"]["yes"]),  # also in the segment
            member(contact_id=outsider),
            member(lead_id=lead["id"]),
            member("removed", contact_id=removed),
        ]
    )
    db_session.flush()
    page = check(api, auth, people["campaign"])
    rows = by_id(page)
    assert page["total"] == 8 and len(page["items"]) == 8
    assert rows[outsider]["reachable"] is True
    assert rows[lead["id"]]["reason"] == "consent_unknown"
    assert removed not in rows
    first = check(api, auth, people["campaign"], "?limit=5")
    rest = check(api, auth, people["campaign"], "?limit=5&offset=5")
    assert not set(by_id(first)) & set(by_id(rest)) and first["total"] == 8
    assert len(rest["items"]) == 3
    # Checking changes nothing.
    statuses = db_session.scalars(
        select(CampaignMember.status).where(CampaignMember.campaign_id == campaign_id)
    ).all()
    assert sorted(statuses) == ["pending", "pending", "pending", "removed"]


def test_a_campaign_without_an_audience(api: Any, auth: Any) -> None:
    page = check(api, auth, made(api, auth, name=f"C {uuid.uuid4().hex[:8]}"))
    assert (page["total"], page["items"], page["reachable"]) == (0, [], 0)


def test_who_may_check(api: Any, auth: Any, people: dict[str, Any]) -> None:
    url = f"{URL}/{people['campaign']['id']}/consent-check"
    for who in ("alpha.agent1", "alpha.support", "alpha.customer"):
        assert api.get(url, headers=auth(who)).status_code == 403
    assert api.get(url).status_code == 401
    assert code_of(api.get(url, headers=auth("beta.admin"))) == (404, "campaign_not_found")
    missing = f"{URL}/{uuid.uuid4()}/consent-check"
    assert api.get(missing, headers=auth("alpha.manager")).status_code == 404
    for bad in ("?limit=101", "?limit=0", "?offset=-1"):
        assert api.get(url + bad, headers=auth("alpha.manager")).status_code == 422


def test_the_service_itself_refuses_people_without_the_permission(
    world: World, db_session: Session
) -> None:
    tenant_id = tenant(world, db_session)
    nobody = Principal(
        user_id=world.users["alpha.agent1"].id,
        tenant_id=tenant_id,
        subject="x",
        issuer="x",
        roles=frozenset(),
        permissions=frozenset(),
        user_type="staff",
    )
    with pytest.raises(ForbiddenError):
        consent_check.run(db_session, nobody, uuid.uuid4(), limit=1, offset=0)
