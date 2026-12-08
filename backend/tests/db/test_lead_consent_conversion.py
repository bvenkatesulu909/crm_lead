# ruff: noqa: F811 - pytest fixtures imported from test_leads_api are used as parameters
"""The e-mail answer travels with the person when a lead is converted (ADR 0036, FM1)."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.communications.models import CommunicationConsent
from app.modules.contacts.models import Contact
from app.modules.leads.models import Lead
from tests.db.test_leads_api import api, auth, people, qualified_lead  # noqa: F401

LEADS = "/api/v1/leads"


def _convert(api, auth, db_session, consent: str | None) -> Contact:
    lead = qualified_lead(api, auth, "alpha.agent1")
    if consent is not None:
        body: dict[str, Any] = {"version": lead["version"], "email_consent": consent}
        done = api.patch(f"{LEADS}/{lead['id']}", json=body, headers=auth("alpha.agent1"))
        assert done.status_code == 200, done.text
    response = api.post(f"{LEADS}/{lead['id']}/convert", json={}, headers=auth("alpha.agent1"))
    assert response.status_code == 201, response.text
    contact = db_session.get(Contact, uuid.UUID(response.json()["contact_id"]))
    assert isinstance(contact, Contact)
    return contact


def test_a_withdrawn_answer_survives_conversion(api, auth, people, db_session) -> None:
    contact = _convert(api, auth, db_session, "withdrawn")
    assert contact.email_consent == "withdrawn"
    assert contact.email_consent_at is not None


def test_a_granted_answer_survives_conversion(api, auth, people, db_session) -> None:
    contact = _convert(api, auth, db_session, "granted")
    assert contact.email_consent == "granted"
    assert contact.email_consent_at is not None


def test_an_unknown_answer_stays_unknown_on_conversion(api, auth, people, db_session) -> None:
    contact = _convert(api, auth, db_session, None)
    assert (contact.email_consent, contact.email_consent_at) == ("unknown", None)


def _history(db_session, contact: Contact) -> list[str]:
    return list(
        db_session.scalars(
            select(CommunicationConsent.status)
            .where(CommunicationConsent.contact_id == contact.id)
            .order_by(CommunicationConsent.seq)
        )
    )


@pytest.mark.parametrize(
    ("consent", "history"),
    [("granted", ["granted"]), ("withdrawn", ["withdrawn"]), (None, [])],
)
def test_the_consent_history_follows_the_person(
    api, auth, people, db_session, consent, history
) -> None:
    assert _history(db_session, _convert(api, auth, db_session, consent)) == history


@pytest.mark.parametrize(("consent", "history"), [("granted", []), ("withdrawn", ["withdrawn"])])
def test_a_yes_without_history_is_not_invented(
    api, auth, people, db_session, consent, history
) -> None:
    """The record says so but the lead's history is empty: only a "no" is written."""
    lead = qualified_lead(api, auth, "alpha.agent1")
    db_session.execute(
        update(Lead)
        .where(Lead.id == uuid.UUID(lead["id"]))
        .values(email_consent=consent, email_consent_at=datetime.now(UTC))
    )
    response = api.post(f"{LEADS}/{lead['id']}/convert", json={}, headers=auth("alpha.agent1"))
    assert response.status_code == 201, response.text
    contact = db_session.get(Contact, uuid.UUID(response.json()["contact_id"]))
    assert _history(db_session, contact) == history
