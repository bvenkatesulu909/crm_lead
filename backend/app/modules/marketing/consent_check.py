"""Who in a campaign may be e-mailed today, and why not (MKT-306). Reads only: nothing is stored,
no member changes status, nothing is sent. Sending will check each person again.

The people are the campaign's members (not removed ones) and the contacts its segment finds now,
each counted once."""

import uuid
from collections import Counter
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ForbiddenError
from app.modules.contacts import api as contacts_api
from app.modules.leads import api as leads_api
from app.modules.marketing import repository, segment_service, send_gate, service
from app.modules.marketing.message_models import CampaignMember


@dataclass(frozen=True)
class Person:
    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    name: str | None
    reason: str | None


@dataclass(frozen=True)
class Result:
    people: list[Person]
    total: int
    reachable: int
    reasons: dict[str, int]


def run(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, limit: int, offset: int
) -> Result:
    tenant_id = principal.tenant_id
    if tenant_id is None or not principal.has_permission(Permission.MARKETING_WRITE):
        raise ForbiddenError("You may not check campaign recipients.")
    campaign = repository.get(session, tenant_id, campaign_id, active_only=False)
    if campaign is None:
        raise service.CampaignNotFoundError

    members = session.execute(
        select(CampaignMember.contact_id, CampaignMember.lead_id).where(
            CampaignMember.tenant_id == tenant_id,
            CampaignMember.campaign_id == campaign.id,
            CampaignMember.status != "removed",
        )
    ).all()
    contacts = (
        segment_service.segment_audience(session, principal, campaign.segment_id)
        if campaign.segment_id is not None
        else {}
    )
    member_contacts = [m.contact_id for m in members if m.contact_id is not None]
    contacts |= contacts_api.mail_states(
        session, principal, [i for i in member_contacts if i not in contacts]
    )
    lead_ids = [m.lead_id for m in members if m.lead_id is not None]
    leads = leads_api.mail_states(session, principal, lead_ids)

    decisions = send_gate.check_many(
        session,
        tenant_id,
        contacts={i: (p.email, p.consent) for i, p in contacts.items()},
        leads={i: (email, answer) for i, (_, email, answer) in leads.items()},
    )
    people = [Person(i, None, p.name, decisions[i].reason) for i, p in contacts.items()]
    people += [Person(None, i, name, decisions[i].reason) for i, (name, _, _) in leads.items()]
    # A member whose record is gone (or hidden from this person) is named by nothing but its id.
    people += [Person(i, None, None, "no_record") for i in member_contacts if i not in contacts]
    people += [Person(None, i, None, "no_record") for i in lead_ids if i not in leads]
    people.sort(key=lambda p: ((p.name or "").lower(), str(p.contact_id or p.lead_id)))

    counted = Counter(p.reason for p in people)
    return Result(
        people=people[offset : offset + limit],
        total=len(people),
        reachable=counted[None],
        reasons={reason: counted[reason] for reason in send_gate.REASONS},
    )
