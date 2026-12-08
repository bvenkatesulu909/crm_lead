"""Campaign figures (MKT-307): numbers only, read from members, messages and delivery events.

A person counts once however often a provider repeats an event. Opens and clicks are not tracked
(ADR 0043). A rate is "unknown" (None), not 0 %, while nothing has been sent."""

import uuid
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ForbiddenError
from app.modules.marketing import message_rules, repository, service
from app.modules.marketing.message_models import (
    CampaignMember,
    MarketingDeliveryEvent,
    MarketingMessage,
)
from app.modules.marketing.models import Campaign

OUTCOMES = ("sent", "delivered", "bounced", "unsubscribed", "complained")
RATES = ("delivered", "bounced", "unsubscribed")


@dataclass(frozen=True)
class Figures:
    member_status: dict[str, int]
    member_added_via: dict[str, int]
    skip_reasons: dict[str, int]
    message_status: dict[str, int]
    outcomes: dict[str, int]

    @property
    def members(self) -> int:
        """Removed people are no longer members."""
        return sum(n for status, n in self.member_status.items() if status != "removed")

    @property
    def rates(self) -> dict[str, float | None]:
        sent = self.outcomes["sent"]
        return {k: round(100 * self.outcomes[k] / sent, 1) if sent else None for k in RATES}


def _tenant(principal: Principal) -> uuid.UUID:
    # Agents may read active campaigns, but not how their audience reacted.
    if principal.tenant_id is None or not principal.has_permission(Permission.MARKETING_WRITE):
        raise ForbiddenError("You may not see campaign reports.")
    return principal.tenant_id


def _figures(
    session: Session, tenant_id: uuid.UUID, campaign_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Figures]:
    """The numbers for these campaigns, in three grouped queries."""
    status: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    via: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    skipped: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    messages: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    outcomes: dict[uuid.UUID, Counter[str]] = {i: Counter() for i in campaign_ids}
    if campaign_ids:
        rows = session.execute(
            select(
                CampaignMember.campaign_id,
                CampaignMember.status,
                CampaignMember.added_via,
                CampaignMember.skip_reason,
                func.count(),
            )
            .where(
                CampaignMember.tenant_id == tenant_id,
                CampaignMember.campaign_id.in_(campaign_ids),
            )
            .group_by(
                CampaignMember.campaign_id,
                CampaignMember.status,
                CampaignMember.added_via,
                CampaignMember.skip_reason,
            )
        )
        for campaign_id, member_status, added_via, reason, count in rows:
            status[campaign_id][member_status] += count
            if member_status != "removed":
                via[campaign_id][added_via] += count
            if reason is not None:
                skipped[campaign_id][reason] += count

        for campaign_id, message_status, count in session.execute(
            select(MarketingMessage.campaign_id, MarketingMessage.status, func.count())
            .where(
                MarketingMessage.tenant_id == tenant_id,
                MarketingMessage.campaign_id.in_(campaign_ids),
            )
            .group_by(MarketingMessage.campaign_id, MarketingMessage.status)
        ):
            messages[campaign_id][message_status] += count

        # Per sent message: did this ever happen to it? (status or any event)
        def happened(kind: str) -> ColumnElement[bool]:
            return (
                select(MarketingDeliveryEvent.id)
                .where(
                    MarketingDeliveryEvent.tenant_id == tenant_id,
                    MarketingDeliveryEvent.message_id == MarketingMessage.id,
                    MarketingDeliveryEvent.event_type == kind,
                )
                .exists()
            )

        for row in session.execute(
            select(
                MarketingMessage.campaign_id,
                func.count(),
                func.count().filter(
                    or_(MarketingMessage.status == "delivered", happened("delivered"))
                ),
                func.count().filter(or_(MarketingMessage.status == "bounced", happened("bounced"))),
                func.count().filter(happened("unsubscribed")),
                func.count().filter(happened("complained")),
            )
            .where(
                MarketingMessage.tenant_id == tenant_id,
                MarketingMessage.campaign_id.in_(campaign_ids),
                MarketingMessage.status.in_(message_rules.SENT_STATUSES),
            )
            .group_by(MarketingMessage.campaign_id)
        ):
            outcomes[row[0]].update(dict(zip(OUTCOMES, row[1:], strict=True)))

    def full(counter: Counter[str], keys: tuple[str, ...]) -> dict[str, int]:
        return {key: counter[key] for key in keys}

    return {
        i: Figures(
            member_status=full(status[i], message_rules.MEMBER_STATUSES),
            member_added_via=full(via[i], message_rules.MEMBER_ADDED_VIA),
            skip_reasons=full(skipped[i], message_rules.SKIP_REASONS),
            message_status=full(messages[i], message_rules.MESSAGE_STATUSES),
            outcomes=full(outcomes[i], OUTCOMES),
        )
        for i in campaign_ids
    }


def campaign_report(
    session: Session, principal: Principal, campaign_id: uuid.UUID
) -> tuple[Campaign, Figures]:
    tenant_id = _tenant(principal)
    campaign = repository.get(session, tenant_id, campaign_id, active_only=False)
    if campaign is None:
        raise service.CampaignNotFoundError
    return campaign, _figures(session, tenant_id, [campaign.id])[campaign.id]


def overview(
    session: Session, principal: Principal, *, limit: int, offset: int
) -> tuple[list[tuple[Campaign, Figures]], int]:
    """Campaigns that are not archived, newest first."""
    tenant_id = _tenant(principal)
    campaigns, total = repository.list_page(
        session,
        tenant_id,
        active_only=False,
        status=None,
        channel=None,
        text=None,
        include_archived=False,
        limit=limit,
        offset=offset,
    )
    figures = _figures(session, tenant_id, [c.id for c in campaigns])
    return [(c, figures[c.id]) for c in campaigns], total
