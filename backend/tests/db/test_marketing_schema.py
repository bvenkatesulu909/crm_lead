"""Marketing campaigns, database layer (migration 0088).

The table rules are enforced by PostgreSQL itself, so these tests go straight to the database as
the restricted crm_app role (the one the API uses). Setup data is built as crm_owner.
"""

# ruff: noqa: F811 - the imported world fixture is used as a test parameter

from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.db import bind_tenant, clear_tenant
from app.modules.marketing.models import Campaign
from tests.db.test_quotes_api import world  # noqa: F401


def _campaign(world, tenant: str = "alpha", **values: Any) -> Campaign:
    base: dict[str, Any] = {
        "tenant_id": world.users[f"{tenant}.admin"].tenant_id,
        "created_by": world.users[f"{tenant}.admin"].id,
        "name": "Diwali offer",
        "channel": "email",
    }
    base.update(values)
    return Campaign(**base)


def _insert(world, db_session: Session, tenant: str = "alpha", **values: Any) -> Campaign:
    bind_tenant(db_session, world.users[f"{tenant}.admin"].tenant_id)
    campaign = _campaign(world, tenant, **values)
    db_session.add(campaign)
    db_session.flush()
    return campaign


def test_a_new_campaign_gets_sensible_defaults(world, db_session) -> None:
    campaign = _insert(world, db_session)
    db_session.refresh(campaign)
    assert campaign.status == "draft"
    assert campaign.version == 1
    assert campaign.description is None
    assert campaign.archived_at is None
    assert campaign.created_at is not None and campaign.updated_at is not None


@pytest.mark.parametrize(
    "values, rule",
    [
        ({"name": ""}, "name_length"),
        ({"description": "x" * 2001}, "description_length"),
        ({"channel": "E-mail"}, "channel_shape"),
        ({"channel": "x"}, "channel_shape"),
        ({"channel": "mail2"}, "channel_shape"),
        ({"status": "deleted"}, "status_allowed"),
        ({"start_date": date(2026, 12, 2), "end_date": date(2026, 12, 1)}, "dates_in_order"),
        ({"status": "archived"}, "archived_at_matches_status"),
        ({"archived_at": datetime(2026, 1, 1, tzinfo=UTC)}, "archived_at_matches_status"),
    ],
)
def test_the_database_refuses_broken_campaigns(world, db_session, values, rule) -> None:
    with pytest.raises(IntegrityError, match=rule):
        _insert(world, db_session, **values)


def test_over_long_name_and_channel_are_refused_by_the_column_size(world, db_session) -> None:
    from sqlalchemy.exc import DataError

    with pytest.raises(DataError):
        _insert(world, db_session, name="x" * 121)
    db_session.rollback()
    with pytest.raises(DataError):
        _insert(world, db_session, channel="a" * 31)


def test_a_future_channel_needs_no_migration(world, db_session) -> None:
    # The database checks only the code's shape; which channels exist is application code.
    for index, channel in enumerate(("sms", "whatsapp", "social_media", "push_notice")):
        _insert(world, db_session, name=f"Channel {index}", channel=channel)


def test_a_name_is_unique_per_organisation_ignoring_capitals(world, db_session) -> None:
    _insert(world, db_session, name="Spring Sale")
    with pytest.raises(IntegrityError, match="uq_campaigns_tenant_name_live"):
        _insert(world, db_session, name="spring sale")


def test_two_organisations_may_use_the_same_name(world, db_session) -> None:
    _insert(world, db_session, name="Spring Sale")
    _insert(world, db_session, tenant="beta", name="Spring Sale")


def test_an_archived_name_can_be_used_again(world, db_session) -> None:
    _insert(
        world,
        db_session,
        name="Spring Sale",
        status="archived",
        archived_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    _insert(world, db_session, name="Spring Sale")


def test_the_creator_must_belong_to_the_same_organisation(world, db_session) -> None:
    with pytest.raises(IntegrityError, match="fk_campaigns_tenant_id_created_by_users"):
        _insert(world, db_session, created_by=world.users["beta.admin"].id)


def test_row_level_security_hides_other_organisations(world, db_session) -> None:
    _insert(world, db_session, name="Alpha only")
    bind_tenant(db_session, world.users["beta.admin"].tenant_id)
    assert db_session.scalars(select(Campaign)).all() == []
    clear_tenant(db_session)
    assert db_session.scalars(select(Campaign)).all() == []  # no tenant bound: nothing at all


def test_a_campaign_cannot_be_written_into_another_organisation(world, db_session) -> None:
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    db_session.add(_campaign(world, "beta"))
    with pytest.raises((DBAPIError, ProgrammingError)):
        db_session.flush()


def test_row_level_security_is_enabled_and_forced(world, db_session) -> None:
    row = db_session.execute(
        text("select relrowsecurity, relforcerowsecurity from pg_class where relname = 'campaigns'")
    ).one()
    assert tuple(row) == (True, True)
    policies = db_session.execute(
        text("select policyname from pg_policies where tablename = 'campaigns'")
    ).scalars()
    assert list(policies) == ["campaigns_tenant_isolation"]


def test_the_application_role_cannot_delete_or_truncate(world, db_session) -> None:
    campaign = _insert(world, db_session)
    for statement in ("delete from campaigns where id = :id", "truncate campaigns"):
        nested = db_session.begin_nested()
        with pytest.raises(ProgrammingError, match="permission denied"):
            db_session.execute(text(statement), {"id": campaign.id})
        nested.rollback()


def test_the_application_role_can_still_update_a_campaign(world, db_session) -> None:
    campaign = _insert(world, db_session)
    campaign.name = "Renamed"
    db_session.flush()
    assert db_session.get(Campaign, campaign.id).name == "Renamed"
