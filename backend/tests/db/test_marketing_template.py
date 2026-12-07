# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""A campaign's e-mail template (MK4b): only an active template of the organisation can be chosen,
it can change only while the campaign is a draft or scheduled, a scheduled campaign goes back to
draft when it changes, sales agents never see it, and the database refuses a foreign template."""

import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.db import bind_tenant
from tests.db.test_marketing_api import URL, create, made, moved
from tests.db.test_quotes_api import api, auth, code_of, ok, world

TEMPLATES = "/api/v1/communications/templates"


def template(api: Any, auth: Any, who: str = "alpha.manager") -> dict[str, Any]:
    body: dict[str, Any] = ok(
        api.post(
            TEMPLATES,
            json={
                "name": f"Offer {uuid.uuid4().hex[:8]}",
                "subject": "Hello {{recipient.first_name}}",
                "body": "A short offer.",
            },
            headers=auth(who),
        ),
        201,
    )
    return body


def test_choose_a_template_on_create_and_read_it_back(api: Any, auth: Any) -> None:
    chosen = template(api, auth)
    item = made(api, auth, template_id=chosen["id"])
    assert item["template_id"] == chosen["id"]
    assert item["template_name"] == chosen["name"]
    assert item["template_inactive"] is False
    again = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert again["template_name"] == chosen["name"]


def test_a_made_up_template_is_refused(api: Any, auth: Any) -> None:
    response = create(api, auth, template_id=str(uuid.uuid4()))
    assert code_of(response) == (422, "template_not_available")


def test_an_inactive_template_cannot_be_chosen(api: Any, auth: Any) -> None:
    chosen = template(api, auth)
    ok(
        api.patch(
            f"{TEMPLATES}/{chosen['id']}",
            json={"version": chosen["version"], "is_active": False},
            headers=auth("alpha.manager"),
        )
    )
    response = create(api, auth, template_id=chosen["id"])
    assert code_of(response) == (422, "template_not_available")


def test_another_organisations_template_looks_like_a_made_up_one(api: Any, auth: Any) -> None:
    foreign = template(api, auth, "beta.admin")
    response = create(api, auth, template_id=foreign["id"])
    assert code_of(response) == (422, "template_not_available")


def test_change_and_clear_the_template_while_draft(api: Any, auth: Any) -> None:
    first, second = template(api, auth), template(api, auth)
    item = made(api, auth, template_id=first["id"])
    item = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], "template_id": second["id"]},
            headers=auth("alpha.manager"),
        )
    )
    assert item["template_id"] == second["id"]
    item = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], "clear": ["template_id"]},
            headers=auth("alpha.manager"),
        )
    )
    assert item["template_id"] is None
    assert item["template_name"] is None


def test_the_template_is_locked_once_the_campaign_runs(api: Any, auth: Any) -> None:
    first, second = template(api, auth), template(api, auth)
    item = moved(api, auth, made(api, auth, template_id=first["id"]), "active")
    response = api.patch(
        f"{URL}/{item['id']}",
        json={"version": item["version"], "template_id": second["id"]},
        headers=auth("alpha.manager"),
    )
    assert response.status_code == 409
    current = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert current["template_id"] == first["id"]


def test_changing_the_template_of_a_scheduled_campaign_sends_it_back_to_draft(
    api: Any, auth: Any
) -> None:
    first, second = template(api, auth), template(api, auth)
    item = moved(api, auth, made(api, auth, template_id=first["id"]), "scheduled")
    changed = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={"version": item["version"], "template_id": second["id"]},
            headers=auth("alpha.manager"),
        )
    )
    assert changed["status"] == "draft"
    assert changed["template_id"] == second["id"]


def test_a_deactivated_template_stays_on_the_campaign_and_is_flagged(api: Any, auth: Any) -> None:
    chosen = template(api, auth)
    item = made(api, auth, template_id=chosen["id"])
    ok(
        api.patch(
            f"{TEMPLATES}/{chosen['id']}",
            json={"version": chosen["version"], "is_active": False},
            headers=auth("alpha.manager"),
        )
    )
    current = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert current["template_id"] == chosen["id"]
    assert current["template_inactive"] is True


def test_an_agent_never_sees_the_template(api: Any, auth: Any) -> None:
    chosen = template(api, auth)
    item = made(api, auth, template_id=chosen["id"])
    # Agents see only active campaigns, so look at the list as an agent: nothing of this one, and
    # no template fields anywhere.
    page = ok(api.get(URL, headers=auth("alpha.agent1")))
    for row in page["items"]:
        assert row["template_id"] is None
        assert row["template_name"] is None
    assert item["id"] not in {row["id"] for row in page["items"]}


def test_an_agent_cannot_choose_a_template(api: Any, auth: Any) -> None:
    chosen = template(api, auth)
    response = api.post(
        URL, json={"name": "By an agent", "template_id": chosen["id"]}, headers=auth("alpha.agent1")
    )
    assert response.status_code == 403


def test_the_database_refuses_another_organisations_template(
    world: Any, api: Any, auth: Any, db_session: Any
) -> None:
    foreign = template(api, auth, "beta.admin")
    item = made(api, auth)
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE campaigns SET template_id = :t WHERE id = :c"),
            {"t": foreign["id"], "c": item["id"]},
        )
