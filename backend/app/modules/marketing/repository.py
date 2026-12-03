"""Queries of campaigns. Every query names the organisation (row-level security is the second
wall, ADR 0009). The agent rule - only active campaigns - is applied here, in SQL."""

import uuid

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.modules.marketing.models import Campaign, Segment


def _scope(tenant_id: uuid.UUID, *, active_only: bool) -> list[ColumnElement[bool]]:
    conditions = [Campaign.tenant_id == tenant_id]
    if active_only:
        conditions.append(Campaign.status == "active")
    return conditions


def get(
    session: Session,
    tenant_id: uuid.UUID,
    campaign_id: uuid.UUID,
    *,
    active_only: bool,
    lock: bool = False,
) -> Campaign | None:
    query = select(Campaign).where(
        Campaign.id == campaign_id, *_scope(tenant_id, active_only=active_only)
    )
    if lock:
        query = query.with_for_update()
    return session.scalars(query).first()


def list_page(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    active_only: bool,
    status: str | None,
    channel: str | None,
    text: str | None,
    include_archived: bool,
    segment_id: uuid.UUID | None = None,
    limit: int,
    offset: int,
) -> tuple[list[Campaign], int]:
    base = select(Campaign).where(*_scope(tenant_id, active_only=active_only))
    if segment_id is not None:
        base = base.where(Campaign.segment_id == segment_id)
    if status is not None:
        base = base.where(Campaign.status == status)
    elif not include_archived:
        base = base.where(Campaign.status != "archived")
    if channel is not None:
        base = base.where(Campaign.channel == channel)
    if text:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        base = base.where(Campaign.name.ilike(f"%{escaped}%", escape="\\"))
    total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = session.scalars(
        base.order_by(Campaign.created_at.desc(), Campaign.id).limit(limit).offset(offset)
    )
    return list(rows), total


def name_taken(
    session: Session, tenant_id: uuid.UUID, name: str, *, except_id: uuid.UUID | None = None
) -> bool:
    query = (
        select(func.count())
        .select_from(Campaign)
        .where(
            Campaign.tenant_id == tenant_id,
            func.lower(Campaign.name) == name.lower(),
            Campaign.status != "archived",
        )
    )
    if except_id is not None:
        query = query.where(Campaign.id != except_id)
    return bool(session.scalar(query))


def counts_by_status(
    session: Session, tenant_id: uuid.UUID, *, active_only: bool
) -> dict[str, int]:
    query = select(Campaign.status, func.count()).where(Campaign.tenant_id == tenant_id)
    if active_only:
        query = query.where(Campaign.status == "active")
    return {status: int(n) for status, n in session.execute(query.group_by(Campaign.status))}


def live_segment_exists(session: Session, tenant_id: uuid.UUID, segment_id: uuid.UUID) -> bool:
    """A segment of this organisation that is not archived (the only kind a campaign is given)."""
    return bool(
        session.scalar(
            select(func.count())
            .select_from(Segment)
            .where(
                Segment.tenant_id == tenant_id,
                Segment.id == segment_id,
                Segment.archived_at.is_(None),
            )
        )
    )


def segment_labels(
    session: Session, tenant_id: uuid.UUID, ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, bool]]:
    """{segment id: (name, archived)} for these ids, in one query."""
    if not ids:
        return {}
    rows = session.execute(
        select(Segment.id, Segment.name, Segment.archived_at).where(
            Segment.tenant_id == tenant_id, Segment.id.in_(ids)
        )
    )
    return {row.id: (row.name, row.archived_at is not None) for row in rows}
