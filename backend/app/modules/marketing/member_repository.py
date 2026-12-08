"""Queries for campaign members. Every one is bound to the organisation and the campaign."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.modules.marketing.message_models import CampaignMember


def existing(
    session: Session,
    tenant_id: uuid.UUID,
    campaign_id: uuid.UUID,
    contact_ids: list[uuid.UUID],
    lead_ids: list[uuid.UUID],
) -> list[CampaignMember]:
    return list(
        session.scalars(
            select(CampaignMember).where(
                CampaignMember.tenant_id == tenant_id,
                CampaignMember.campaign_id == campaign_id,
                or_(
                    CampaignMember.contact_id.in_(contact_ids),
                    CampaignMember.lead_id.in_(lead_ids),
                ),
            )
        )
    )


def get(
    session: Session, tenant_id: uuid.UUID, campaign_id: uuid.UUID, member_id: uuid.UUID
) -> CampaignMember | None:
    return session.scalars(
        select(CampaignMember).where(
            CampaignMember.tenant_id == tenant_id,
            CampaignMember.campaign_id == campaign_id,
            CampaignMember.id == member_id,
        )
    ).one_or_none()


def page(
    session: Session,
    tenant_id: uuid.UUID,
    campaign_id: uuid.UUID,
    *,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[CampaignMember], int]:
    statement = select(CampaignMember).where(
        CampaignMember.tenant_id == tenant_id, CampaignMember.campaign_id == campaign_id
    )
    if status is not None:
        statement = statement.where(CampaignMember.status == status)
    total = session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    # The id breaks ties: members added together share one creation time.
    ordered = statement.order_by(CampaignMember.created_at, CampaignMember.id)
    return list(session.scalars(ordered.limit(limit).offset(offset))), total
