"""/api/v1/marketing/segments - audience segments (Marketing Sprint 2).

Thin layer: permission, then the service; write endpoints commit once. Counts are numbers only and
are made over the contacts the signed-in person may read. Sales agents get 403 everywhere.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.db import get_db_session
from app.core.errors import problem_responses
from app.modules.identity.api import require_any_permission
from app.modules.marketing import segment_rules, segment_service
from app.modules.marketing.models import Segment
from app.modules.marketing.schemas import (
    AudienceCounts,
    SegmentArchive,
    SegmentCreate,
    SegmentPage,
    SegmentPeoplePage,
    SegmentPerson,
    SegmentPreviewRequest,
    SegmentRead,
    SegmentUpdate,
)

router = APIRouter(prefix="/marketing/segments", tags=["marketing"])
Db = Annotated[Session, Depends(get_db_session)]
Writer = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_WRITE))]


def _read(session: Session, principal: Principal, item: Segment, *, counts: bool) -> SegmentRead:
    conditions = segment_service.conditions_of(item)
    return SegmentRead(
        id=item.id,
        name=item.name,
        description=item.description,
        conditions=conditions.as_json(),
        summary=segment_rules.describe(conditions),
        created_by=item.created_by,
        archived_at=item.archived_at,
        version=item.version,
        created_at=item.created_at,
        updated_at=item.updated_at,
        audience=AudienceCounts(**segment_service.count(session, principal, conditions))
        if counts
        else None,
    )


@router.get("", summary="List segments", responses=problem_responses(403))
def list_segments(
    principal: Writer,
    session: Db,
    include_archived: bool = False,
    archived_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SegmentPage:
    items, total = segment_service.list_segments(
        session,
        principal,
        include_archived=include_archived,
        archived_only=archived_only,
        limit=limit,
        offset=offset,
    )
    return SegmentPage(
        items=[_read(session, principal, i, counts=False) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/preview",
    summary="Count who a set of conditions would reach, without saving anything",
    responses=problem_responses(403, 422),
)
def preview(body: SegmentPreviewRequest, principal: Writer, session: Db) -> AudienceCounts:
    return AudienceCounts(**segment_service.preview(session, principal, body.conditions))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Save a segment",
    responses=problem_responses(403, 409, 422),
)
def create_segment(body: SegmentCreate, principal: Writer, session: Db) -> SegmentRead:
    item = segment_service.create_segment(
        session,
        principal,
        name=body.name,
        description=body.description,
        conditions=body.conditions,
    )
    session.commit()
    return _read(session, principal, item, counts=True)


@router.get(
    "/{segment_id}", summary="One segment with its counts", responses=problem_responses(403, 404)
)
def get_segment(segment_id: uuid.UUID, principal: Writer, session: Db) -> SegmentRead:
    return _read(
        session, principal, segment_service.get_segment(session, principal, segment_id), counts=True
    )


@router.patch(
    "/{segment_id}",
    summary="Change a segment",
    responses=problem_responses(403, 404, 409, 422),
)
def update_segment(
    segment_id: uuid.UUID, body: SegmentUpdate, principal: Writer, session: Db
) -> SegmentRead:
    item = segment_service.update_segment(
        session,
        principal,
        segment_id,
        version=body.version,
        name=body.name,
        description=body.description,
        clear_description=body.clear_description,
        conditions=body.conditions,
    )
    session.commit()
    return _read(session, principal, item, counts=True)


@router.post(
    "/{segment_id}/archive",
    summary="Archive a segment (it is never deleted)",
    responses=problem_responses(403, 404, 409),
)
def archive_segment(
    segment_id: uuid.UUID, body: SegmentArchive, principal: Writer, session: Db
) -> SegmentRead:
    item = segment_service.archive_segment(session, principal, segment_id, version=body.version)
    session.commit()
    return _read(session, principal, item, counts=False)


@router.get(
    "/{segment_id}/people",
    summary="Who matches a segment now, and whether each can be e-mailed",
    responses=problem_responses(403, 404, 422),
)
def segment_people(
    segment_id: uuid.UUID,
    principal: Writer,
    session: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SegmentPeoplePage:
    rows, total = segment_service.people(session, principal, segment_id, limit=limit, offset=offset)
    return SegmentPeoplePage(
        items=[
            SegmentPerson(contact_id=i, name=n, reachable=r is None, reason=r) for i, n, r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
