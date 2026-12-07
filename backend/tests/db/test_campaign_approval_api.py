# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""Campaign approval (Marketing MK3): a manager sends a draft for approval, a DIFFERENT sales
manager approves or rejects it; nothing reaches 'scheduled' or 'active' any other way."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.audit import AuditLog
from app.core.db import bind_tenant
from tests.db.test_marketing_api import (
    URL,
    _ready_for_approval,
    approve_flow,
    made,
    move,
    moved,
)
from tests.db.test_quotes_api import api, auth, code_of, ok, world


def post(api: Any, auth: Any, item: dict[str, Any], action: str, who: str, **extra: Any) -> Any:
    return api.post(
        f"{URL}/{item['id']}/{action}",
        json={"version": item["version"], **extra},
        headers=auth(who),
    )


def waiting(api: Any, auth: Any, **changes: Any) -> dict[str, Any]:
    item = _ready_for_approval(api, auth, made(api, auth, **changes))
    body: dict[str, Any] = ok(post(api, auth, item, "submit", "alpha.manager"))
    return body


def get(api: Any, auth: Any, item: dict[str, Any], who: str = "alpha.manager") -> dict[str, Any]:
    body: dict[str, Any] = ok(api.get(f"{URL}/{item['id']}", headers=auth(who)))
    return body


# --- happy path ------------------------------------------------------------------------------


def test_submit_then_a_different_manager_approves(api, auth, world) -> None:
    item = waiting(api, auth)
    assert item["status"] == "pending_approval"
    assert item["submitted_by"] == str(world.users["alpha.manager"].id)
    assert item["submitted_at"] is not None and item["approved_by"] is None

    approved = ok(post(api, auth, item, "approve", "alpha.manager2"))
    assert approved["status"] == "scheduled"
    assert approved["approved_by"] == str(world.users["alpha.manager2"].id)
    assert approved["approved_at"] is not None
    assert approved["version"] == item["version"] + 1
    # An approved campaign can start by a plain move.
    assert moved(api, auth, approved, "active")["status"] == "active"


def test_a_rejection_goes_back_to_draft_with_its_reason(api, auth) -> None:
    item = waiting(api, auth)
    back = ok(post(api, auth, item, "reject", "alpha.manager2", note="  Wrong audience  "))
    assert back["status"] == "draft"
    assert back["decision_note"] == "Wrong audience"
    assert back["submitted_by"] is None and back["approved_by"] is None
    # Sending it again clears the old reason.
    again = ok(post(api, auth, back, "submit", "alpha.manager"))
    assert again["decision_note"] is None and again["status"] == "pending_approval"


def test_withdrawing_goes_back_to_draft(api, auth) -> None:
    item = waiting(api, auth)
    back = moved(api, auth, item, "draft")
    assert back["status"] == "draft" and back["submitted_by"] is None


# --- who may do what -------------------------------------------------------------------------


def test_nobody_approves_what_they_sent_themselves(api, auth) -> None:
    item = waiting(api, auth)
    assert code_of(post(api, auth, item, "approve", "alpha.manager"))[0] == 403
    assert get(api, auth, item)["status"] == "pending_approval"
    # Rejecting is allowed for an approver (it only sends the campaign back).
    sent_back = ok(post(api, auth, item, "reject", "alpha.manager", note="Not ready"))
    assert sent_back["status"] == "draft"


@pytest.mark.parametrize("who", ["alpha.admin", "alpha.agent1", "alpha.support", "alpha.customer"])
def test_only_sales_managers_decide(api, auth, who) -> None:
    item = waiting(api, auth)
    assert code_of(post(api, auth, item, "approve", who))[0] == 403
    assert code_of(post(api, auth, item, "reject", who, note="No"))[0] == 403
    assert get(api, auth, item)["status"] == "pending_approval"


@pytest.mark.parametrize("who", ["alpha.agent1", "alpha.support", "alpha.customer"])
def test_only_people_who_run_campaigns_can_submit(api, auth, who) -> None:
    item = _ready_for_approval(api, auth, made(api, auth))
    assert code_of(post(api, auth, item, "submit", who))[0] == 403


def test_a_reason_is_required_to_reject(api, auth) -> None:
    item = waiting(api, auth)
    for note in (None, "", "   ", "bad​text"):
        extra = {} if note is None else {"note": note}
        assert code_of(post(api, auth, item, "reject", "alpha.manager2", **extra)) == (
            422,
            "invalid_campaign",
        )
    assert get(api, auth, item)["status"] == "pending_approval"


# --- states and versions ---------------------------------------------------------------------


def test_only_a_draft_can_be_sent_and_only_a_waiting_campaign_decided(api, auth) -> None:
    item = waiting(api, auth)
    assert code_of(post(api, auth, item, "submit", "alpha.manager")) == (
        409,
        "invalid_status_move",
    )
    done = ok(post(api, auth, item, "approve", "alpha.manager2"))
    assert code_of(post(api, auth, done, "approve", "alpha.manager2"))[0] == 409
    assert code_of(post(api, auth, done, "reject", "alpha.manager2", note="Late"))[0] == 409
    draft = made(api, auth, name="Plain draft")
    assert code_of(post(api, auth, draft, "approve", "alpha.manager2"))[0] == 409


def test_a_stale_version_is_a_conflict(api, auth) -> None:
    item = waiting(api, auth)
    stale = {**item, "version": item["version"] - 1}
    for action in ("approve", "reject"):
        extra = {"note": "x"} if action == "reject" else {}
        assert code_of(post(api, auth, stale, action, "alpha.manager2", **extra)) == (
            409,
            "version_conflict",
        )
    draft = _ready_for_approval(api, auth, made(api, auth, name="Other"))
    assert code_of(post(api, auth, {**draft, "version": 99}, "submit", "alpha.manager")) == (
        409,
        "version_conflict",
    )


def test_a_waiting_campaign_cannot_be_edited_or_archived(api, auth) -> None:
    item = waiting(api, auth)
    patch = {"version": item["version"], "name": "Sneaky change"}
    assert code_of(api.patch(f"{URL}/{item['id']}", json=patch, headers=auth("alpha.manager"))) == (
        409,
        "campaign_not_editable",
    )
    assert code_of(move(api, auth, item, "archived", "alpha.admin"))[0] == 409


def test_a_body_cannot_choose_who_approved(api, auth, world) -> None:
    item = waiting(api, auth)
    response = api.post(
        f"{URL}/{item['id']}/approve",
        json={"version": item["version"], "approved_by": str(world.users["alpha.admin"].id)},
        headers=auth("alpha.manager2"),
    )
    assert response.status_code == 422
    assert get(api, auth, item)["status"] == "pending_approval"


# --- isolation, visibility, database, audit --------------------------------------------------


def test_another_organisation_cannot_touch_a_campaign(api, auth) -> None:
    item = waiting(api, auth)
    assert code_of(post(api, auth, item, "submit", "beta.admin")) == (404, "campaign_not_found")
    assert get(api, auth, item)["status"] == "pending_approval"


def test_agents_never_see_who_asked_or_approved(api, auth) -> None:
    item = approve_flow(api, auth, made(api, auth, name="Visible"))
    running = moved(api, auth, item, "active")
    seen = get(api, auth, running, "alpha.agent1")
    for field in ("submitted_by", "submitted_at", "approved_by", "approved_at", "decision_note"):
        assert seen[field] is None
    assert get(api, auth, running)["approved_by"] is not None


def test_the_database_refuses_a_self_approval(api, auth, world, db_session) -> None:
    item = waiting(api, auth)
    me = world.users["alpha.manager"]
    bind_tenant(db_session, me.tenant_id)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE campaigns SET approved_by = :me, approved_at = now() WHERE id = :id"),
            {"me": me.id, "id": uuid.UUID(item["id"])},
        )
    db_session.rollback()


def test_every_decision_is_audited_without_the_reason(api, auth, world, db_session) -> None:
    item = waiting(api, auth)
    back = ok(post(api, auth, item, "reject", "alpha.manager2", note="Secret reason text"))
    again = ok(post(api, auth, back, "submit", "alpha.manager"))
    ok(post(api, auth, again, "approve", "alpha.manager2"))

    bind_tenant(db_session, world.users["alpha.admin"].tenant_id)
    rows = list(
        db_session.scalars(
            select(AuditLog)
            .where(AuditLog.entity_type == "campaign", AuditLog.entity_id == uuid.UUID(item["id"]))
            .order_by(AuditLog.seq)
        )
    )
    actions = [r.action for r in rows]
    assert actions[-4:] == [
        "campaign.submitted",
        "campaign.rejected",
        "campaign.submitted",
        "campaign.approved",
    ]
    assert rows[-3].actor_user_id == world.users["alpha.manager2"].id
    assert "secret" not in str([r.changes for r in rows]).lower()
