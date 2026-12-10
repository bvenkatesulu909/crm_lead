# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Row-level security on the marketing tables, seen as the real application role (MKT-308).

The API's data is read straight from PostgreSQL by a session that runs as ``crm_app`` - the role
the running API uses, with no bypass right. The rows come from real API calls (a campaign, a
segment, a member, a consent answer), not from hand-built fixtures, so the whole chain is proved:
another organisation sees nothing, no organisation at all sees nothing, a forged organisation on
an insert is refused, and nothing in the marketing tables can be deleted."""

import uuid
from typing import Any

import pytest
from sqlalchemy import delete, func, select, table, text
from sqlalchemy.exc import DBAPIError

from app.core.db import bind_tenant, clear_tenant
from app.modules.marketing.models import Campaign
from tests.db.test_marketing_api import URL, made
from tests.db.test_marketing_members import contact
from tests.db.test_quotes_api import api, auth, ok, world

TABLES = [
    "campaigns",
    "segments",
    "campaign_members",
    "marketing_messages",
    "marketing_delivery_events",
    "communication_consents",
    "email_suppressions",
]


def _count(session: Any, name: str) -> int:
    return int(session.execute(select(func.count()).select_from(table(name))).scalar_one())


@pytest.fixture
def alpha_rows(api: Any, auth: Any) -> dict[str, str]:
    """A campaign, a segment, a member and a consent answer, all made through the real API."""
    campaign = made(api, auth, "alpha.manager")
    audience = ok(
        api.post(
            "/api/v1/marketing/segments",
            json={"name": f"Aud {uuid.uuid4().hex[:8]}", "conditions": {}},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    person = ok(
        api.post(
            "/api/v1/contacts",
            json={
                "first_name": "Asha",
                "last_name": f"Rao {uuid.uuid4().hex[:6]}",
                "email": f"{uuid.uuid4().hex}@example.com",
                "email_consent": "granted",
            },
            headers=auth("alpha.manager"),
        ),
        201,
    )
    ok(
        api.post(
            f"{URL}/{campaign['id']}/members",
            json={"contact_ids": [person["id"]]},
            headers=auth("alpha.manager"),
        )
    )
    return {"campaign": campaign["id"], "segment": audience["id"], "contact": person["id"]}


def test_the_application_role_has_no_way_around_row_level_security(db_session: Any) -> None:
    role = db_session.execute(
        text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
    ).one()
    assert (role.rolsuper, role.rolbypassrls) == (False, False)


def test_only_the_owning_organisation_sees_what_the_api_stored(
    world: Any, db_session: Any, alpha_rows: dict[str, str]
) -> None:
    alpha, beta = world.users["alpha.admin"].tenant_id, world.users["beta.admin"].tenant_id
    bind_tenant(db_session, alpha)
    seen = {t: _count(db_session, t) for t in ("campaigns", "segments", "campaign_members")}
    assert all(n >= 1 for n in seen.values()), seen
    assert _count(db_session, "communication_consents") >= 1
    bind_tenant(db_session, beta)
    assert {t: _count(db_session, t) for t in TABLES if t != "email_suppressions"} == {
        t: 0 for t in TABLES if t != "email_suppressions"
    }
    clear_tenant(db_session)
    for name in TABLES:
        assert _count(db_session, name) == 0, f"{name} readable without a tenant"


def test_another_organisation_cannot_change_a_row_even_by_its_id(
    world: Any, db_session: Any, alpha_rows: dict[str, str]
) -> None:
    bind_tenant(db_session, world.users["beta.admin"].tenant_id)
    changed = db_session.execute(
        text("UPDATE campaigns SET name = 'taken' WHERE id = :id"),
        {"id": uuid.UUID(alpha_rows["campaign"])},
    ).rowcount
    archived = db_session.execute(
        text("UPDATE segments SET archived_at = now() WHERE id = :id"),
        {"id": uuid.UUID(alpha_rows["segment"])},
    ).rowcount
    assert (changed, archived) == (0, 0)
    db_session.rollback()


def test_a_forged_organisation_on_an_insert_is_refused(world: Any, db_session: Any) -> None:
    alpha, beta = world.users["alpha.admin"], world.users["beta.admin"]
    bind_tenant(db_session, alpha.tenant_id)
    db_session.add(
        Campaign(
            tenant_id=beta.tenant_id,
            created_by=alpha.id,
            name=f"Forged {uuid.uuid4().hex[:6]}",
            channel="email",
        )
    )
    with pytest.raises(DBAPIError):
        db_session.flush()
    db_session.rollback()


# Delivery events are left out on purpose: they may be deleted once they are a year old (a row
# trigger enforces that, so an empty table cannot show it); test_marketing_foundation_schema.py
# proves a young event cannot be deleted.
NEVER_DELETED = [t for t in TABLES if t != "marketing_delivery_events"]


@pytest.mark.parametrize("name", NEVER_DELETED)
def test_nothing_in_the_marketing_tables_can_be_deleted(
    world: Any, db_session: Any, alpha_rows: dict[str, str], name: str
) -> None:
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    before = _count(db_session, name)
    with pytest.raises(DBAPIError):
        db_session.execute(delete(table(name)))
    db_session.rollback()
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    assert _count(db_session, name) == before
