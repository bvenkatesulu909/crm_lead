"""Public interface of the communications module. Other modules import only from here."""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.config import Settings, get_settings
from app.core.mail import Mailer
from app.core.outbox import DeadJobHandler, Job, JobHandler, PermanentJobError
from app.modules.communications import consent_service, follow_up_rules, repository, rules, service

EMAIL_JOB = service.EMAIL_JOB

__all__ = [
    "active_template_exists",
    "any_template_text",
    "fill_message",
    "sample_recipient",
    "template_text",
    "template_labels",
    "EMAIL_JOB",
    "consent_service",
    "email_failed_handler",
    "email_job_handler",
    "follow_up_replies",
    "follow_up_policy",
    "follow_up_rules",
    "follow_up_problem",
    "inbound_logged_since",
    "render_follow_up",
    "message_brief",
    "queued_text",
    "send_follow_up",
]


def _message_id(job: Job) -> uuid.UUID:
    try:
        return uuid.UUID(str(job.payload["message_id"]))
    except (KeyError, ValueError) as exc:
        raise PermanentJobError("payload without a valid message_id") from exc


def email_job_handler(mailer: Mailer) -> JobHandler:
    """Worker handler for "communication.email": sends one queued e-mail."""

    def handle(session: Session, job: Job) -> None:
        service.run_send_job(session, mailer, tenant_id=job.tenant_id, message_id=_message_id(job))

    return handle


def email_failed_handler() -> DeadJobHandler:
    """Marks the e-mail failed and tells its sender, once the job has given up."""

    def handle(session: Session, job: Job, error: str) -> None:
        service.send_failed(session, job.tenant_id, _message_id(job), error)

    return handle


def _emails_per_hour() -> int:
    """The organisation-wide hourly e-mail limit. A process without a full server configuration
    (a test run, a script) cannot build the settings; it then gets the built-in default, which is
    also what the server uses unless CRM_COMMUNICATION_EMAILS_PER_HOUR says otherwise."""
    try:
        return get_settings().communication_emails_per_hour
    except ValidationError:
        return int(Settings.model_fields["communication_emails_per_hour"].default)


def follow_up_problem(
    session: Session,
    tenant_id: uuid.UUID,
    target_type: str,
    target_id: uuid.UUID,
    template_id: uuid.UUID | None,
) -> str | None:
    """Why a follow-up draft to this lead or contact can't be proposed, or None (ADR 0036)."""
    return service.follow_up_problem(session, tenant_id, target_type, target_id, template_id)


def send_follow_up(
    session: Session,
    principal: Principal,
    *,
    target_type: str,
    target_id: uuid.UUID,
    subject: str,
    body: str,
    template_id: uuid.UUID | None,
) -> uuid.UUID:
    """Queue an approved follow-up through the normal e-mail path, as the approver (ADR 0036):
    the recipient, address, consent and hourly-limit checks and the audit all apply as for any
    other e-mail. Returns the message id."""
    return service.send_follow_up(
        session,
        principal,
        target_type=target_type,
        target_id=target_id,
        subject=subject,
        body=body,
        template_id=template_id,
        hourly_limit=_emails_per_hour(),
    )


def active_template_exists(session: Session, tenant_id: uuid.UUID, template_id: uuid.UUID) -> bool:
    """An active template of this organisation (the only kind a campaign is given)."""
    return repository.active_template_exists(session, tenant_id, template_id)


def template_labels(
    session: Session, tenant_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, bool]]:
    """{template id: (name, is_active)}, for showing a campaign's template."""
    return repository.template_labels(session, tenant_id, ids)


def template_text(
    session: Session, tenant_id: uuid.UUID, template_id: uuid.UUID
) -> tuple[str, str] | None:
    """(subject, body) of an ACTIVE template, placeholders still in place."""
    found = repository.get_active_template(session, tenant_id, template_id)
    return None if found is None else (found.subject, found.body)


def any_template_text(
    session: Session, principal: Principal, template_id: uuid.UUID
) -> tuple[str, str] | None:
    """The same for any template this person may read, deactivated ones included."""
    found = repository.get_readable_template(session, principal, template_id)
    return None if found is None else (found.subject, found.body)


def fill_message(
    subject: str, body: str, values: dict[str, str | None]
) -> tuple[str, str, list[str]]:
    """Placeholders filled in one pass; also the names of those that had no value."""
    filled_subject, first = rules.render(subject, values, single_line=True)
    filled_body, second = rules.render(body, values)
    return filled_subject, filled_body, list(dict.fromkeys(first + second))


def sample_recipient() -> dict[str, str | None]:
    return dict(rules.SAMPLE_RECIPIENT)


def queued_text(
    session: Session, tenant_id: uuid.UUID, message_id: uuid.UUID
) -> tuple[str, str] | None:
    """(subject, text) of a stored message, for the approval's outcome check."""
    return service.stored_text(session, tenant_id, message_id)


def follow_up_policy(session: Session, tenant_id: uuid.UUID) -> follow_up_rules.Policy:
    """The organisation's follow-up settings in force (switched off when none was saved)."""
    return repository.current_follow_up_policy(session, tenant_id)


def inbound_logged_since(
    session: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID, since: datetime | None
) -> bool:
    return repository.inbound_logged_since(session, tenant_id, lead_id, since)


def render_follow_up(
    session: Session,
    automation: Principal,
    template_id: uuid.UUID,
    *,
    first_name: str | None,
    full_name: str,
    company: str | None,
    sender_name: str | None,
    sender_email: str | None,
) -> tuple[str, str] | None:
    return service.render_follow_up(
        session,
        automation,
        template_id,
        first_name=first_name,
        full_name=full_name,
        company=company,
        sender_name=sender_name,
        sender_email=sender_email,
    )


def message_brief(
    session: Session, principal: Principal, message_id: uuid.UUID
) -> tuple[str, str] | None:
    """(subject, link) of an e-mail this principal may see (for notifications), else None."""
    return service.message_brief(session, principal, message_id)


def follow_up_replies(
    session: Session,
    principal: Principal,
    sent: Sequence[tuple[uuid.UUID, datetime]],
    within: timedelta,
) -> list[bool]:
    """For the reports module: did each lead write back within ``within`` after a follow-up
    was approved? Booleans only; the organisation is the reader's own."""
    if principal.tenant_id is None:
        return [False] * len(sent)
    return repository.replies_after(session, principal.tenant_id, sent, within)
