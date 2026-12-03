"""Queries of segments. Every query names the organisation (row-level security is the second wall,
ADR 0009)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.marketing.models import Segment


def get(
    session: Session, tenant_id: uuid.UUID, segment_id: uuid.UUID, *, lock: bool = False
) -> Segment | None:
    query = select(Segment).where(Segment.tenant_id == tenant_id, Segment.id == segment_id)
    if lock:
        query = query.with_for_update()
    return session.scalars(query).first()


def list_page(
    session: Session,
    tenant_id: uuid.UUID,
    *,
    include_archived: bool,
    archived_only: bool = False,
    limit: int,
    offset: int,
) -> tuple[list[Segment], int]:
    base = select(Segment).where(Segment.tenant_id == tenant_id)
    if archived_only:
        base = base.where(Segment.archived_at.is_not(None))
    elif not include_archived:
        base = base.where(Segment.archived_at.is_(None))
    total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    rows = session.scalars(
        base.order_by(Segment.created_at.desc(), Segment.id).limit(limit).offset(offset)
    )
    return list(rows), total


def name_taken(
    session: Session, tenant_id: uuid.UUID, name: str, *, except_id: uuid.UUID | None = None
) -> bool:
    query = (
        select(func.count())
        .select_from(Segment)
        .where(
            Segment.tenant_id == tenant_id,
            func.lower(Segment.name) == name.lower(),
            Segment.archived_at.is_(None),
        )
    )
    if except_id is not None:
        query = query.where(Segment.id != except_id)
    return bool(session.scalar(query))
