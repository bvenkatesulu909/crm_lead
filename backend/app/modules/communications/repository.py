"""Queries for templates and messages, always inside one tenant."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.search import escape_like
from app.modules.communications import follow_up_rules
from app.modules.communications.models import EmailMessage, EmailTemplate, FollowUpPolicy
from app.modules.communications.policies import readable_messages, readable_templates


def get_readable_message(
    session: Session, principal: Principal, message_id: uuid.UUID
) -> EmailMessage | None:
    return session.scalars(
        select(EmailMessage).where(EmailMessage.id == message_id, readable_messages(principal))
    ).one_or_none()


def get_message_for_update(
    session: Session, tenant_id: uuid.UUID, message_id: uuid.UUID
) -> EmailMessage | None:
    """For the worker: the row is locked, so two runs of the same job can't both send it."""
    return session.scalars(
        select(EmailMessage)
        .where(EmailMessage.tenant_id == tenant_id, EmailMessage.id == message_id)
        .with_for_update()
    ).one_or_none()


def sent_since(session: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, since: datetime) -> int:
    """How many e-mails this person queued since ``since`` (for the hourly limit)."""
    return (
        session.scalar(
            select(func.count())
            .select_from(EmailMessage)
            .where(
                EmailMessage.tenant_id == tenant_id,
                EmailMessage.sent_by_user_id == user_id,
                EmailMessage.direction == "outbound",
                EmailMessage.created_at >= since,
            )
        )
        or 0
    )


def active_template_exists(session: Session, tenant_id: uuid.UUID, template_id: uuid.UUID) -> bool:
    return (
        session.scalar(
            select(EmailTemplate.id).where(
                EmailTemplate.tenant_id == tenant_id,
                EmailTemplate.id == template_id,
                EmailTemplate.is_active.is_(True),
            )
        )
        is not None
    )


def template_labels(
    session: Session, tenant_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, bool]]:
    """{template id: (name, is_active)} for these ids, in one query."""
    if not ids:
        return {}
    rows = session.execute(
        select(EmailTemplate.id, EmailTemplate.name, EmailTemplate.is_active).where(
            EmailTemplate.tenant_id == tenant_id, EmailTemplate.id.in_(ids)
        )
    )
    return {row.id: (row.name, bool(row.is_active)) for row in rows}


def get_readable_template(
    session: Session, principal: Principal, template_id: uuid.UUID
) -> EmailTemplate | None:
    return session.scalars(
        select(EmailTemplate).where(EmailTemplate.id == template_id, readable_templates(principal))
    ).one_or_none()


def list_templates(
    session: Session, principal: Principal, *, include_inactive: bool
) -> Sequence[EmailTemplate]:
    statement = select(EmailTemplate).where(readable_templates(principal))
    if not include_inactive:
        statement = statement.where(EmailTemplate.is_active.is_(True))
    return session.scalars(statement.order_by(EmailTemplate.name, EmailTemplate.id)).all()


def template_name_taken(
    session: Session, tenant_id: uuid.UUID, name: str, except_id: uuid.UUID | None
) -> bool:
    statement = select(EmailTemplate.id).where(
        EmailTemplate.tenant_id == tenant_id, EmailTemplate.name == name
    )
    if except_id is not None:
        statement = statement.where(EmailTemplate.id != except_id)
    return session.scalar(statement) is not None


@dataclass(frozen=True)
class MessageFilters:
    q: str | None = None
    status: str | None = None
    direction: str | None = None
    sent_by_user_id: uuid.UUID | None = None
    limit: int = 50
    offset: int = 0


def _page(
    session: Session, statement: Select[EmailMessage], limit: int, offset: int
) -> tuple[Sequence[EmailMessage], int]:
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    items = session.scalars(
        statement.order_by(EmailMessage.seq.desc()).limit(limit).offset(offset)
    ).all()
    return items, total


def search_messages(
    session: Session, principal: Principal, filters: MessageFilters
) -> tuple[Sequence[EmailMessage], int]:
    """The Communication Center list: the policy and every filter are part of the SQL query."""
    statement = select(EmailMessage).where(readable_messages(principal))
    if filters.q:
        statement = statement.where(
            EmailMessage.subject.ilike(f"%{escape_like(filters.q)}%", escape="\\")
        )
    if filters.status:
        statement = statement.where(EmailMessage.status == filters.status)
    if filters.direction:
        statement = statement.where(EmailMessage.direction == filters.direction)
    if filters.sent_by_user_id:
        statement = statement.where(EmailMessage.sent_by_user_id == filters.sent_by_user_id)
    return _page(session, statement, filters.limit, filters.offset)


def record_history(
    session: Session,
    tenant_id: uuid.UUID,
    belongs_to_record: ColumnElement[bool],
    *,
    limit: int,
    offset: int,
) -> tuple[Sequence[EmailMessage], int]:
    """Every e-mail of one record. The caller has already checked the record may be read."""
    statement = select(EmailMessage).where(EmailMessage.tenant_id == tenant_id, belongs_to_record)
    return _page(session, statement, limit, offset)


# --- follow-up settings (ADR 0036) ----------------------------------------------------------


def _policy_of(row: FollowUpPolicy) -> follow_up_rules.Policy:
    return follow_up_rules.Policy(
        enabled=row.enabled,
        monthly_cap=row.monthly_cap,
        daily_cap=row.daily_cap,
        pending_cap=row.pending_cap,
        expiry_days=row.expiry_days,
        cooldown_days=row.cooldown_days,
        template_id=row.template_id,
    )


def current_follow_up_policy(session: Session, tenant_id: uuid.UUID) -> follow_up_rules.Policy:
    """The settings in force: the newest row, or the default (switched off) when none was saved."""
    row = session.scalars(
        select(FollowUpPolicy)
        .where(FollowUpPolicy.tenant_id == tenant_id)
        .order_by(FollowUpPolicy.seq.desc())
        .limit(1)
    ).one_or_none()
    return follow_up_rules.Policy() if row is None else _policy_of(row)


def follow_up_policy_version(session: Session, tenant_id: uuid.UUID) -> int:
    """The ``seq`` of the settings in force (0 when none was ever saved): a screen sends it back
    so that two administrators cannot overwrite each other unseen."""
    seq = session.scalars(
        select(FollowUpPolicy.seq)
        .where(FollowUpPolicy.tenant_id == tenant_id)
        .order_by(FollowUpPolicy.seq.desc())
        .limit(1)
    ).one_or_none()
    return int(seq or 0)


def add_follow_up_policy(
    session: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    policy: follow_up_rules.Policy,
) -> FollowUpPolicy:
    """Store a new version of the settings. Numbers outside their bounds are refused here
    before the database would refuse them (it checks them again)."""
    problems = policy.problems()
    if problems:
        raise ValueError("outside the allowed range: " + ", ".join(problems))
    row = FollowUpPolicy(
        tenant_id=tenant_id,
        created_by_user_id=user_id,
        enabled=policy.enabled,
        monthly_cap=policy.monthly_cap,
        daily_cap=policy.daily_cap,
        pending_cap=policy.pending_cap,
        expiry_days=policy.expiry_days,
        cooldown_days=policy.cooldown_days,
        template_id=policy.template_id,
    )
    session.add(row)
    session.flush()
    return row


def follow_up_policy_history(
    session: Session, tenant_id: uuid.UUID, limit: int = 50
) -> Sequence[FollowUpPolicy]:
    return session.scalars(
        select(FollowUpPolicy)
        .where(FollowUpPolicy.tenant_id == tenant_id)
        .order_by(FollowUpPolicy.seq.desc())
        .limit(limit)
    ).all()


def inbound_logged_since(
    session: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID, since: datetime | None
) -> bool:
    """Has the lead written to us (a received e-mail someone logged) since ``since``, or ever?"""
    conditions = [
        EmailMessage.tenant_id == tenant_id,
        EmailMessage.lead_id == lead_id,
        EmailMessage.direction == "inbound_logged",
    ]
    if since is not None:
        conditions.append(EmailMessage.created_at >= since)
    return session.scalar(select(EmailMessage.id).where(*conditions).limit(1)) is not None


def get_active_template(
    session: Session, tenant_id: uuid.UUID, template_id: uuid.UUID
) -> EmailTemplate | None:
    return session.scalars(
        select(EmailTemplate).where(
            EmailTemplate.tenant_id == tenant_id,
            EmailTemplate.id == template_id,
            EmailTemplate.is_active.is_(True),
        )
    ).one_or_none()


def replies_after(
    session: Session,
    tenant_id: uuid.UUID,
    sent: Sequence[tuple[uuid.UUID, datetime]],
    within: timedelta,
) -> list[bool]:
    """For each (lead, moment): did the lead write to us (a received e-mail someone logged) within
    ``within`` after that moment? One query for all of them; the answer keeps the input's order."""
    if not sent:
        return []
    leads = {lead for lead, _ in sent}
    earliest = min(moment for _, moment in sent)
    logged: dict[uuid.UUID, list[datetime]] = {}
    for lead, created in session.execute(
        select(EmailMessage.lead_id, EmailMessage.created_at).where(
            EmailMessage.tenant_id == tenant_id,
            EmailMessage.direction == "inbound_logged",
            EmailMessage.lead_id.in_(leads),
            EmailMessage.created_at >= earliest,
        )
    ).all():
        if lead is not None:
            logged.setdefault(lead, []).append(created)
    return [
        any(moment <= at < moment + within for at in logged.get(lead, ())) for lead, moment in sent
    ]
