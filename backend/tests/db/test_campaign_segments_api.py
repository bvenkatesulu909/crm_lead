# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Attaching an audience segment to a campaign (Marketing Sprint 2c), through the real API:
attach, change, detach; what is refused; what sales agents never see; the filter; tenant isolation;
audit entries; the database's own rule about other organisations' segments."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.core.db import bind_tenant
from app.modules.marketing.models import Campaign, Segment
from tests.db.test_marketing_api import URL, create, made, move, moved
from tests.db.test_quotes_api import api, auth, code_of, ok, world

SEGMENTS = "/api/v1/marketing/segments"


def segment(api: Any, auth: Any, who: str = "alpha.manager", name: str = "Dutch speakers") -> Any:
    body: dict[str, Any] = ok(
        api.post(
            SEGMENTS,
            json={"name": name, "conditions": {"preferred_languages": ["nl"]}},
            headers=auth(who),
        ),
        201,
    )
    return body


def archive(api: Any, auth: Any, seg: dict[str, Any], who: str = "alpha.manager") -> None:
    ok(
        api.post(
            f"{SEGMENTS}/{seg['id']}/archive",
            json={"version": seg["version"]},
            headers=auth(who),
        )
    )


def patch(
    api: Any, auth: Any, item: dict[str, Any], who: str = "alpha.manager", **body: Any
) -> Any:
    return api.patch(
        f"{URL}/{item['id']}", json={"version": item["version"], **body}, headers=auth(who)
    )


# --- attach, change, detach ------------------------------------------------------------------


def test_a_campaign_is_created_with_a_segment(api, auth) -> None:
    seg = segment(api, auth)
    item = made(api, auth, segment_id=seg["id"])
    assert item["segment_id"] == seg["id"]
    assert item["segment_name"] == "Dutch speakers" and item["segment_archived"] is False
    got = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert got["segment_id"] == seg["id"] and got["segment_name"] == "Dutch speakers"
    listed = ok(api.get(URL, headers=auth("alpha.admin")))["items"][0]
    assert listed["segment_name"] == "Dutch speakers"


def test_a_campaign_without_a_segment_has_empty_fields(api, auth) -> None:
    item = made(api, auth)
    assert item["segment_id"] is None and item["segment_name"] is None
    assert item["segment_archived"] is False


def test_attach_change_and_detach_with_an_update(api, auth) -> None:
    one, two = segment(api, auth, name="One"), segment(api, auth, name="Two")
    item = made(api, auth)
    item = ok(patch(api, auth, item, segment_id=one["id"]))
    assert item["segment_name"] == "One" and item["version"] == 2
    item = ok(patch(api, auth, item, segment_id=two["id"]))
    assert item["segment_name"] == "Two"
    item = ok(patch(api, auth, item, clear=["segment_id"]))
    assert item["segment_id"] is None and item["segment_name"] is None


def test_setting_and_clearing_the_same_field_is_refused(api, auth) -> None:
    seg = segment(api, auth)
    item = made(api, auth, segment_id=seg["id"])
    assert code_of(patch(api, auth, item, segment_id=seg["id"], clear=["segment_id"])) == (
        422,
        "invalid_campaign",
    )


# --- what is refused -------------------------------------------------------------------------


def test_a_made_up_archived_or_foreign_segment_is_refused_the_same_way(api, auth) -> None:
    archived = segment(api, auth, name="Old")
    archive(api, auth, archived)
    foreign = segment(api, auth, "beta.admin", name="Beta only")
    for bad in (str(uuid.uuid4()), archived["id"], foreign["id"]):
        assert code_of(create(api, auth, segment_id=bad)) == (422, "segment_not_available")
    item = made(api, auth)
    for bad in (str(uuid.uuid4()), archived["id"], foreign["id"]):
        assert code_of(patch(api, auth, item, segment_id=bad)) == (422, "segment_not_available")
    # Nothing was created or changed by the refusals.
    assert ok(api.get(URL, headers=auth("alpha.manager")))["total"] == 1
    assert ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))["version"] == 1


def test_a_malformed_segment_id_is_a_validation_error(api, auth) -> None:
    assert code_of(create(api, auth, segment_id="not-an-id"))[0] == 422


@pytest.mark.parametrize("status", ["active", "paused"])
def test_the_audience_cannot_change_while_the_campaign_runs(api, auth, status) -> None:
    seg, other = segment(api, auth), segment(api, auth, name="Other")
    item = made(api, auth, segment_id=seg["id"])
    item = moved(api, auth, item, "active")
    if status == "paused":
        item = moved(api, auth, item, "paused")
    for body in ({"segment_id": other["id"]}, {"clear": ["segment_id"]}):
        assert code_of(patch(api, auth, item, **body)) == (409, "campaign_not_editable")
    # Other details can still change; the audience stays.
    changed = ok(patch(api, auth, item, name="Renamed while running"))
    assert changed["segment_name"] == "Dutch speakers"


def test_a_scheduled_campaign_may_still_change_its_audience(api, auth) -> None:
    seg, other = segment(api, auth), segment(api, auth, name="Other")
    item = made(api, auth, segment_id=seg["id"], start_date="2026-12-20")
    item = moved(api, auth, item, "scheduled")
    assert ok(patch(api, auth, item, segment_id=other["id"]))["segment_name"] == "Other"


# --- a segment that is archived later --------------------------------------------------------


def test_an_archived_segment_stays_on_the_campaign_which_says_so(api, auth) -> None:
    seg, other = segment(api, auth), segment(api, auth, name="Other")
    item = made(api, auth, segment_id=seg["id"])
    archive(api, auth, seg)
    kept = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert kept["segment_id"] == seg["id"] and kept["segment_archived"] is True
    # An unrelated change does not need the segment to be live.
    renamed = ok(patch(api, auth, kept, name="Renamed"))
    assert renamed["segment_id"] == seg["id"] and renamed["segment_archived"] is True
    # Moving to another live segment, or to none, is allowed.
    assert ok(patch(api, auth, renamed, segment_id=other["id"]))["segment_archived"] is False


# --- what sales agents see -------------------------------------------------------------------


def test_agents_never_see_which_segment_a_campaign_uses(api, auth) -> None:
    seg = segment(api, auth, name="Secret VIP buyers")
    item = moved(api, auth, made(api, auth, segment_id=seg["id"]), "active")
    got = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.agent1")))
    assert got["segment_id"] is None and got["segment_name"] is None
    assert got["segment_archived"] is False
    listed = ok(api.get(URL, headers=auth("alpha.agent1")))["items"][0]
    assert listed["segment_id"] is None and listed["segment_name"] is None
    assert "Secret VIP buyers" not in str(listed) + str(got)


def test_agents_cannot_attach_or_filter_by_a_segment(api, auth) -> None:
    seg = segment(api, auth)
    item = moved(api, auth, made(api, auth, name="With"), "active")
    moved(api, auth, made(api, auth, name="Other", segment_id=seg["id"]), "active")
    assert code_of(create(api, auth, "alpha.agent1", segment_id=seg["id"]))[0] == 403
    assert code_of(patch(api, auth, item, "alpha.agent1", segment_id=seg["id"]))[0] == 403
    # The filter is ignored for agents: they get every active campaign, not a probe of links.
    page = ok(api.get(f"{URL}?segment_id={seg['id']}", headers=auth("alpha.agent1")))
    assert page["total"] == 2
    page = ok(api.get(f"{URL}?segment_id={uuid.uuid4()}", headers=auth("alpha.agent1")))
    assert page["total"] == 2


# --- the filter ------------------------------------------------------------------------------


def test_managers_can_list_the_campaigns_that_use_a_segment(api, auth) -> None:
    one, two = segment(api, auth, name="One"), segment(api, auth, name="Two")
    a = made(api, auth, name="A", segment_id=one["id"])
    made(api, auth, name="B", segment_id=two["id"])
    made(api, auth, name="C")
    for who in ("alpha.manager", "alpha.admin"):
        page = ok(api.get(f"{URL}?segment_id={one['id']}", headers=auth(who)))
        assert [c["id"] for c in page["items"]] == [a["id"]] and page["total"] == 1
    assert (
        ok(api.get(f"{URL}?segment_id={uuid.uuid4()}", headers=auth("alpha.manager")))["total"] == 0
    )
    assert code_of(api.get(f"{URL}?segment_id=nope", headers=auth("alpha.manager")))[0] == 422


# --- tenant isolation and audit --------------------------------------------------------------


def test_another_organisation_sees_neither_the_campaign_nor_its_segment(api, auth) -> None:
    seg = segment(api, auth)
    item = made(api, auth, segment_id=seg["id"])
    assert ok(api.get(URL, headers=auth("beta.admin")))["items"] == []
    assert code_of(api.get(f"{URL}/{item['id']}", headers=auth("beta.admin")))[0] == 404
    assert ok(api.get(f"{URL}?segment_id={seg['id']}", headers=auth("beta.admin")))["total"] == 0


def test_attaching_and_detaching_are_audited(api, auth, world, db_session) -> None:
    seg = segment(api, auth)
    item = made(api, auth, segment_id=seg["id"])
    item = ok(patch(api, auth, item, clear=["segment_id"]))
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    rows = list(
        db_session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "campaign", AuditLog.entity_id == uuid.UUID(item["id"]))
            .order_by(AuditLog.seq)
        )
    )
    assert [r.action for r in rows] == ["campaign.created", "campaign.updated"]
    assert rows[0].changes["segment_id"] == seg["id"]
    assert rows[1].changes["fields"] == ["segment_id"]
    assert rows[1].changes["segment_id"] == {"old": seg["id"], "new": None}


# --- the database's own rule -----------------------------------------------------------------


def _segment_row(world: Any, tenant: str, name: str) -> Segment:
    admin = world.users[f"{tenant}.admin"]
    return Segment(tenant_id=admin.tenant_id, created_by=admin.id, name=name, conditions={})


def test_the_database_refuses_a_segment_of_another_organisation(world, db_session: Session) -> None:
    bind_tenant(db_session, world.users["beta.admin"].tenant_id)
    foreign = _segment_row(world, "beta", "Beta only")
    db_session.add(foreign)
    db_session.flush()
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    alpha = world.users["alpha.admin"]
    db_session.add(
        Campaign(
            tenant_id=alpha.tenant_id,
            created_by=alpha.id,
            name="Crossed",
            channel="email",
            segment_id=foreign.id,
        )
    )
    with pytest.raises(IntegrityError, match="fk_campaigns_tenant_id_segment_id_segments"):
        db_session.flush()


def test_the_database_accepts_the_organisations_own_segment_and_none(
    world, db_session: Session
) -> None:
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    own = _segment_row(world, "alpha", "Alpha own")
    db_session.add(own)
    db_session.flush()
    alpha = world.users["alpha.admin"]
    for name, segment_id in (("With", own.id), ("Without", None)):
        db_session.add(
            Campaign(
                tenant_id=alpha.tenant_id,
                created_by=alpha.id,
                name=name,
                channel="email",
                segment_id=segment_id,
            )
        )
    db_session.flush()
