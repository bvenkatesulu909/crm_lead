# ruff: noqa: F811 - pytest fixtures imported from other test files are used as parameters
"""Consent ledger writer, suppression list and the public unsubscribe link (ADR 0043, MK1).

The link is played through the real API; the locks of the suppression table are tried as the
restricted crm_app role, the one the API uses.
"""

import dataclasses
import uuid
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.audit import AuditLog
from app.core.db import bind_tenant
from app.core.errors import DomainError, ForbiddenError
from app.modules.communications import consent_service, unsubscribe_rules
from app.modules.communications.models import CommunicationConsent, EmailSuppression
from app.modules.contacts.models import Contact
from app.modules.identity import api as identity_api
from app.modules.leads.models import Lead
from tests.db.conftest import setup_lead_context
from tests.db.test_communications_send import (  # noqa: F401 - fixtures used by name
    leads,
    set_contact,
)
from tests.db.test_quotes_api import api, auth, ok, world  # noqa: F401 - fixtures used by name

SECRET = "u" * 48
UNSUB = "/api/v1/public/unsubscribe"


@pytest.fixture
def linked(api: TestClient) -> TestClient:
    """The API with a link-signing key, the way production has one."""
    app = cast(FastAPI, api.app)
    app.state.settings = app.state.settings.model_copy(
        update={"unsubscribe_secret": SecretStr(SECRET)}
    )
    return api


def _token(
    world: Any, *, contact_id: uuid.UUID | None = None, lead_id: uuid.UUID | None = None
) -> str:
    return unsubscribe_rules.make_token(
        SECRET,
        tenant_id=world.users["alpha.admin"].tenant_id,
        contact_id=contact_id,
        lead_id=lead_id,
    )


def _look(db_session: Session, world: Any) -> None:
    """Read as a manager of tenant alpha would (leads are hidden without a user and scope)."""
    admin = world.users["alpha.admin"]
    bind_tenant(db_session, admin.tenant_id)
    setup_lead_context(db_session, admin.tenant_id, admin.id, scope="all")


def _ledger(db_session: Session, **subject: uuid.UUID) -> list[CommunicationConsent]:
    column, value = next(iter(subject.items()))
    return list(
        db_session.scalars(
            select(CommunicationConsent)
            .where(getattr(CommunicationConsent, column) == value)
            .order_by(CommunicationConsent.seq)
        )
    )


def _suppressions(db_session: Session) -> list[EmailSuppression]:
    return list(db_session.scalars(select(EmailSuppression)))


# --- the public link: a lead -------------------------------------------------------------------


def test_a_lead_unsubscribes_with_one_click(linked, world, leads, db_session) -> None:
    lead_id = leads["L1"]
    response = linked.post(f"{UNSUB}/{_token(world, lead_id=lead_id)}")
    assert response.status_code == 200, response.text
    assert response.json() == {"status": "unsubscribed"}
    _look(db_session, world)
    lead = db_session.get(Lead, lead_id)
    assert lead is not None
    assert lead.email_consent == "withdrawn"
    assert lead.email_consent_at is not None
    rows = _ledger(db_session, lead_id=lead_id)
    assert [(r.status, r.source, r.channel) for r in rows] == [
        ("withdrawn", "unsubscribe_link", "email")
    ]
    [entry] = _suppressions(db_session)
    assert entry.reason == "unsubscribed"
    assert entry.address_hash == unsubscribe_rules.address_hash("l1@example.test")
    assert consent_service.is_suppressed(db_session, lead.tenant_id, "L1@Example.test")


def test_a_contact_unsubscribes_with_one_click(linked, world, db_session) -> None:
    contact_id = world.ids["C1"]
    set_contact(db_session, world, "C1", email="ada@example.test")
    response = linked.post(f"{UNSUB}/{_token(world, contact_id=contact_id)}")
    assert response.status_code == 200, response.text
    _look(db_session, world)
    contact = db_session.get(Contact, contact_id)
    assert contact is not None and contact.email_consent == "withdrawn"
    assert [r.source for r in _ledger(db_session, contact_id=contact_id)][-1] == "unsubscribe_link"
    assert contact.email
    assert consent_service.is_suppressed(db_session, contact.tenant_id, contact.email)


def test_clicking_twice_changes_nothing_more(linked, world, leads, db_session) -> None:
    token = _token(world, lead_id=leads["L1"])
    assert linked.post(f"{UNSUB}/{token}").status_code == 200
    assert linked.post(f"{UNSUB}/{token}").status_code == 200
    _look(db_session, world)
    assert len(_ledger(db_session, lead_id=leads["L1"])) == 1
    assert len(_suppressions(db_session)) == 1


def test_the_audit_trail_names_the_automation_identity_and_no_address(
    linked, world, leads, db_session
) -> None:
    linked.post(f"{UNSUB}/{_token(world, lead_id=leads['L1'])}")
    _look(db_session, world)
    entry = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "consent.unsubscribed")
    ).one()
    assert entry.entity_id == leads["L1"]
    assert "example.test" not in str(entry.changes)


def test_opening_the_link_with_get_changes_nothing(linked, world, leads, db_session) -> None:
    response = linked.get(f"{UNSUB}/{_token(world, lead_id=leads['L1'])}")
    assert response.status_code == 200
    assert response.json() == {"status": "valid"}
    _look(db_session, world)
    lead = db_session.get(Lead, leads["L1"])
    assert lead is not None and lead.email_consent == "unknown"
    assert _suppressions(db_session) == []
    assert _ledger(db_session, lead_id=leads["L1"]) == []


# --- the public link: what it refuses ----------------------------------------------------------


@pytest.mark.parametrize("method", ["get", "post"])
def test_a_forged_link_changes_nothing(linked, world, leads, db_session, method) -> None:
    body, _ = _token(world, lead_id=leads["L1"]).split(".")
    response = getattr(linked, method)(
        f"{UNSUB}/{body}.AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    )
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_unsubscribe_link"
    _look(db_session, world)
    lead = db_session.get(Lead, leads["L1"])
    assert lead is not None and lead.email_consent == "unknown"
    assert _suppressions(db_session) == []


def test_a_link_signed_with_another_key_is_refused(linked, world, leads) -> None:
    other = unsubscribe_rules.make_token(
        "z" * 48, tenant_id=world.users["alpha.admin"].tenant_id, lead_id=leads["L1"]
    )
    assert linked.post(f"{UNSUB}/{other}").status_code == 400


def test_a_link_for_a_person_who_does_not_exist_is_refused(linked, world, db_session) -> None:
    response = linked.post(f"{UNSUB}/{_token(world, lead_id=uuid.uuid4())}")
    assert response.status_code == 400
    _look(db_session, world)
    assert _suppressions(db_session) == []


def test_a_link_cannot_reach_another_organisations_lead(linked, world, leads, db_session) -> None:
    """The tenant is in the signed link, so a lead of alpha under beta's tenant is simply not there
    (row-level security), and the answer is the same as for any other bad link."""
    token = unsubscribe_rules.make_token(
        SECRET, tenant_id=world.users["beta.admin"].tenant_id, lead_id=leads["L1"]
    )
    assert linked.post(f"{UNSUB}/{token}").status_code == 400
    _look(db_session, world)
    lead = db_session.get(Lead, leads["L1"])
    assert lead is not None and lead.email_consent == "unknown"


def test_without_a_key_nothing_works(api, world, leads) -> None:
    token = _token(world, lead_id=leads["L1"])
    assert api.post(f"{UNSUB}/{token}").status_code == 503
    assert api.get(f"{UNSUB}/{token}").status_code == 503


def test_an_unusable_path_is_refused_before_anything_runs(linked) -> None:
    assert linked.post(f"{UNSUB}/short").status_code == 422
    assert linked.post(f"{UNSUB}/{'x' * 700}").status_code == 422


# --- staff changes keep the ledger in step -------------------------------------------------------


def test_a_staff_change_of_a_lead_is_written_to_the_ledger(
    api, auth, world, leads, db_session
) -> None:
    lead = api.get(f"/api/v1/leads/{leads['L1']}", headers=auth("alpha.agent1")).json()
    granted = ok(
        api.patch(
            f"/api/v1/leads/{leads['L1']}",
            json={"version": lead["version"], "email_consent": "granted"},
            headers=auth("alpha.agent1"),
        )
    )
    ok(
        api.patch(
            f"/api/v1/leads/{leads['L1']}",
            json={"version": granted["version"], "email_consent": "unknown"},
            headers=auth("alpha.agent1"),
        )
    )
    _look(db_session, world)
    rows = _ledger(db_session, lead_id=leads["L1"])
    # Back to "unknown" is written as withdrawn: the ledger never says yes after a reset.
    assert [(r.status, r.source) for r in rows] == [("granted", "staff"), ("withdrawn", "staff")]
    assert rows[0].recorded_by_user_id == world.users["alpha.agent1"].id
    assert consent_service.current_status(db_session, rows[0].tenant_id, lead_id=leads["L1"]) == (
        "withdrawn"
    )


def test_a_change_that_keeps_the_answer_writes_nothing(api, auth, world, leads, db_session) -> None:
    lead = api.get(f"/api/v1/leads/{leads['L1']}", headers=auth("alpha.agent1")).json()
    ok(
        api.patch(
            f"/api/v1/leads/{leads['L1']}",
            json={"version": lead["version"], "company_name": "Acme"},
            headers=auth("alpha.agent1"),
        )
    )
    _look(db_session, world)
    assert _ledger(db_session, lead_id=leads["L1"]) == []


def test_a_staff_change_of_a_contact_is_written_to_the_ledger(api, auth, world, db_session) -> None:
    contact_id = world.ids["C1"]
    contact = api.get(f"/api/v1/contacts/{contact_id}", headers=auth("alpha.agent1")).json()
    ok(
        api.patch(
            f"/api/v1/contacts/{contact_id}",
            json={"version": contact["version"], "email_consent": "granted"},
            headers=auth("alpha.agent1"),
        )
    )
    _look(db_session, world)
    rows = _ledger(db_session, contact_id=contact_id)
    assert rows[-1].status == "granted" and rows[-1].source == "staff"


# --- the suppression list ----------------------------------------------------------------------


def _tenant(world: Any) -> uuid.UUID:
    tenant: uuid.UUID = world.users["alpha.admin"].tenant_id
    return tenant


def test_suppress_is_safe_to_repeat_and_ignores_spelling(world, db_session) -> None:
    bind_tenant(db_session, _tenant(world))
    first = consent_service.suppress(
        db_session,
        tenant_id=_tenant(world),
        address="Ada@Example.test",
        reason="bounced",
        source="provider",
    )
    again = consent_service.suppress(
        db_session,
        tenant_id=_tenant(world),
        address=" ada@example.TEST ",
        reason="complained",
        source="provider",
    )
    assert (first, again) == (True, False)
    assert len(_suppressions(db_session)) == 1


def test_an_address_that_is_not_one_counts_as_suppressed(world, db_session) -> None:
    bind_tenant(db_session, _tenant(world))
    assert consent_service.is_suppressed(db_session, _tenant(world), "not an address")


def test_suppression_is_per_organisation(world, db_session) -> None:
    alpha, beta = _tenant(world), world.users["beta.admin"].tenant_id
    bind_tenant(db_session, alpha)
    consent_service.suppress(
        db_session, tenant_id=alpha, address="x@example.test", reason="manual", source="staff"
    )
    assert consent_service.is_suppressed(db_session, alpha, "x@example.test")
    bind_tenant(db_session, beta)
    assert not consent_service.is_suppressed(db_session, beta, "x@example.test")
    assert _suppressions(db_session) == []


def test_an_unknown_reason_is_refused_in_code_and_in_the_database(world, db_session) -> None:
    bind_tenant(db_session, _tenant(world))
    with pytest.raises(ValueError):
        consent_service.suppress(
            db_session, tenant_id=_tenant(world), address="a@b.c", reason="spam", source="staff"
        )
    with pytest.raises(IntegrityError, match="reason_allowed"), db_session.begin_nested():
        db_session.add(
            EmailSuppression(
                tenant_id=_tenant(world),
                address_hash="a" * 64,
                reason="spam",
                source="staff",
            )
        )
        db_session.flush()


def test_only_a_hash_of_the_right_shape_is_stored(world, db_session) -> None:
    bind_tenant(db_session, _tenant(world))
    with pytest.raises(IntegrityError, match="address_hash_shape"), db_session.begin_nested():
        db_session.add(
            EmailSuppression(
                tenant_id=_tenant(world),
                address_hash="ada@example.test",
                reason="manual",
                source="staff",
            )
        )
        db_session.flush()


def _entry(world, db_session) -> uuid.UUID:
    bind_tenant(db_session, _tenant(world))
    consent_service.suppress(
        db_session,
        tenant_id=_tenant(world),
        address="y@example.test",
        reason="bounced",
        source="provider",
    )
    found: uuid.UUID = db_session.scalars(select(EmailSuppression.id)).one()
    return found


def test_the_database_refuses_to_delete_or_rewrite_an_entry(world, db_session) -> None:
    entry = _entry(world, db_session)
    for statement in (
        "DELETE FROM email_suppressions WHERE id = :i",
        "UPDATE email_suppressions SET reason = 'manual' WHERE id = :i",
        "UPDATE email_suppressions SET address_hash = repeat('b', 64) WHERE id = :i",
        "TRUNCATE email_suppressions",
    ):
        nested = db_session.begin_nested()
        with pytest.raises((ProgrammingError, DBAPIError)):
            db_session.execute(text(statement), {"i": entry} if ":i" in statement else {})
        nested.rollback()


def test_an_administrator_lifts_an_entry_once_and_it_stays_as_history(world, db_session) -> None:
    entry = _entry(world, db_session)
    admin = world.users["alpha.admin"]
    principal = identity_api.staff_principal(db_session, admin.tenant_id, admin.id)
    assert principal is not None
    consent_service.lift_suppression(db_session, principal, entry, "  Asked to resume by phone ")
    row = db_session.get(EmailSuppression, entry)
    assert row is not None
    assert row.lifted_by_user_id == admin.id and row.lift_note == "Asked to resume by phone"
    assert not consent_service.is_suppressed(db_session, admin.tenant_id, "y@example.test")
    # Lifted once: a second lift finds nothing to lift, and the row is still there.
    with pytest.raises(DomainError):
        consent_service.lift_suppression(db_session, principal, entry, "again")
    # The address can be suppressed again later; the old row stays.
    assert consent_service.suppress(
        db_session,
        tenant_id=admin.tenant_id,
        address="y@example.test",
        reason="complained",
        source="provider",
    )
    assert len(_suppressions(db_session)) == 2


def test_a_lifted_row_cannot_be_changed_again(world, db_session) -> None:
    entry = _entry(world, db_session)
    admin = world.users["alpha.admin"]
    principal = identity_api.staff_principal(db_session, admin.tenant_id, admin.id)
    assert principal is not None
    consent_service.lift_suppression(db_session, principal, entry, "ok")
    db_session.flush()
    nested = db_session.begin_nested()
    with pytest.raises((ProgrammingError, DBAPIError), match="lifted"):
        db_session.execute(
            text("UPDATE email_suppressions SET lift_note = 'changed' WHERE id = :i"), {"i": entry}
        )
    nested.rollback()


def test_a_manager_may_not_lift_an_entry(world, db_session) -> None:
    entry = _entry(world, db_session)
    manager = world.users["alpha.manager"]
    principal = identity_api.staff_principal(db_session, manager.tenant_id, manager.id)
    assert principal is not None
    with pytest.raises(ForbiddenError):
        consent_service.lift_suppression(db_session, principal, entry, "please")
    assert consent_service.is_suppressed(db_session, manager.tenant_id, "y@example.test")


def test_lifting_needs_a_reason(world, db_session) -> None:
    entry = _entry(world, db_session)
    admin = world.users["alpha.admin"]
    principal = identity_api.staff_principal(db_session, admin.tenant_id, admin.id)
    assert principal is not None
    for note in ("", "   ", "x" * 201):
        with pytest.raises(DomainError):
            consent_service.lift_suppression(db_session, principal, entry, note)


def test_another_organisation_cannot_lift_it(world, db_session) -> None:
    entry = _entry(world, db_session)
    admin = world.users["alpha.admin"]
    principal = identity_api.staff_principal(db_session, admin.tenant_id, admin.id)
    assert principal is not None
    beta = world.users["beta.admin"].tenant_id
    outsider = dataclasses.replace(principal, tenant_id=beta)
    bind_tenant(db_session, beta)
    with pytest.raises(consent_service.SuppressionNotFoundError):
        consent_service.lift_suppression(db_session, outsider, entry, "no")
