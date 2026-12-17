"""Starting a campaign: who gets a message, and the messages themselves (Sprint 4, step 2).

Sprint 4 is "option A": campaigns are mailed to the LOCAL test inbox only. So starting is refused
unless the local-test switch is on and the mail server is this PC (see ``sending_problem``), and the
switch itself is refused in production (``config.py``).

Starting a campaign does these things in ONE transaction, all or nothing:
1. the segment's contacts are added as members (the audience is frozen now);
2. every member is checked again (address, consent record, consent ledger, blocked list);
3. each person who passes gets one stored message with their own filled-in words; the others are
   marked skipped with the reason;
4. the campaign becomes ``active`` and the first sending job is queued.

Nothing is e-mailed here: the worker (``sending_worker.py``) sends later, within the limits.
"""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.config import Settings
from app.core.errors import ConflictError, DomainError
from app.core.outbox import enqueue
from app.modules.accounts import api as accounts_api
from app.modules.communications import api as communications_api
from app.modules.contacts import api as contacts_api
from app.modules.identity import api as identity_api
from app.modules.leads import api as leads_api
from app.modules.marketing import (
    member_repository,
    message_rules,
    repository,
    segment_service,
    send_gate,
    service,
    settings_service,
)
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from app.modules.marketing.models import Campaign

SEND_JOB = "marketing.send_batch"
LOCAL_MAIL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CHANNEL = "email"
SUBJECT_MAX = message_rules.MESSAGE_SUBJECT_MAX
# Why a person got no message, in the words the member's own ``skip_reason`` allows. A person who
# unsubscribed (blocked list) counts as "withdrawn"; one whose record vanished fails instead.
SKIP_FOR_REASON = {
    "no_email": "no_email",
    "consent_unknown": "consent_unknown",
    "consent_withdrawn": "consent_withdrawn",
    "suppressed": "consent_withdrawn",
}


class SendingNotAvailableError(ConflictError):
    code = "sending_not_available"


class PostalAddressMissingError(DomainError):
    status_code = 422
    code = "postal_address_missing"

    def __init__(self) -> None:
        super().__init__(
            "Save the organisation's sender address first (Marketing, Sender address): "
            "every campaign e-mail must carry it."
        )


class NoRecipientsError(DomainError):
    status_code = 422
    code = "no_reachable_recipients"

    def __init__(self) -> None:
        super().__init__(
            "Nobody in this campaign can be e-mailed right now (no address, or no consent). "
            "Check the audience and the consent check, then try again."
        )


class TooManyRecipientsError(DomainError):
    status_code = 422
    code = "too_many_recipients"


@dataclass
class StartResult:
    queued: int = 0
    skipped: int = 0
    failed: int = 0
    reasons: dict[str, int] = field(default_factory=dict)


def local_mail_server(settings: Settings) -> bool:
    """True when the mail server is this PC (the local test inbox), never a real provider."""
    return settings.smtp_host.strip().lower() in LOCAL_MAIL_HOSTS


def sending_problem(settings: Settings) -> str | None:
    """Why campaigns cannot be sent now, in plain words, or None. Checked at start, at resume
    and before every sending step, so a changed setting stops a running campaign too."""
    if not settings.marketing_local_sending:
        return (
            "Sending campaigns is switched off on this server. It is only meant for testing "
            "on a local PC (CRM_MARKETING_LOCAL_SENDING)."
        )
    if settings.environment == "production":
        return "Campaigns cannot be sent from a production server."
    if not local_mail_server(settings):
        return (
            "Campaigns are only sent to the local test inbox, "
            "but this server uses another mail server."
        )
    if settings.unsubscribe_secret is None:
        return (
            "The unsubscribe key is not set, so no campaign e-mail could carry an unsubscribe link."
        )
    return None


def enqueue_send(session: Session, tenant_id: uuid.UUID, campaign_id: uuid.UUID) -> None:
    enqueue(session, tenant_id=tenant_id, kind=SEND_JOB, payload={"campaign_id": str(campaign_id)})


def _event(session: Session, tenant_id: uuid.UUID, message: MarketingMessage, kind: str) -> None:
    session.add(
        MarketingDeliveryEvent(
            tenant_id=tenant_id,
            message_id=message.id,
            channel=CHANNEL,
            event_type=kind,
            occurred_at=datetime.now(UTC),
        )
    )


def _sender_values(
    session: Session, principal: Principal, tenant_id: uuid.UUID, item: Campaign
) -> dict[str, str | None]:
    """Who the mail is "from" in its words: whoever sent the campaign for approval."""
    sender = principal
    if item.submitted_by is not None:
        sender = identity_api.staff_principal(session, tenant_id, item.submitted_by) or principal
    return {
        "sender.name": sender.display_name,
        "sender.email": sender.email,
        "organisation.name": identity_api.tenant_name(session, tenant_id),
    }


def _recipient_values(
    session: Session, principal: Principal, tenant_id: uuid.UUID, member: CampaignMember
) -> dict[str, str | None] | None:
    """The person's own placeholder values, or None if they cannot be read any more."""
    if member.contact_id is not None:
        person = contacts_api.contact_recipient(session, principal, member.contact_id)
        if person is None:
            return None
        company = (
            accounts_api.account_name(session, tenant_id, person.account_id)
            if person.account_id is not None
            else None
        )
    else:
        if member.lead_id is None:  # the database allows exactly one of the two
            return None
        person = leads_api.lead_recipient(session, principal, member.lead_id)
        if person is None:
            return None
        company = person.company
    return {
        "recipient.first_name": person.first_name,
        "recipient.full_name": person.full_name,
        "recipient.company": company,
    }


def _add_segment_members(
    session: Session, principal: Principal, tenant_id: uuid.UUID, item: Campaign
) -> None:
    """The segment's contacts become members (someone already there, even removed, is kept)."""
    if item.segment_id is None:
        return
    found = segment_service.segment_audience(session, principal, item.segment_id)
    if not found:
        return
    known = {
        m.contact_id
        for m in member_repository.existing(session, tenant_id, item.id, list(found), [])
    }
    session.add_all(
        [
            CampaignMember(
                tenant_id=tenant_id, campaign_id=item.id, contact_id=i, added_via="segment"
            )
            for i in found
            if i not in known
        ]
    )
    session.flush()


def start_campaign(
    session: Session,
    principal: Principal,
    campaign_id: uuid.UUID,
    *,
    version: int,
    settings: Settings,
) -> tuple[Campaign, StartResult]:
    tenant_id, item = service._locked(
        session, principal, campaign_id, Permission.MARKETING_WRITE, "You may not start campaigns."
    )
    if item.status != "scheduled":
        raise service.InvalidStatusMoveError(f"A {item.status} campaign cannot be started.")
    if item.version != version:
        raise service.VersionConflictError
    problem = sending_problem(settings)
    if problem is not None:
        raise SendingNotAvailableError(problem)
    address = settings_service.postal_address(session, tenant_id)
    if not address:
        raise PostalAddressMissingError
    if item.message_subject is None or item.message_body is None:
        raise service.NoMessageError
    service._check_segment(session, tenant_id, item.segment_id)

    _add_segment_members(session, principal, tenant_id, item)
    members = list(
        session.scalars(
            select(CampaignMember)
            .where(
                CampaignMember.tenant_id == tenant_id,
                CampaignMember.campaign_id == item.id,
                CampaignMember.status == "pending",
            )
            .order_by(CampaignMember.created_at, CampaignMember.id)
        )
    )
    if len(members) > settings.marketing_max_recipients:
        raise TooManyRecipientsError(
            f"A campaign can start with at most {settings.marketing_max_recipients} people "
            "(this is a local test). Narrow the audience."
        )

    contact_ids = [m.contact_id for m in members if m.contact_id is not None]
    lead_ids = [m.lead_id for m in members if m.lead_id is not None]
    contacts = contacts_api.mail_states(session, principal, contact_ids)
    leads = leads_api.mail_states(session, principal, lead_ids)
    decisions = send_gate.check_many(
        session,
        tenant_id,
        contacts={i: (p.email, p.consent) for i, p in contacts.items()},
        leads={i: (email, answer) for i, (_, email, answer) in leads.items()},
    )

    base = _sender_values(session, principal, tenant_id, item)
    now = datetime.now(UTC)
    result = StartResult()
    for member in members:
        person_id = member.contact_id or member.lead_id
        decision = decisions.get(person_id) if person_id is not None else None
        values = (
            _recipient_values(session, principal, tenant_id, member)
            if decision is not None and decision.allowed
            else None
        )
        if decision is None or (not decision.allowed and decision.reason == "no_record"):
            member.status = "failed"
            result.failed += 1
        elif not decision.allowed:
            reason = SKIP_FOR_REASON[str(decision.reason)]
            member.status, member.skip_reason = "skipped", reason
            result.skipped += 1
            result.reasons[reason] = result.reasons.get(reason, 0) + 1
        elif values is None or decision.address is None:
            member.status = "failed"
            result.failed += 1
        else:
            subject, body, _missing = communications_api.fill_message(
                item.message_subject, item.message_body, {**base, **values}
            )
            message = MarketingMessage(
                tenant_id=tenant_id,
                campaign_id=item.id,
                member_id=member.id,
                channel=CHANNEL,
                template_id=item.template_id,
                to_address=decision.address,
                subject=subject[:SUBJECT_MAX],
                body=body,
                status="queued",
                scheduled_at=now,
            )
            session.add(message)
            session.flush()
            _event(session, tenant_id, message, "queued")
            result.queued += 1
    if result.queued == 0:
        raise NoRecipientsError

    item.status = "active"
    item.version += 1
    session.flush()
    enqueue_send(session, tenant_id, item.id)
    record_audit(
        session,
        principal,
        action="campaign.started",
        entity_type=service.ENTITY,
        entity_id=item.id,
        changes={
            "status": {"old": "scheduled", "new": "active"},
            "queued": result.queued,
            "skipped": result.skipped,
            "failed": result.failed,
            "reasons": result.reasons,
        },
    )
    return item, result


def stop_queued(
    session: Session, tenant_id: uuid.UUID, campaign_id: uuid.UUID, *, error_code: str
) -> int:
    """Messages still waiting when a campaign is finished or cancelled are never sent: they end as
    failed with a reason, so the history says what happened and nothing waits forever."""
    ids = list(
        session.scalars(
            select(MarketingMessage.id).where(
                MarketingMessage.tenant_id == tenant_id,
                MarketingMessage.campaign_id == campaign_id,
                MarketingMessage.status == "queued",
            )
        )
    )
    if not ids:
        return 0
    session.execute(
        update(MarketingMessage)
        .where(MarketingMessage.tenant_id == tenant_id, MarketingMessage.id.in_(ids))
        .values(status="failed", error_code=error_code)
    )
    for message_id in ids:
        session.add(
            MarketingDeliveryEvent(
                tenant_id=tenant_id,
                message_id=message_id,
                channel=CHANNEL,
                event_type="failed",
                occurred_at=datetime.now(UTC),
                detail={"code": error_code},
            )
        )
    return len(ids)


def change_status(
    session: Session,
    principal: Principal,
    campaign_id: uuid.UUID,
    *,
    version: int,
    status: str,
    settings: Settings,
) -> tuple[Campaign, StartResult | None]:
    """The status step the screen asks for, with what each step means for sending:
    scheduled -> active starts it; paused -> active continues it; a finished (or cancelled)
    campaign never sends what is still queued. Everything else is the plain status move."""
    tenant_id = principal.tenant_id
    current_item = (
        repository.get(session, tenant_id, campaign_id, active_only=False)
        if tenant_id is not None
        else None
    )
    current = current_item.status if current_item is not None else None
    # With the local-test switch OFF (every real server) nothing is queued or sent: the status
    # simply moves, exactly as before sending existed. Only the switch makes starting send.
    sending = settings.marketing_local_sending
    if sending and current == "scheduled" and status == "active":
        item, result = start_campaign(
            session, principal, campaign_id, version=version, settings=settings
        )
        return item, result
    if sending and current == "paused" and status == "active":
        problem = sending_problem(settings)
        if problem is not None:
            raise SendingNotAvailableError(problem)
    item = service.change_status(session, principal, campaign_id, version=version, status=status)
    if tenant_id is None:  # service.change_status already refused anyone without one
        return item, None
    if sending and current == "paused" and status == "active":
        enqueue_send(session, tenant_id, item.id)
    if status == "completed" and current in ("active", "paused"):
        stopped = stop_queued(session, tenant_id, item.id, error_code="campaign_stopped")
        if stopped:
            record_audit(
                session,
                principal,
                action="campaign.queue_stopped",
                entity_type=service.ENTITY,
                entity_id=item.id,
                changes={"messages_not_sent": stopped},
            )
    return item, None
