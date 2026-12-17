"""The sending step (Sprint 4, step 3): sends queued campaign messages to the LOCAL inbox.

One job = one limited step. The step sends at most a batch of messages, then asks for the next
step (or finishes the campaign). Before anything is sent it checks, every time:
- the campaign is still ``active`` (paused or finished campaigns send nothing);
- sending is allowed on this server (``sending_problem``: local-test switch on, not production,
  a local mail server). If that changes, the campaign is paused and nothing more goes out;
- India-time quiet hours (the step waits until they end) and the hourly and daily allowance;
- for each person, once more, address + consent + consent ledger + blocked list (``send_gate``).

Every e-mail carries the sender's postal address and the unsubscribe link and headers.
A message is sent at most once per step; if the mail server is down the message stays queued and
the step is tried again later. A crash between handing mail to the server and saving the result
could repeat at most one batch (the usual limit of mail without a provider's acknowledgements).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.config import Settings
from app.core.db import bind_user
from app.core.mail import Mail, Mailer, MailRejectedError, MailUnavailableError
from app.core.outbox import DeadJobHandler, Job, JobHandler, PermanentJobError, enqueue
from app.modules.communications import api as communications_api
from app.modules.identity import api as identity_api
from app.modules.marketing import (
    message_rules,
    repository,
    send_gate,
    sending_rules,
    sending_service,
    service,
    settings_service,
)
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from app.modules.marketing.models import Campaign

logger = logging.getLogger(__name__)
PROVIDER = "local-smtp"
RETRY_AFTER = timedelta(minutes=5)


@dataclass(frozen=True)
class StepResult:
    """What the step did, and when the next one should run (None = the campaign needs no more)."""

    sent: int = 0
    failed: int = 0
    skipped: int = 0
    next_run: datetime | None = None
    finished: bool = False


def _parse(job: Job) -> uuid.UUID:
    try:
        return uuid.UUID(str(job.payload["campaign_id"]))
    except (KeyError, ValueError) as exc:
        raise PermanentJobError("payload of the sending job is not valid") from exc


def _event(
    session: Session, message: MarketingMessage, kind: str, detail: dict[str, str] | None = None
) -> None:
    session.add(
        MarketingDeliveryEvent(
            tenant_id=message.tenant_id,
            message_id=message.id,
            channel=sending_service.CHANNEL,
            event_type=kind,
            occurred_at=datetime.now(UTC),
            detail=detail or {},
        )
    )


def _counts(session: Session, tenant_id: uuid.UUID, now: datetime) -> tuple[int, int]:
    """How many were sent in the last hour and since midnight India time (this organisation)."""
    midnight = now.astimezone(sending_rules.IST).replace(hour=0, minute=0, second=0, microsecond=0)

    def sent_since(moment: datetime) -> int:
        return (
            session.scalar(
                select(func.count())
                .select_from(MarketingMessage)
                .where(
                    MarketingMessage.tenant_id == tenant_id,
                    MarketingMessage.status.in_(message_rules.SENT_STATUSES),
                    MarketingMessage.sent_at >= moment,
                )
            )
            or 0
        )

    return sent_since(now - timedelta(hours=1)), sent_since(midnight)


def _pause(session: Session, actor: Principal, campaign: Campaign, reason: str) -> None:
    campaign.status = "paused"
    campaign.version += 1
    record_audit(
        session,
        actor,
        action="campaign.send_stopped",
        entity_type=service.ENTITY,
        entity_id=campaign.id,
        changes={"status": {"old": "active", "new": "paused"}, "reason": reason},
    )


def _remaining(session: Session, tenant_id: uuid.UUID, campaign_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(MarketingMessage)
            .where(
                MarketingMessage.tenant_id == tenant_id,
                MarketingMessage.campaign_id == campaign_id,
                MarketingMessage.status == "queued",
            )
        )
        or 0
    )


def _build_mail(
    session: Session,
    settings: Settings,
    message: MarketingMessage,
    member: CampaignMember,
    address: str,
) -> Mail:
    """The e-mail exactly as it goes out: the stored words + footer + unsubscribe headers."""
    token = communications_api.consent_service.make_link_token(
        settings,
        tenant_id=message.tenant_id,
        contact_id=member.contact_id,
        lead_id=member.lead_id,
    )
    page, one_click = sending_rules.unsubscribe_urls(
        settings.web_app_url, settings.api_public_url, token
    )
    body = sending_rules.with_footer(
        message.body, settings_service.postal_address(session, message.tenant_id), page
    )
    return Mail(
        to=(address,),
        subject=message.subject,
        text=body,
        headers=sending_rules.unsubscribe_headers(one_click),
    )


def run_step(
    session: Session,
    tenant_id: uuid.UUID,
    campaign_id: uuid.UUID,
    settings: Settings,
    mailer: Mailer,
    now: datetime | None = None,
) -> StepResult:
    now = now or datetime.now(UTC)
    campaign = repository.get(session, tenant_id, campaign_id, active_only=False, lock=True)
    if campaign is None or campaign.status != "active":
        return StepResult()
    # Work (and its audit entries) is done as the organisation's Automation identity.
    automation = identity_api.automation_principal(session, tenant_id)
    problem = sending_service.sending_problem(settings)
    if problem is not None:
        _pause(session, automation, campaign, "sending_not_allowed")
        return StepResult()

    start, end = settings.marketing_quiet_start_hour, settings.marketing_quiet_end_hour
    if sending_rules.in_quiet_hours(now, start, end):
        return StepResult(next_run=sending_rules.next_open(now, start, end))
    hourly, daily = _counts(session, tenant_id, now)
    allowed = sending_rules.allowance(
        sent_last_hour=hourly,
        sent_today=daily,
        hourly=settings.marketing_hourly_limit,
        daily=settings.marketing_daily_limit,
        batch=settings.marketing_batch_size,
    )
    if allowed == 0:
        return StepResult(next_run=now + RETRY_AFTER)

    # People are re-checked as that identity, which may read every lead.
    if automation.user_id is not None:
        bind_user(session, automation.user_id, "all")

    rows = list(
        session.execute(
            select(MarketingMessage, CampaignMember)
            .join(
                CampaignMember,
                (CampaignMember.tenant_id == MarketingMessage.tenant_id)
                & (CampaignMember.id == MarketingMessage.member_id),
            )
            .where(
                MarketingMessage.tenant_id == tenant_id,
                MarketingMessage.campaign_id == campaign_id,
                MarketingMessage.status == "queued",
            )
            .order_by(MarketingMessage.seq)
            .limit(allowed)
            .with_for_update(of=MarketingMessage, skip_locked=True)
        ).all()
    )
    sent = failed = skipped = 0
    for message, member in rows:
        decision = send_gate.check(
            session, tenant_id, contact_id=member.contact_id, lead_id=member.lead_id
        )
        if not decision.allowed or decision.address is None:
            reason = str(decision.reason or "no_email")
            message.status, message.error_code = "suppressed", reason
            member.status = "skipped"
            member.skip_reason = sending_service.SKIP_FOR_REASON.get(reason, "consent_withdrawn")
            _event(session, message, "failed", {"code": reason})
            skipped += 1
            continue
        try:
            mail = _build_mail(session, settings, message, member, decision.address)
            mailer.send(mail)
        except MailUnavailableError:
            # The server is not answering: leave this and the rest queued and try again later.
            logger.warning("campaign mail server unavailable; step will be retried")
            return StepResult(sent=sent, failed=failed, skipped=skipped, next_run=now + RETRY_AFTER)
        except (MailRejectedError, ValueError) as exc:
            code = "rejected" if isinstance(exc, MailRejectedError) else "message_not_valid"
            message.status, message.error_code = "failed", code
            member.status = "failed"
            _event(session, message, "failed", {"code": code})
            failed += 1
            continue
        message.status = "sent"
        message.sent_at = datetime.now(UTC)
        message.provider = PROVIDER
        member.status = "sent"
        _event(session, message, "sent")
        sent += 1
    session.flush()

    if _remaining(session, tenant_id, campaign_id) == 0:
        campaign.status = "completed"
        campaign.version += 1
        record_audit(
            session,
            automation,
            action="campaign.completed",
            entity_type=service.ENTITY,
            entity_id=campaign.id,
            changes={"status": {"old": "active", "new": "completed"}, "sent": sent},
        )
        return StepResult(sent=sent, failed=failed, skipped=skipped, finished=True)
    return StepResult(
        sent=sent,
        failed=failed,
        skipped=skipped,
        next_run=now + timedelta(seconds=settings.marketing_batch_pause_seconds),
    )


def job_handler(settings: Settings, mailer: Mailer) -> JobHandler:
    def handle(session: Session, job: Job) -> None:
        campaign_id = _parse(job)
        result = run_step(session, job.tenant_id, campaign_id, settings, mailer)
        if result.next_run is not None:
            enqueue(
                session,
                tenant_id=job.tenant_id,
                kind=sending_service.SEND_JOB,
                payload={"campaign_id": str(campaign_id)},
                run_after=result.next_run,
            )

    return handle


def dead_job_handler() -> DeadJobHandler:
    """The sending step gave up for good: the campaign is paused so nothing half-happens."""

    def handle(session: Session, job: Job, error: str) -> None:
        try:
            campaign_id = _parse(job)
        except PermanentJobError:
            return
        campaign = repository.get(session, job.tenant_id, campaign_id, active_only=False, lock=True)
        if campaign is not None and campaign.status == "active":
            actor = identity_api.automation_principal(session, job.tenant_id)
            _pause(session, actor, campaign, "sending_error")

    return handle
