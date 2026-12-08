"""Campaign members (MKT-303): who is in a campaign. Adding someone never sends anything.

Rules: managers and administrators only; a person is a member once; people the caller cannot
read are "not found" and then nobody is added; members change only while the campaign is a draft
or scheduled, and a scheduled campaign goes back to draft because its approval covered the old
audience. Rows are never deleted: a member is marked ``removed``."""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ConflictError, DomainError, ForbiddenError, NotFoundError
from app.modules.contacts import api as contacts_api
from app.modules.leads import api as leads_api
from app.modules.marketing import member_repository, message_rules, repository, service
from app.modules.marketing.message_models import CampaignMember
from app.modules.marketing.models import Campaign

MAX_PER_REQUEST = 500
# A member who was already written to stays in the history and cannot be taken out.
REMOVABLE = frozenset({"pending", "skipped", "failed"})


class MemberNotFoundError(NotFoundError):
    code = "member_not_found"

    def __init__(self) -> None:
        super().__init__("Campaign member not found.")


class RecipientNotFoundError(NotFoundError):
    code = "recipient_not_found"

    def __init__(self) -> None:
        # The same words for a made-up id, another organisation's person and a hidden one.
        super().__init__("One or more of these contacts or leads were not found. Nothing changed.")


class MemberNotRemovableError(ConflictError):
    code = "member_not_removable"


class InvalidMembersError(DomainError):
    status_code = 422
    code = "invalid_members"


@dataclass(frozen=True)
class AddResult:
    added: int
    restored: int
    already_members: int


def _campaign(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, lock: bool = False
) -> tuple[uuid.UUID, Campaign]:
    # Agents may read active campaigns but never their audience, so reading needs "write" too.
    if principal.tenant_id is None or not principal.has_permission(Permission.MARKETING_WRITE):
        raise ForbiddenError("You may not see or change campaign members.")
    item = repository.get(session, principal.tenant_id, campaign_id, active_only=False, lock=lock)
    if item is None:
        raise service.CampaignNotFoundError
    return principal.tenant_id, item


def _require_changeable(item: Campaign) -> None:
    if item.status not in service.CHANNEL_EDITABLE_STATES:
        raise service.NotEditableError(f"Members of a {item.status} campaign cannot be changed.")


def names(
    session: Session, principal: Principal, members: list[CampaignMember]
) -> dict[uuid.UUID, str]:
    """{contact or lead id: name} for the people the caller may read, in two queries."""
    contact_ids = [m.contact_id for m in members if m.contact_id is not None]
    lead_ids = [m.lead_id for m in members if m.lead_id is not None]
    return {
        **contacts_api.readable_names(session, principal, contact_ids),
        **leads_api.readable_names(session, principal, lead_ids),
    }


def add_members(
    session: Session,
    principal: Principal,
    campaign_id: uuid.UUID,
    *,
    contact_ids: list[uuid.UUID],
    lead_ids: list[uuid.UUID],
) -> AddResult:
    tenant_id, item = _campaign(session, principal, campaign_id, lock=True)
    _require_changeable(item)
    contacts = list(dict.fromkeys(contact_ids))
    leads = list(dict.fromkeys(lead_ids))
    if not 1 <= len(contacts) + len(leads) <= MAX_PER_REQUEST:
        raise InvalidMembersError(f"Choose 1 to {MAX_PER_REQUEST} contacts or leads.")
    if len(contacts_api.readable_names(session, principal, contacts)) != len(contacts) or len(
        leads_api.readable_names(session, principal, leads)
    ) != len(leads):
        raise RecipientNotFoundError

    found = member_repository.existing(session, tenant_id, item.id, contacts, leads)
    known = {m.contact_id or m.lead_id for m in found}
    restored = [m for m in found if m.status == "removed"]
    for member in restored:
        member.status, member.added_via = "pending", "manual"
    new = [
        CampaignMember(tenant_id=tenant_id, campaign_id=item.id, contact_id=i, added_via="manual")
        for i in contacts
        if i not in known
    ] + [
        CampaignMember(tenant_id=tenant_id, campaign_id=item.id, lead_id=i, added_via="manual")
        for i in leads
        if i not in known
    ]
    session.add_all(new)
    session.flush()
    result = AddResult(len(new), len(restored), len(found) - len(restored))
    if new or restored:
        _audit_change(
            session,
            principal,
            item,
            "campaign.members_added",
            {
                "added": [str(m.id) for m in new],
                "restored": [str(m.id) for m in restored],
                "already_members": result.already_members,
            },
        )
    return result


def list_members(
    session: Session,
    principal: Principal,
    campaign_id: uuid.UUID,
    *,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[CampaignMember], int]:
    tenant_id, item = _campaign(session, principal, campaign_id)
    if status is not None and status not in message_rules.MEMBER_STATUSES:
        raise InvalidMembersError("Unknown member status.")
    return member_repository.page(
        session, tenant_id, item.id, status=status, limit=limit, offset=offset
    )


def get_member(
    session: Session, principal: Principal, campaign_id: uuid.UUID, member_id: uuid.UUID
) -> CampaignMember:
    tenant_id, item = _campaign(session, principal, campaign_id)
    member = member_repository.get(session, tenant_id, item.id, member_id)
    if member is None:
        raise MemberNotFoundError
    return member


def remove_member(
    session: Session, principal: Principal, campaign_id: uuid.UUID, member_id: uuid.UUID
) -> CampaignMember:
    tenant_id, item = _campaign(session, principal, campaign_id, lock=True)
    member = member_repository.get(session, tenant_id, item.id, member_id)
    if member is None:
        raise MemberNotFoundError
    _require_changeable(item)
    if member.status not in REMOVABLE:
        raise MemberNotRemovableError(f"A {member.status} member cannot be removed.")
    member.status, member.skip_reason = "removed", None
    session.flush()
    _audit_change(
        session, principal, item, "campaign.member_removed", {"member_id": str(member.id)}
    )
    return member


def _audit_change(
    session: Session,
    principal: Principal,
    item: Campaign,
    action: str,
    changes: dict[str, object],
) -> None:
    """One audit entry with ids only; a scheduled campaign loses its approval here."""
    if item.status == "scheduled":
        service.back_to_draft(item)
        item.version += 1
        changes = {**changes, "status": {"old": "scheduled", "new": "draft"}}
    record_audit(
        session,
        principal,
        action=action,
        entity_type=service.ENTITY,
        entity_id=item.id,
        changes=changes,
    )
    session.flush()
