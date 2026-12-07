"""The check made for ONE person just before a marketing e-mail goes out (ADR 0043, MK4).

Everything is read again now, never trusted from when the campaign was made: the address, the
person's current answer, the consent ledger and the suppression list. A person may be sent to
only if ALL agree: an address, "granted" on the record, "granted" as the newest ledger answer,
and no active suppression. The caller binds the organisation (and, for leads, a reader).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.modules.communications import api as communications_api
from app.modules.contacts import api as contacts_api
from app.modules.leads import api as leads_api

# Why a person is not sent to. ``suppressed`` is the message status the sender gives; the others
# are the member skip reasons of ``message_rules.SKIP_REASONS``.
REASONS = ("no_record", "no_email", "consent_unknown", "consent_withdrawn", "suppressed")


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None
    address: str | None = None


def _no(reason: str) -> Decision:
    return Decision(False, reason)


def check(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    contact_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
) -> Decision:
    """May this contact or lead be written to right now? Exactly one of the two ids."""
    consent = communications_api.consent_service
    if contact_id is not None and lead_id is None:
        state = contacts_api.email_state(session, tenant_id, contact_id)
    elif lead_id is not None and contact_id is None:
        state = leads_api.email_state(session, tenant_id, lead_id)
    else:
        raise ValueError("give a contact or a lead, not both and not neither")
    if state is None:
        return _no("no_record")
    address, answer = state
    cleaned = (address or "").strip()
    if not consent.is_usable_address(cleaned):
        return _no("no_email")
    if answer == "withdrawn":
        return _no("consent_withdrawn")
    if answer != "granted":
        return _no("consent_unknown")
    ledger = consent.current_status(session, tenant_id, contact_id=contact_id, lead_id=lead_id)
    if ledger == "withdrawn":
        return _no("consent_withdrawn")
    if ledger != "granted":
        return _no("consent_unknown")
    if consent.is_suppressed(session, tenant_id, cleaned):
        return _no("suppressed")
    return Decision(True, None, cleaned)
