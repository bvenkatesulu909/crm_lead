# ruff: noqa: F811, F401 - fixtures are imported from other test files and used as parameters
"""A new contact that has a company AND a consent answer (this used to be a server error: the
consent record was written before the contact itself)."""

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.communications.models import CommunicationConsent
from tests.db.test_quotes_api import api, auth, ok, world


@pytest.mark.parametrize("consent", ["granted", "withdrawn"])
@pytest.mark.parametrize("primary", [False, True])
def test_company_and_consent_together(
    api: Any, auth: Any, db_session: Session, consent: str, primary: bool
) -> None:
    headers = auth("alpha.manager")
    company = ok(api.post("/api/v1/accounts", json={"name": "Consent Co"}, headers=headers), 201)
    body = {
        "first_name": "Asha",
        "last_name": "Rao",
        "account_id": company["id"],
        "email_consent": consent,
        "is_primary": primary,
    }
    created = ok(api.post("/api/v1/contacts", json=body, headers=headers), 201)
    assert (created["email_consent"], created["is_primary"]) == (consent, primary)
    rows = db_session.scalars(
        select(CommunicationConsent).where(
            CommunicationConsent.contact_id == uuid.UUID(created["id"])
        )
    ).all()
    assert [(r.status, r.source) for r in rows] == [(consent, "staff")]
