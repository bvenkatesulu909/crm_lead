"""/api/v1/marketing - campaigns (Marketing Sprint 1).

Thin layer: permission, then the service; write endpoints commit once. The service decides what
each role may do (archiving needs ``marketing:archive``) and which campaigns an agent may see.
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
from app.modules.marketing import rules, service
from app.modules.marketing.schemas import (
    CampaignCreate,
    CampaignPage,
    CampaignRead,
    CampaignStatusChange,
    CampaignSummary,
    CampaignUpdate,
    ChannelRead,
)

router = APIRouter(prefix="/marketing", tags=["marketing"])
Db = Annotated[Session, Depends(get_db_session)]
Reader = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_READ))]
Writer = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_WRITE))]


@router.get("/summary", summary="Campaign counts for the Marketing dashboard")
def get_summary(principal: Reader, session: Db) -> CampaignSummary:
    by_status = service.summary(session, principal)
    return CampaignSummary(
        total=sum(by_status.values()),
        by_status=by_status,
        channels=[
            ChannelRead(code=c, available=c in rules.IMPLEMENTED_CHANNELS)
            for c in rules.KNOWN_CHANNELS
        ],
    )


@router.get("/campaigns", summary="List campaigns", responses=problem_responses(422))
def list_campaigns(
    principal: Reader,
    session: Db,
    status_filter: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    channel: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    include_archived: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CampaignPage:
    items, total = service.list_campaigns(
        session,
        principal,
        status=status_filter,
        channel=channel,
        text=q,
        include_archived=include_archived,
        limit=limit,
        offset=offset,
    )
    return CampaignPage(
        items=[CampaignRead.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/campaigns",
    status_code=status.HTTP_201_CREATED,
    summary="Create a campaign (always as a draft)",
    responses=problem_responses(403, 409, 422),
)
def create_campaign(body: CampaignCreate, principal: Writer, session: Db) -> CampaignRead:
    item = service.create_campaign(
        session,
        principal,
        name=body.name,
        description=body.description,
        channel=body.channel,
        start_date=body.start_date,
        end_date=body.end_date,
    )
    session.commit()
    return CampaignRead.model_validate(item)


@router.get("/campaigns/{campaign_id}", summary="One campaign", responses=problem_responses(404))
def get_campaign(campaign_id: uuid.UUID, principal: Reader, session: Db) -> CampaignRead:
    return CampaignRead.model_validate(service.get_campaign(session, principal, campaign_id))


@router.patch(
    "/campaigns/{campaign_id}",
    summary="Change a campaign's details",
    responses=problem_responses(403, 404, 409, 422),
)
def update_campaign(
    campaign_id: uuid.UUID, body: CampaignUpdate, principal: Writer, session: Db
) -> CampaignRead:
    item = service.update_campaign(
        session,
        principal,
        campaign_id,
        version=body.version,
        fields=body.model_dump(exclude={"version", "clear"}, exclude_unset=True),
        clear=body.clear,
    )
    session.commit()
    return CampaignRead.model_validate(item)


@router.post(
    "/campaigns/{campaign_id}/status",
    summary="Move a campaign to another status (schedule, start, pause, finish, archive, restore)",
    responses=problem_responses(403, 404, 409, 422),
)
def change_status(
    campaign_id: uuid.UUID, body: CampaignStatusChange, principal: Writer, session: Db
) -> CampaignRead:
    item = service.change_status(
        session, principal, campaign_id, version=body.version, status=body.status
    )
    session.commit()
    return CampaignRead.model_validate(item)
