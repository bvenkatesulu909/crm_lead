# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Campaign figures (MKT-307). Nothing sends yet, so delivery records here are made up."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.db import bind_tenant
from app.core.errors import ForbiddenError
from app.modules.marketing import report_service
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from tests.db.test_marketing_api import URL, approve_flow, made
from tests.db.test_quotes_api import World, api, auth, code_of, ok, world

OVERVIEW = "/api/v1/marketing/report"
NOW = datetime.now(UTC)


def report(api: Any, auth: Any, campaign: dict[str, Any]) -> dict[str, Any]:
    url = f"{URL}/{campaign['id']}/report"
    body: dict[str, Any] = ok(api.get(url, headers=auth("alpha.manager")))
    return body


def fill(api: Any, auth: Any, world: World, db_session: Session, campaign: dict[str, Any]) -> None:
    """Six members: delivered, delivered then unsubscribed, bounced, only sent, skipped, removed."""
    headers = auth("alpha.manager")
    people = [
        ok(
            api.post(
                "/api/v1/contacts",
                json={"first_name": "P", "last_name": f"N{n}"},
                headers=headers,
            ),
            201,
        )["id"]
        for n in range(6)
    ]
    tenant_id = world.users["alpha.manager"].tenant_id
    bind_tenant(db_session, tenant_id)
    campaign_id = uuid.UUID(campaign["id"])
    statuses = ["sent", "sent", "failed", "sent", "skipped", "removed"]
    members = [
        CampaignMember(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            contact_id=uuid.UUID(person),
            status=status,
            added_via="segment" if n < 3 else "manual",
            skip_reason="consent_unknown" if status == "skipped" else None,
        )
        for n, (person, status) in enumerate(zip(people, statuses, strict=True))
    ]
    db_session.add_all(members)
    db_session.flush()
    messages = [
        MarketingMessage(
            tenant_id=tenant_id,
            campaign_id=campaign_id,
            member_id=member.id,
            channel="email",
            to_address=f"secret{n}@example.com",
            subject="Hello",
            body="Words",
            status=status,
            sent_at=NOW,
        )
        for n, (member, status) in enumerate(
            zip(members, ["delivered", "delivered", "bounced", "sent"], strict=False)
        )
    ]
    db_session.add_all(messages)
    db_session.flush()
    events = [(0, "delivered"), (1, "delivered"), (1, "unsubscribed"), (1, "unsubscribed")]
    events += [(2, "bounced"), (0, "complained")]
    db_session.add_all(
        MarketingDeliveryEvent(
            tenant_id=tenant_id,
            message_id=messages[n].id,
            channel="email",
            event_type=kind,
            occurred_at=NOW,
            provider_event_id=f"e{i}",
        )
        for i, (n, kind) in enumerate(events)
    )
    db_session.flush()


def test_exact_figures(api: Any, auth: Any, world: World, db_session: Session) -> None:
    campaign = made(api, auth, name=f"C {uuid.uuid4().hex[:8]}")
    fill(api, auth, world, db_session, campaign)
    body = report(api, auth, campaign)
    assert body["members"]["total"] == 5  # the removed one is not a member any more
    assert body["members"]["by_status"] == {
        "pending": 0,
        "sent": 3,
        "failed": 1,
        "skipped": 1,
        "removed": 1,
    }
    assert body["members"]["added_via"] == {"segment": 3, "manual": 2, "lead_capture": 0}
    assert body["members"]["skip_reasons"]["consent_unknown"] == 1
    assert body["messages"]["delivered"] == 2 and body["messages"]["bounced"] == 1
    # Two reports of one person's unsubscribe count once.
    assert body["outcomes"] == {
        "sent": 4,
        "delivered": 2,
        "bounced": 1,
        "unsubscribed": 1,
        "complained": 1,
    }
    assert body["rates"] == {"delivered": 50.0, "bounced": 25.0, "unsubscribed": 25.0}
    assert "secret" not in str(body) and "example.com" not in str(body)

    rows = ok(api.get(f"{OVERVIEW}?limit=100", headers=auth("alpha.manager")))["items"]
    row = next(r for r in rows if r["campaign_id"] == campaign["id"])
    assert row["members"] == 5
    assert (row["sent"], row["delivered"], row["bounced"], row["unsubscribed"]) == (4, 2, 1, 1)


def test_nothing_sent_means_no_rate_not_zero(api: Any, auth: Any) -> None:
    body = report(api, auth, made(api, auth, name=f"C {uuid.uuid4().hex[:8]}"))
    assert body["members"]["total"] == 0 and body["outcomes"]["sent"] == 0
    assert body["rates"] == {"delivered": None, "bounced": None, "unsubscribed": None}
    assert body["submitted_by"] is None and body["approved_by"] is None


def test_it_names_who_sent_and_approved(api: Any, auth: Any, world: World) -> None:
    approved = approve_flow(api, auth, made(api, auth, name=f"C {uuid.uuid4().hex[:8]}"))
    body = report(api, auth, approved)
    assert body["status"] == "scheduled"
    assert body["submitted_by"] == str(world.users["alpha.manager"].id)
    assert body["approved_by"] == str(world.users["alpha.manager2"].id)


def test_who_may_read_and_other_organisations(
    api: Any, auth: Any, world: World, db_session: Session
) -> None:
    campaign = made(api, auth, name=f"C {uuid.uuid4().hex[:8]}")
    fill(api, auth, world, db_session, campaign)
    url = f"{URL}/{campaign['id']}/report"
    for who in ("alpha.agent1", "alpha.support", "alpha.customer"):
        assert api.get(url, headers=auth(who)).status_code == 403
        assert api.get(OVERVIEW, headers=auth(who)).status_code == 403
    assert api.get(url).status_code == 401
    assert code_of(api.get(url, headers=auth("beta.admin"))) == (404, "campaign_not_found")
    missing = f"{URL}/{uuid.uuid4()}/report"
    assert api.get(missing, headers=auth("alpha.manager")).status_code == 404
    theirs = ok(api.get(OVERVIEW, headers=auth("beta.admin")))
    assert theirs["total"] == 0 and theirs["items"] == []


def test_the_overview_pages(api: Any, auth: Any) -> None:
    for n in range(3):
        made(api, auth, name=f"Page {n} {uuid.uuid4().hex[:6]}")
    headers = auth("alpha.manager")
    first = ok(api.get(f"{OVERVIEW}?limit=2", headers=headers))
    rest = ok(api.get(f"{OVERVIEW}?limit=2&offset=2", headers=headers))
    assert first["total"] == 3 and len(first["items"]) == 2 and len(rest["items"]) == 1
    for bad in ("?limit=101", "?limit=0", "?offset=-1"):
        assert api.get(OVERVIEW + bad, headers=headers).status_code == 422


def test_the_service_itself_refuses(world: World, db_session: Session) -> None:
    nobody = Principal(
        subject="x",
        issuer="x",
        user_type="staff",
        roles=frozenset(),
        permissions=frozenset(),
        user_id=world.users["alpha.agent1"].id,
        tenant_id=world.users["alpha.agent1"].tenant_id,
    )
    with pytest.raises(ForbiddenError):
        report_service.campaign_report(db_session, nobody, uuid.uuid4())
    with pytest.raises(ForbiddenError):
        report_service.overview(db_session, nobody, limit=1, offset=0)
