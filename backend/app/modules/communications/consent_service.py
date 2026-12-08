"""The consent ledger writer and the suppression list (ADR 0043, MK1).

Three jobs:
- ``record_consent``: appends one answer to the ledger. Called by the contacts and leads modules
  (through ``communications.api``) whenever a person's e-mail consent changes, in the SAME
  transaction as the change, so the ledger and the record never disagree.
- the suppression list: addresses that never receive marketing e-mail again; an administrator
  may lift an entry (audited).
- ``unsubscribe``: the public one-click link. Verified first; a forged or old link changes nothing.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.config import Settings
from app.core.db import bind_tenant
from app.core.errors import DomainError, ForbiddenError, NotFoundError
from app.modules.communications import consent_rules, unsubscribe_rules
from app.modules.communications.models import CommunicationConsent, EmailSuppression
from app.modules.contacts import api as contacts_api
from app.modules.identity import api as identity_api
from app.modules.leads import api as leads_api

EMAIL = "email"


class UnsubscribeUnavailableError(DomainError):
    status_code = 503
    code = "unsubscribe_unavailable"

    def __init__(self) -> None:
        super().__init__("Unsubscribe links are not set up.")


class InvalidUnsubscribeLinkError(DomainError):
    status_code = 400
    code = "invalid_unsubscribe_link"

    def __init__(self) -> None:
        super().__init__("This unsubscribe link is not valid.")


class SuppressionNotFoundError(NotFoundError):
    code = "suppression_not_found"

    def __init__(self) -> None:
        super().__init__("Suppression not found.")


# --- the ledger ----------------------------------------------------------------------------


def record_consent(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    status: str,
    source: str,
    channel: str = EMAIL,
    user_id: uuid.UUID | None = None,
    evidence: str | None = None,
) -> None:
    """Appends one answer. "unknown" has no row: a person set back to unknown is written as a
    withdrawn answer instead (the safe direction: unknown never allows marketing either)."""
    if status == "unknown":
        status, evidence = "withdrawn", evidence or "reset to unknown"
    session.add(
        CommunicationConsent(
            tenant_id=tenant_id,
            contact_id=contact_id,
            lead_id=lead_id,
            channel=channel,
            status=status,
            source=source,
            evidence=evidence,
            recorded_by_user_id=user_id,
        )
    )


def current_status(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    contact_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    channel: str = EMAIL,
) -> str:
    """ "granted", "withdrawn" or "unknown": the newest ledger answer for this person."""
    subject = (
        CommunicationConsent.contact_id == contact_id
        if contact_id is not None
        else CommunicationConsent.lead_id == lead_id
    )
    newest = session.scalar(
        select(CommunicationConsent.status)
        .where(
            CommunicationConsent.tenant_id == tenant_id,
            CommunicationConsent.channel == channel,
            subject,
        )
        .order_by(CommunicationConsent.seq.desc())
        .limit(1)
    )
    return consent_rules.current_status([newest] if newest else [])


def current_statuses(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    contact_ids: list[uuid.UUID],
    lead_ids: list[uuid.UUID],
    channel: str = EMAIL,
) -> dict[uuid.UUID, str]:
    """``current_status`` for many people: {contact or lead id: newest answer}. A person without
    any answer is not in the result (that is "unknown")."""
    found: dict[uuid.UUID, str] = {}
    for column, ids in (
        (CommunicationConsent.contact_id, contact_ids),
        (CommunicationConsent.lead_id, lead_ids),
    ):
        if not ids:
            continue
        rows = session.execute(
            select(column, CommunicationConsent.status)
            .where(
                CommunicationConsent.tenant_id == tenant_id,
                CommunicationConsent.channel == channel,
                column.in_(ids),
            )
            .ext(distinct_on(column))
            .order_by(column, CommunicationConsent.seq.desc())
        )
        found.update({row[0]: row[1] for row in rows if row[0] is not None})
    return found


def blocked_among(session: Session, tenant_id: uuid.UUID, addresses: list[str]) -> set[str]:
    """Those of these (valid) addresses that have an active suppression."""
    digests: dict[str, list[str]] = {}
    for address in addresses:
        digests.setdefault(unsubscribe_rules.address_hash(address), []).append(address)
    if not digests:
        return set()
    blocked = session.scalars(
        select(EmailSuppression.address_hash).where(
            EmailSuppression.tenant_id == tenant_id,
            EmailSuppression.address_hash.in_(list(digests)),
            EmailSuppression.lifted_at.is_(None),
        )
    )
    return {address for digest in blocked for address in digests[digest]}


# --- the suppression list ------------------------------------------------------------------


def is_suppressed(session: Session, tenant_id: uuid.UUID, address: str) -> bool:
    """True when this address has an active suppression (an address that is not valid counts as
    suppressed: nothing can be sent to it anyway)."""
    try:
        digest = unsubscribe_rules.address_hash(address)
    except ValueError:
        return True
    return (
        session.scalar(
            select(EmailSuppression.id).where(
                EmailSuppression.tenant_id == tenant_id,
                EmailSuppression.address_hash == digest,
                EmailSuppression.lifted_at.is_(None),
            )
        )
        is not None
    )


def is_usable_address(address: str) -> bool:
    """True when the text is an address the suppression list can compare."""
    return bool(unsubscribe_rules.normalise_address(address))


def suppress(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    address: str,
    reason: str,
    source: str,
    user_id: uuid.UUID | None = None,
) -> bool:
    """Adds the address to the list. True if it was added now, False if it was already there
    (safe to call twice, e.g. a repeated click or a repeated provider event)."""
    if reason not in unsubscribe_rules.SUPPRESSION_REASONS:
        raise ValueError("unknown suppression reason")
    digest = unsubscribe_rules.address_hash(address)
    added = session.execute(
        pg_insert(EmailSuppression)
        .values(
            tenant_id=tenant_id,
            address_hash=digest,
            reason=reason,
            source=source,
            created_by_user_id=user_id,
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "address_hash"],
            index_where=EmailSuppression.lifted_at.is_(None),
        )
        .returning(EmailSuppression.id)
    ).scalar_one_or_none()
    return added is not None


def lift_suppression(
    session: Session, principal: Principal, suppression_id: uuid.UUID, note: str
) -> None:
    """An administrator lifts one entry. The row stays as history; the person's own consent is
    NOT changed (they must say yes again before marketing resumes)."""
    if principal.tenant_id is None or principal.user_id is None:
        raise ForbiddenError("Suppressions belong to people in an organisation.")
    if not principal.has_permission(Permission.MARKETING_ARCHIVE):
        raise ForbiddenError("Only an administrator may lift a suppression.")
    cleaned = note.strip()
    if not cleaned or len(cleaned) > 200:
        raise DomainError("Say why in a few words (at most 200 characters).")
    entry = session.scalar(
        select(EmailSuppression).where(
            EmailSuppression.tenant_id == principal.tenant_id,
            EmailSuppression.id == suppression_id,
            EmailSuppression.lifted_at.is_(None),
        )
    )
    if entry is None:
        raise SuppressionNotFoundError
    entry.lifted_at = datetime.now(UTC)
    entry.lifted_by_user_id = principal.user_id
    entry.lift_note = cleaned
    record_audit(
        session,
        principal,
        action="suppression.lifted",
        entity_type="email_suppression",
        entity_id=entry.id,
        changes={"reason": entry.reason},  # never the address
    )


def _require_admin(principal: Principal) -> uuid.UUID:
    if principal.tenant_id is None or principal.user_id is None:
        raise ForbiddenError("Suppressions belong to people in an organisation.")
    if not principal.has_permission(Permission.MARKETING_ARCHIVE):
        raise ForbiddenError("Only an administrator may see the suppression list.")
    return principal.tenant_id


def list_suppressions(
    session: Session,
    principal: Principal,
    *,
    state: str = "active",
    reason: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[EmailSuppression], int]:
    """The organisation's suppression entries, newest first. ``state``: active, lifted or all.
    Administrators only: the list is where an entry is lifted."""
    tenant_id = _require_admin(principal)
    if state not in ("active", "lifted", "all"):
        raise DomainError("state must be active, lifted or all.")
    if reason is not None and reason not in unsubscribe_rules.SUPPRESSION_REASONS:
        raise DomainError("Unknown reason.")
    conditions = [EmailSuppression.tenant_id == tenant_id]
    if state == "active":
        conditions.append(EmailSuppression.lifted_at.is_(None))
    elif state == "lifted":
        conditions.append(EmailSuppression.lifted_at.is_not(None))
    if reason is not None:
        conditions.append(EmailSuppression.reason == reason)
    total = session.scalar(select(func.count()).select_from(EmailSuppression).where(*conditions))
    rows = session.scalars(
        select(EmailSuppression)
        .where(*conditions)
        .order_by(EmailSuppression.created_at.desc(), EmailSuppression.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), int(total or 0)


def find_active_suppression(
    session: Session, principal: Principal, address: str
) -> EmailSuppression | None:
    """The active entry for a typed address, if any (the address is hashed here and never
    stored or returned). A text that is not an address raises a plain error."""
    tenant_id = _require_admin(principal)
    try:
        digest = unsubscribe_rules.address_hash(address)
    except ValueError:
        raise DomainError("That does not look like an e-mail address.") from None
    return session.scalar(
        select(EmailSuppression).where(
            EmailSuppression.tenant_id == tenant_id,
            EmailSuppression.address_hash == digest,
            EmailSuppression.lifted_at.is_(None),
        )
    )


# --- the public unsubscribe link -----------------------------------------------------------


def make_link_token(
    settings: Settings,
    *,
    tenant_id: uuid.UUID,
    contact_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
) -> str:
    """The signed token for one person's unsubscribe link (the sending step puts it in mail)."""
    if settings.unsubscribe_secret is None:
        raise UnsubscribeUnavailableError
    return unsubscribe_rules.make_token(
        settings.unsubscribe_secret.get_secret_value(),
        tenant_id=tenant_id,
        contact_id=contact_id,
        lead_id=lead_id,
    )


def unsubscribe(session: Session, settings: Settings, token: str) -> None:
    """Withdraws e-mail consent for the person the link names and suppresses their address,
    in one transaction (the caller commits). Safe to run twice. A forged, edited, old or
    unknown link raises one and the same error and changes nothing."""
    if settings.unsubscribe_secret is None:
        raise UnsubscribeUnavailableError
    try:
        link = unsubscribe_rules.verify_token(
            settings.unsubscribe_secret.get_secret_value(),
            token,
            max_age_days=settings.unsubscribe_link_days,
        )
    except unsubscribe_rules.InvalidLinkError:
        raise InvalidUnsubscribeLinkError from None
    if link.channel != EMAIL:
        raise InvalidUnsubscribeLinkError
    # The tenant comes from the SIGNED link (nobody can choose it), and the work is done as the
    # organisation's Automation identity so the module rules and the audit trail still apply.
    bind_tenant(session, link.tenant_id)
    actor = identity_api.automation_principal(session, link.tenant_id)
    identity_api.bind_reader(session, actor)
    if link.contact_id is not None:
        state = contacts_api.email_state(session, link.tenant_id, link.contact_id)
    elif link.lead_id is not None:
        state = leads_api.email_state(session, link.tenant_id, link.lead_id)
    else:
        raise InvalidUnsubscribeLinkError  # the token rules already refuse this
    if state is None:
        raise InvalidUnsubscribeLinkError  # the person no longer exists
    address, consent = state
    if consent != "withdrawn":
        if link.contact_id is not None:
            contacts_api.set_email_consent(session, link.tenant_id, link.contact_id, "withdrawn")
        elif link.lead_id is not None:
            leads_api.set_email_consent(session, link.tenant_id, link.lead_id, "withdrawn")
        record_consent(
            session,
            tenant_id=link.tenant_id,
            contact_id=link.contact_id,
            lead_id=link.lead_id,
            status="withdrawn",
            source="unsubscribe_link",
        )
    if address and unsubscribe_rules.normalise_address(address):
        suppress(
            session,
            tenant_id=link.tenant_id,
            address=address,
            reason="unsubscribed",
            source="unsubscribe_link",
        )
    record_audit(
        session,
        actor,
        action="consent.unsubscribed",
        entity_type="contact" if link.contact_id is not None else "lead",
        entity_id=link.contact_id or link.lead_id or uuid.UUID(int=0),
        changes={"email_consent": [consent, "withdrawn"]},
    )
