# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""The approved words of a campaign cannot change afterwards, and can be previewed (MKT-305)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from tests.db.test_marketing_api import URL, made
from tests.db.test_quotes_api import api, auth, code_of, ok, world

TEMPLATES = "/api/v1/communications/templates"
SUBJECT = "Hello {{recipient.first_name}}"
BODY = "From {{ sender.name }} at {{organisation.name}} to {{recipient.company}}. First words."


def template(api: Any, auth: Any, who: str = "alpha.manager") -> dict[str, Any]:
    body = {"name": f"T {uuid.uuid4().hex[:8]}", "subject": SUBJECT, "body": BODY}
    created: dict[str, Any] = ok(api.post(TEMPLATES, json=body, headers=auth(who)), 201)
    return created


def edit(api: Any, auth: Any, item: dict[str, Any], **changes: Any) -> None:
    url = f"{TEMPLATES}/{item['id']}"
    body = {"version": item["version"], **changes}
    ok(api.patch(url, json=body, headers=auth("alpha.manager")))


def campaign(api: Any, auth: Any, **changes: Any) -> dict[str, Any]:
    body = {"name": f"S {uuid.uuid4().hex[:8]}", "conditions": {}}
    segments = "/api/v1/marketing/segments"
    segment = ok(api.post(segments, json=body, headers=auth("alpha.manager")), 201)
    start = (date.today() + timedelta(days=3)).isoformat()
    return made(
        api,
        auth,
        name=f"C {uuid.uuid4().hex[:8]}",
        segment_id=segment["id"],
        start_date=start,
        **changes,
    )


def act(api: Any, auth: Any, item: dict[str, Any], action: str, who: str, **extra: Any) -> Any:
    url = f"{URL}/{item['id']}/{action}"
    return api.post(url, json={"version": item["version"], **extra}, headers=auth(who))


def preview(
    api: Any, auth: Any, item: dict[str, Any], who: str = "alpha.manager", query: str = ""
) -> Any:
    return api.get(f"{URL}/{item['id']}/message-preview{query}", headers=auth(who))


def submitted(api: Any, auth: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    words = template(api, auth)
    item = campaign(api, auth, template_id=words["id"])
    return ok(act(api, auth, item, "submit", "alpha.manager")), words


def test_template_edits_do_not_change_what_was_submitted(api: Any, auth: Any) -> None:
    item, words = submitted(api, auth)
    edit(api, auth, words, subject="Changed", body="Different words.", is_active=False)
    seen = ok(preview(api, auth, item, "alpha.manager2"))
    assert seen["frozen"] is True
    assert seen["subject"] == "Hello Ada"
    assert "First words." in seen["body"] and "Different" not in seen["body"]
    approved = ok(act(api, auth, item, "approve", "alpha.manager2"))
    assert ok(preview(api, auth, approved))["subject"] == "Hello Ada"


def test_preview_has_sender_organisation_and_footer(api: Any, auth: Any) -> None:
    item, _ = submitted(api, auth)
    # The sender is who sent it for approval, whoever looks.
    mine = ok(preview(api, auth, item, "alpha.manager"))
    theirs = ok(preview(api, auth, item, "alpha.manager2"))
    assert mine["body"] == theirs["body"]
    assert "{{" not in mine["body"]
    assert "Unsubscribe: https://example.invalid/" in mine["body"]
    assert "postal address" in mine["body"]


def test_draft_shows_the_live_template_and_reject_forgets_the_copy(api: Any, auth: Any) -> None:
    item, words = submitted(api, auth)
    edit(api, auth, words, body="Second words.")
    rejected = ok(act(api, auth, item, "reject", "alpha.manager2", note="Reword it"))
    seen = ok(preview(api, auth, rejected))
    assert seen["frozen"] is False and "Second words." in seen["body"]


def test_changing_a_scheduled_campaign_forgets_the_copy(api: Any, auth: Any) -> None:
    item, words = submitted(api, auth)
    approved = ok(act(api, auth, item, "approve", "alpha.manager2"))
    edit(api, auth, words, body="Second words.")
    changed = ok(
        api.patch(
            f"{URL}/{approved['id']}",
            json={"version": approved["version"], "description": "new"},
            headers=auth("alpha.manager"),
        )
    )
    assert changed["status"] == "draft"
    assert ok(preview(api, auth, changed))["frozen"] is False


def test_an_inactive_template_cannot_be_submitted(api: Any, auth: Any) -> None:
    words = template(api, auth)
    item = campaign(api, auth, template_id=words["id"])
    edit(api, auth, words, is_active=False)
    response = act(api, auth, item, "submit", "alpha.manager")
    assert code_of(response) == (422, "template_not_available")


def test_a_template_is_required_to_send_for_approval(api: Any, auth: Any) -> None:
    # Since Sprint 4 the words are always frozen at this step (older campaigns may have none).
    item = campaign(api, auth)
    assert code_of(act(api, auth, item, "submit", "alpha.manager")) == (422, "invalid_campaign")


def test_preview_for_a_contact(api: Any, auth: Any) -> None:
    item, _ = submitted(api, auth)
    company = ok(
        api.post("/api/v1/accounts", json={"name": "Preview Co"}, headers=auth("alpha.manager")),
        201,
    )
    person = {"first_name": "Ravi", "last_name": "K", "account_id": company["id"]}
    contact = ok(api.post("/api/v1/contacts", json=person, headers=auth("alpha.manager")), 201)
    seen = ok(preview(api, auth, item, query=f"?contact_id={contact['id']}"))
    assert seen["subject"] == "Hello Ravi" and "Preview Co" in seen["body"]


def test_who_may_preview(api: Any, auth: Any) -> None:
    item, _ = submitted(api, auth)
    for who in ("alpha.agent1", "alpha.support", "alpha.customer"):
        assert preview(api, auth, item, who).status_code == 403
    assert api.get(f"{URL}/{item['id']}/message-preview").status_code == 401
    assert code_of(preview(api, auth, item, "beta.admin")) == (404, "campaign_not_found")
    theirs = ok(
        api.post(
            "/api/v1/contacts",
            json={"first_name": "B", "last_name": "B"},
            headers=auth("beta.admin"),
        ),
        201,
    )
    for contact_id in (theirs["id"], str(uuid.uuid4())):
        response = preview(api, auth, item, query=f"?contact_id={contact_id}")
        assert response.status_code == 404


def test_the_audit_says_frozen_without_the_words(api: Any, auth: Any, db_session: Session) -> None:
    item, _ = submitted(api, auth)
    row = db_session.scalars(
        select(AuditLog).where(
            AuditLog.action == "campaign.submitted", AuditLog.entity_id == uuid.UUID(item["id"])
        )
    ).one()
    assert row.changes["message_frozen"] is True
    assert "First words" not in str(row.changes)
