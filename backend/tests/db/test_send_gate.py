# ruff: noqa: F811 - pytest fixtures imported from other test files are used as parameters
"""The check made for one person just before a marketing e-mail (ADR 0043, MK4a).

Everything is read again at that moment: a person must have an address, "granted" on their record,
"granted" as the newest ledger answer, and no active suppression. Run as the restricted crm_app
role with the organisation (and, for leads, a reader) bound the way the worker binds them.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.db import bind_tenant
from app.modules.communications import consent_service
from app.modules.contacts.models import Contact
from app.modules.leads.models import Lead
from app.modules.marketing import send_gate
from tests.db.conftest import setup_lead_context
from tests.db.test_communications_send import leads  # noqa: F401 - fixtures used by name
from tests.db.test_quotes_api import world  # noqa: F401 - fixtures used by name


def _tenant(world: Any) -> uuid.UUID:
    tenant: uuid.UUID = world.users["alpha.admin"].tenant_id
    return tenant


def _bind(db_session: Session, world: Any) -> None:
    admin = world.users["alpha.admin"]
    bind_tenant(db_session, admin.tenant_id)
    setup_lead_context(db_session, admin.tenant_id, admin.id, scope="all")


def _dated(values: dict[str, Any]) -> dict[str, Any]:
    """The database wants a date on every answer except "unknown"."""
    if values.get("email_consent") in ("granted", "withdrawn"):
        return {**values, "email_consent_at": datetime.now(UTC)}
    return values


def _contact(db_session: Session, world: Any, **values: Any) -> uuid.UUID:
    _bind(db_session, world)
    contact_id: uuid.UUID = world.ids["C1"]
    db_session.execute(update(Contact).where(Contact.id == contact_id).values(**_dated(values)))
    db_session.flush()
    return contact_id


def _lead(db_session: Session, leads: Any, world: Any, **values: Any) -> uuid.UUID:
    _bind(db_session, world)
    lead_id: uuid.UUID = leads["L1"]
    db_session.execute(update(Lead).where(Lead.id == lead_id).values(**_dated(values)))
    db_session.flush()
    return lead_id


def _ledger(db_session: Session, world: Any, status: str, **who: Any) -> None:
    consent_service.record_consent(
        db_session, tenant_id=_tenant(world), status=status, source="staff", **who
    )
    db_session.flush()


def _check(db_session: Session, world: Any, **who: uuid.UUID) -> send_gate.Decision:
    return send_gate.check(db_session, _tenant(world), **who)


GOOD = {"email": "ada@example.test", "email_consent": "granted"}


def test_a_contact_with_address_consent_and_no_suppression_may_be_sent_to(
    world, db_session
) -> None:
    cid = _contact(db_session, world, **GOOD)
    _ledger(db_session, world, "granted", contact_id=cid)
    decision = _check(db_session, world, contact_id=cid)
    assert decision == send_gate.Decision(True, None, "ada@example.test")


def test_a_lead_with_address_consent_and_no_suppression_may_be_sent_to(
    world, leads, db_session
) -> None:
    lid = _lead(db_session, leads, world, **GOOD)
    _ledger(db_session, world, "granted", lead_id=lid)
    assert _check(db_session, world, lead_id=lid).allowed


def test_the_address_is_cleaned_before_it_is_used(world, db_session) -> None:
    cid = _contact(db_session, world, email="  ada@example.test ", email_consent="granted")
    _ledger(db_session, world, "granted", contact_id=cid)
    assert _check(db_session, world, contact_id=cid).address == "ada@example.test"


@pytest.mark.parametrize("email", [None, "", "   ", "no-at-sign", "a b@c.d"])
def test_no_usable_address_means_no_e_mail(world, db_session, email) -> None:
    cid = _contact(db_session, world, email=email, email_consent="granted")
    _ledger(db_session, world, "granted", contact_id=cid)
    assert _check(db_session, world, contact_id=cid) == send_gate.Decision(False, "no_email")


@pytest.mark.parametrize(
    ("answer", "reason"), [("unknown", "consent_unknown"), ("withdrawn", "consent_withdrawn")]
)
def test_the_answer_on_the_record_must_be_granted(world, db_session, answer, reason) -> None:
    cid = _contact(db_session, world, email="ada@example.test", email_consent=answer)
    _ledger(db_session, world, "granted", contact_id=cid)  # the ledger alone is not enough
    assert _check(db_session, world, contact_id=cid).reason == reason


def test_a_granted_record_without_a_ledger_answer_is_not_enough(world, db_session) -> None:
    cid = _contact(db_session, world, **GOOD)
    assert _check(db_session, world, contact_id=cid).reason == "consent_unknown"


def test_a_newer_withdrawn_ledger_answer_wins_over_the_record(world, db_session) -> None:
    cid = _contact(db_session, world, **GOOD)
    _ledger(db_session, world, "granted", contact_id=cid)
    _ledger(db_session, world, "withdrawn", contact_id=cid)
    assert _check(db_session, world, contact_id=cid).reason == "consent_withdrawn"
    _ledger(db_session, world, "granted", contact_id=cid)  # agreeing again is a newer answer
    assert _check(db_session, world, contact_id=cid).allowed


def test_a_suppressed_address_is_never_sent_to_whatever_the_consent_says(
    world, leads, db_session
) -> None:
    lid = _lead(db_session, leads, world, **GOOD)
    _ledger(db_session, world, "granted", lead_id=lid)
    consent_service.suppress(
        db_session,
        tenant_id=_tenant(world),
        address=" ADA@Example.test ",
        reason="bounced",
        source="provider",
    )
    assert _check(db_session, world, lead_id=lid) == send_gate.Decision(False, "suppressed")


def test_suppression_is_per_organisation(world, db_session) -> None:
    cid = _contact(db_session, world, **GOOD)
    _ledger(db_session, world, "granted", contact_id=cid)
    beta = world.users["beta.admin"].tenant_id
    bind_tenant(db_session, beta)
    consent_service.suppress(
        db_session, tenant_id=beta, address="ada@example.test", reason="manual", source="staff"
    )
    bind_tenant(db_session, _tenant(world))
    assert _check(db_session, world, contact_id=cid).allowed


def test_another_organisations_person_is_not_found(world, db_session) -> None:
    cid = _contact(db_session, world, **GOOD)
    beta = world.users["beta.admin"].tenant_id
    bind_tenant(db_session, beta)
    assert send_gate.check(db_session, beta, contact_id=cid) == send_gate.Decision(
        False, "no_record"
    )
    assert send_gate.check(db_session, beta, contact_id=uuid.uuid4()).reason == "no_record"


def test_exactly_one_person_must_be_named(world, db_session) -> None:
    _bind(db_session, world)
    for who in ({}, {"contact_id": uuid.uuid4(), "lead_id": uuid.uuid4()}):
        with pytest.raises(ValueError):
            _check(db_session, world, **who)
