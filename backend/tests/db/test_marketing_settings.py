# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""The organisation's postal address for marketing e-mail (Sprint 4, step 1): who may read and
change it, what is accepted, version checks, tenant isolation, the audit entry, the preview, and
the rule that a campaign needs a template before it can be sent for approval."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text

from app.core.audit import AuditLog
from app.core.db import bind_tenant
from tests.db.test_marketing_api import URL, made
from tests.db.test_quotes_api import api, auth, code_of, ok, world

SETTINGS = "/api/v1/marketing/settings"
ADDRESS = "Crm Lead Pvt Ltd\n12 MG Road, Level 3\nBengaluru 560001"


def save(api: Any, auth: Any, who: str = "alpha.admin", **changes: Any) -> Any:
    body = {"postal_address": ADDRESS, "version": 0} | changes
    return api.put(SETTINGS, json=body, headers=auth(who))


# --- reading and saving -----------------------------------------------------------------------


def test_nothing_is_saved_at_first(api: Any, auth: Any) -> None:
    assert ok(api.get(SETTINGS, headers=auth("alpha.manager"))) == {
        "postal_address": None,
        "version": 0,
    }


def test_an_administrator_saves_and_managers_read_it_back(api: Any, auth: Any) -> None:
    saved = ok(save(api, auth))
    assert saved == {
        "postal_address": "Crm Lead Pvt Ltd, 12 MG Road, Level 3, Bengaluru 560001",
        "version": 1,
    }
    for who in ("alpha.manager", "alpha.manager2", "alpha.admin"):
        assert ok(api.get(SETTINGS, headers=auth(who))) == saved


def test_a_change_needs_the_version_that_was_seen(api: Any, auth: Any) -> None:
    ok(save(api, auth))
    assert code_of(save(api, auth, postal_address="9 Park Street, Kolkata 700016", version=0)) == (
        409,
        "version_conflict",
    )
    changed = ok(save(api, auth, postal_address="9 Park Street, Kolkata 700016", version=1))
    assert changed["version"] == 2


def test_saving_the_same_address_again_is_refused(api: Any, auth: Any) -> None:
    ok(save(api, auth))
    assert code_of(save(api, auth, version=1)) == (422, "invalid_marketing_settings")


# --- what is accepted -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "",
        "   ",
        "12 MG Rd",  # too short
        "x1 " * 200,  # too long
        "Visit https://example.com 12 MG Road",
        "Write to www.example.com 12 MG Road",
        "mail me@example.com 12 MG Road",
        "Main Road, Bengaluru, India",  # no number
        "560001 560001 560001",  # no letters
        "12 MG Road​ Bengaluru",  # hidden character
        "12 MG Road\x07 Bengaluru",
    ],
)
def test_an_unusable_address_is_refused(api: Any, auth: Any, address: str) -> None:
    status, code = code_of(save(api, auth, postal_address=address))
    assert status == 422
    assert ok(api.get(SETTINGS, headers=auth("alpha.manager")))["postal_address"] is None


def test_extra_fields_cannot_be_sent(api: Any, auth: Any, world: Any) -> None:
    for field, value in (
        ("tenant_id", str(uuid.uuid4())),
        ("updated_by_user_id", str(uuid.uuid4())),
        ("version_note", "x"),
    ):
        assert save(api, auth, **{field: value}).status_code == 422


# --- who may do what --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "who", ["alpha.manager", "alpha.manager2", "alpha.agent1", "alpha.support"]
)
def test_only_administrators_change_the_address(api: Any, auth: Any, who: str) -> None:
    assert code_of(save(api, auth, who))[0] == 403
    assert ok(api.get(SETTINGS, headers=auth("alpha.manager")))["postal_address"] is None


@pytest.mark.parametrize("who", ["alpha.agent1", "alpha.support", "alpha.customer"])
def test_people_who_do_not_run_campaigns_cannot_read_it(api: Any, auth: Any, who: str) -> None:
    ok(save(api, auth))
    assert code_of(api.get(SETTINGS, headers=auth(who)))[0] == 403


def test_no_token_is_refused(api: Any) -> None:
    assert api.get(SETTINGS).status_code == 401
    assert api.put(SETTINGS, json={"postal_address": ADDRESS, "version": 0}).status_code == 401


def test_another_organisation_neither_sees_nor_overwrites_it(api: Any, auth: Any) -> None:
    ok(save(api, auth))
    assert ok(api.get(SETTINGS, headers=auth("beta.admin"))) == {
        "postal_address": None,
        "version": 0,
    }
    mine = ok(save(api, auth, "beta.admin", postal_address="4 Beta Lane, Pune 411001"))
    assert mine["version"] == 1
    assert ok(api.get(SETTINGS, headers=auth("alpha.admin")))["postal_address"].startswith(
        "Crm Lead"
    )


# --- audit ------------------------------------------------------------------------------------


def test_a_save_is_audited_without_copying_the_address(
    api: Any, auth: Any, world: Any, db_session: Any
) -> None:
    ok(save(api, auth))
    tenant = world.users["alpha.admin"].tenant_id
    bind_tenant(db_session, tenant)
    rows = list(
        db_session.scalars(
            select(AuditLog).where(
                AuditLog.entity_type == "marketing_settings", AuditLog.entity_id == tenant
            )
        )
    )
    assert [r.action for r in rows] == ["marketing.settings_changed"]
    assert "MG Road" not in str(rows[0].changes)


def test_a_refused_save_writes_no_audit_row(
    api: Any, auth: Any, world: Any, db_session: Any
) -> None:
    assert code_of(save(api, auth, postal_address="no digits here at all"))[0] == 422
    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    assert (
        db_session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "marketing_settings")
        ).first()
        is None
    )


def test_the_application_role_can_never_delete_the_row(db_session: Any) -> None:
    grants = db_session.execute(
        text(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_name = 'marketing_settings' AND grantee = 'crm_app'"
        )
    ).scalars()
    assert {"DELETE", "TRUNCATE"}.isdisjoint(set(grants))


# --- the preview ------------------------------------------------------------------------------


def _template(api: Any, auth: Any) -> str:
    created: dict[str, Any] = ok(
        api.post(
            "/api/v1/communications/templates",
            json={
                "name": f"Offer {uuid.uuid4().hex[:8]}",
                "subject": "Hi",
                "body": "A short offer.",
            },
            headers=auth("alpha.manager"),
        ),
        201,
    )
    return str(created["id"])


def test_the_preview_prints_the_saved_address_in_the_footer(api: Any, auth: Any) -> None:
    item = made(api, auth, template_id=_template(api, auth))
    url = f"{URL}/{item['id']}/message-preview"
    assert "postal address - added when" in ok(api.get(url, headers=auth("alpha.manager")))["body"]
    ok(save(api, auth))
    body = ok(api.get(url, headers=auth("alpha.manager")))["body"]
    assert "12 MG Road, Level 3, Bengaluru 560001" in body
    assert "postal address - added when" not in body


# --- a template is required to send for approval ---------------------------------------------


def _ready(api: Any, auth: Any, **changes: Any) -> dict[str, Any]:
    item = made(api, auth)
    audience = ok(
        api.post(
            "/api/v1/marketing/segments",
            json={"name": f"Aud {uuid.uuid4().hex[:8]}", "conditions": {}},
            headers=auth("alpha.manager"),
        ),
        201,
    )
    body: dict[str, Any] = ok(
        api.patch(
            f"{URL}/{item['id']}",
            json={
                "version": item["version"],
                "start_date": "2026-12-30",
                "segment_id": audience["id"],
            }
            | changes,
            headers=auth("alpha.manager"),
        )
    )
    return body


def test_a_campaign_without_a_template_cannot_be_sent_for_approval(api: Any, auth: Any) -> None:
    item = _ready(api, auth)
    submit = f"{URL}/{item['id']}/submit"
    refused = api.post(submit, json={"version": item["version"]}, headers=auth("alpha.manager"))
    assert code_of(refused) == (422, "invalid_campaign")
    assert "template" in refused.json()["detail"].lower()
    unchanged = ok(api.get(f"{URL}/{item['id']}", headers=auth("alpha.manager")))
    assert unchanged["status"] == "draft" and unchanged["version"] == item["version"]


def test_with_a_template_it_goes_and_its_words_are_frozen(api: Any, auth: Any) -> None:
    item = _ready(api, auth, template_id=_template(api, auth))
    sent = ok(
        api.post(
            f"{URL}/{item['id']}/submit",
            json={"version": item["version"]},
            headers=auth("alpha.manager"),
        )
    )
    assert sent["status"] == "pending_approval"
    preview = ok(api.get(f"{URL}/{item['id']}/message-preview", headers=auth("alpha.manager")))
    assert preview["frozen"] is True
