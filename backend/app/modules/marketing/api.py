"""Public interface of the marketing module. Other modules import only this.

Sprint 1 exposes one read: later sprints (segments, sends) will read campaigns through here, and
the person's own read rules (agents see active campaigns only) still apply.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.modules.marketing import service
from app.modules.marketing.service import CampaignNotFoundError

__all__ = ["CampaignNotFoundError", "campaign_name"]


def campaign_name(session: Session, principal: Principal, campaign_id: uuid.UUID) -> str:
    """The name of a campaign the person may read, else 404."""
    return service.get_campaign(session, principal, campaign_id).name
