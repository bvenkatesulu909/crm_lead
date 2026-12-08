"""HTTP for campaign members (MKT-303). Rules live in ``member_service``."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.db import get_db_session
from app.core.errors import problem_responses
from app.modules.identity.api import require_any_permission
from app.modules.marketing import member_service
from app.modules.marketing.message_models import CampaignMember
from app.modules.marketing.schemas import MemberAdd, MemberAddResult, MemberPage, MemberRead

router = APIRouter(prefix="/marketing/campaigns/{campaign_id}/members", tags=["marketing"])
Db = Annotated[Session, Depends(get_db_session)]
Writer = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_WRITE))]


def _reads(session: Session, principal: Principal, items: list[CampaignMember]) -> list[MemberRead]:
    names = member_service.names(session, principal, items)
    return [
        MemberRead.model_validate(m).model_copy(
            update={"name": names.get(m.contact_id or m.lead_id or m.id)}
        )
        for m in items
    ]


@router.post(
    "",
    summary="Add contacts and leads to a campaign (nothing is sent)",
    responses=problem_responses(403, 404, 409, 422),
)
def add_members(
    campaign_id: uuid.UUID, body: MemberAdd, principal: Writer, session: Db
) -> MemberAddResult:
    result = member_service.add_members(
        session,
        principal,
        campaign_id,
        contact_ids=body.contact_ids,
        lead_ids=body.lead_ids,
    )
    session.commit()
    return MemberAddResult.model_validate(result)


@router.get("", summary="List campaign members", responses=problem_responses(403, 404, 422))
def list_members(
    campaign_id: uuid.UUID,
    principal: Writer,
    session: Db,
    status_filter: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MemberPage:
    items, total = member_service.list_members(
        session, principal, campaign_id, status=status_filter, limit=limit, offset=offset
    )
    return MemberPage(
        items=_reads(session, principal, items), total=total, limit=limit, offset=offset
    )


@router.get("/{member_id}", summary="One member", responses=problem_responses(403, 404))
def get_member(
    campaign_id: uuid.UUID, member_id: uuid.UUID, principal: Writer, session: Db
) -> MemberRead:
    member = member_service.get_member(session, principal, campaign_id, member_id)
    return _reads(session, principal, [member])[0]


@router.post(
    "/{member_id}/remove",
    summary="Take a member out of a campaign (the row is kept)",
    responses=problem_responses(403, 404, 409),
)
def remove_member(
    campaign_id: uuid.UUID, member_id: uuid.UUID, principal: Writer, session: Db
) -> MemberRead:
    member = member_service.remove_member(session, principal, campaign_id, member_id)
    session.commit()
    return _reads(session, principal, [member])[0]
