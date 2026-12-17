"""Public interface of the marketing module. Other modules import only this.

Sprint 1 exposes one read: later sprints (segments, sends) will read campaigns through here, and
the person's own read rules (agents see active campaigns only) still apply.
"""

import uuid

from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.config import Settings
from app.core.mail import Mailer
from app.core.outbox import DeadJobHandler, JobHandler
from app.modules.marketing import sending_service, sending_worker, service, settings_service
from app.modules.marketing.service import CampaignNotFoundError

SEND_JOB = sending_service.SEND_JOB

__all__ = [
    "SEND_JOB",
    "CampaignNotFoundError",
    "campaign_name",
    "postal_address",
    "send_dead_job_handler",
    "send_job_handler",
]


def send_job_handler(settings: Settings, mailer: Mailer) -> JobHandler:
    """Worker handler for "marketing.send_batch": one limited sending step of a campaign."""
    return sending_worker.job_handler(settings, mailer)


def send_dead_job_handler() -> DeadJobHandler:
    """A sending step that gave up for good pauses its campaign."""
    return sending_worker.dead_job_handler()


def postal_address(session: Session, tenant_id: uuid.UUID) -> str | None:
    """The organisation's postal address for e-mail footers, or None when none is saved."""
    return settings_service.postal_address(session, tenant_id)


def campaign_name(session: Session, principal: Principal, campaign_id: uuid.UUID) -> str:
    """The name of a campaign the person may read, else 404."""
    return service.get_campaign(session, principal, campaign_id).name
