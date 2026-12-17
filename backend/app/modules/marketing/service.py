"""Marketing campaigns (Sprint 1): create, read, change, move through the status flow, archive.

Who may do what (checked here, not only in the router):
- ``marketing:read`` reads. A person without ``marketing:write`` (a sales agent) only ever sees
  ACTIVE campaigns: other states are filtered in SQL and look like "not found".
- ``marketing:write`` (managers, administrators) creates, changes and schedules campaigns.
- ``marketing:archive`` (administrators) archives and restores. Nothing is hard-deleted.
The service never commits; the router commits once.
"""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ConflictError, DomainError, ForbiddenError, NotFoundError
from app.modules.accounts import api as accounts_api
from app.modules.communications import api as communications_api
from app.modules.contacts import api as contacts_api
from app.modules.identity import api as identity_api
from app.modules.marketing import repository, rules, sending_rules, settings_service
from app.modules.marketing.models import Campaign

ENTITY = "campaign"
EDITABLE_STATES = frozenset({"draft", "scheduled", "active", "paused"})
CHANNEL_EDITABLE_STATES = frozenset({"draft", "scheduled"})
CLEARABLE = frozenset({"description", "start_date", "end_date", "segment_id", "template_id"})
MAX_PAGE = 100


class CampaignNotFoundError(NotFoundError):
    code = "campaign_not_found"

    def __init__(self) -> None:
        # One answer for a missing campaign, another organisation's and one an agent may not see.
        super().__init__("There is no such campaign.")


class InvalidCampaignError(DomainError):
    status_code = 422
    code = "invalid_campaign"


class ChannelNotAvailableError(DomainError):
    status_code = 422
    code = "channel_not_available"


class NameTakenError(ConflictError):
    code = "campaign_name_taken"

    def __init__(self) -> None:
        super().__init__("A campaign with this name already exists.")


class InvalidStatusMoveError(ConflictError):
    code = "invalid_status_move"


class TemplateNotAvailableError(DomainError):
    status_code = 422
    code = "template_not_available"

    def __init__(self) -> None:
        # The same words for a made-up id, another organisation's template and an inactive one.
        super().__init__("Choose an e-mail template that exists and is active.")


class NoMessageError(DomainError):
    status_code = 422
    code = "campaign_has_no_message"

    def __init__(self) -> None:
        super().__init__("Choose an e-mail template to see the message.")


class SegmentNotAvailableError(DomainError):
    status_code = 422
    code = "segment_not_available"

    def __init__(self) -> None:
        # The same words for a made-up id, another organisation's segment and an archived one.
        super().__init__("Choose a segment that exists and is not archived.")


class NotEditableError(ConflictError):
    code = "campaign_not_editable"


class VersionConflictError(ConflictError):
    code = "version_conflict"

    def __init__(self) -> None:
        super().__init__("The campaign was changed by someone else. Reload it and try again.")


def _require(principal: Principal, permission: Permission, message: str) -> uuid.UUID:
    if principal.tenant_id is None or principal.user_id is None:
        raise ForbiddenError("Campaigns belong to people in an organisation.")
    if not principal.has_permission(permission):
        raise ForbiddenError(message)
    return principal.tenant_id


def _active_only(principal: Principal) -> bool:
    """Read-only people (sales agents) see active campaigns only."""
    return not principal.has_permission(Permission.MARKETING_WRITE)


def _check_values(name: str, description: str | None, channel: str) -> tuple[str, str | None, str]:
    try:
        return (
            rules.clean_name(name),
            rules.clean_description(description),
            rules.check_channel(channel),
        )
    except rules.UnsupportedChannelError as exc:
        raise ChannelNotAvailableError(str(exc)) from None
    except rules.InvalidCampaignError as exc:
        raise InvalidCampaignError(str(exc)) from None


def _check_dates(start: date | None, end: date | None) -> None:
    try:
        rules.check_dates(start, end)
    except rules.InvalidCampaignError as exc:
        raise InvalidCampaignError(str(exc)) from None


def get_campaign(session: Session, principal: Principal, campaign_id: uuid.UUID) -> Campaign:
    tenant_id = _require(principal, Permission.MARKETING_READ, "You may not read campaigns.")
    found = repository.get(session, tenant_id, campaign_id, active_only=_active_only(principal))
    if found is None:
        raise CampaignNotFoundError
    return found


def list_campaigns(
    session: Session,
    principal: Principal,
    *,
    status: str | None = None,
    channel: str | None = None,
    text: str | None = None,
    include_archived: bool = False,
    segment_id: uuid.UUID | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Campaign], int]:
    tenant_id = _require(principal, Permission.MARKETING_READ, "You may not read campaigns.")
    if status is not None:
        try:
            rules.check_status(status)
        except rules.InvalidCampaignError as exc:
            raise InvalidCampaignError(str(exc)) from None
    return repository.list_page(
        session,
        tenant_id,
        active_only=_active_only(principal),
        status=status,
        channel=channel,
        text=text.strip() if text else None,
        include_archived=include_archived,
        # Sales agents never see segments, so they cannot filter by one either (ignored).
        segment_id=None if _active_only(principal) else segment_id,
        limit=max(1, min(limit, MAX_PAGE)),
        offset=max(0, offset),
    )


def summary(session: Session, principal: Principal) -> dict[str, int]:
    tenant_id = _require(principal, Permission.MARKETING_READ, "You may not read campaigns.")
    return repository.counts_by_status(session, tenant_id, active_only=_active_only(principal))


def create_campaign(
    session: Session,
    principal: Principal,
    *,
    name: str,
    description: str | None,
    channel: str,
    start_date: date | None,
    end_date: date | None,
    segment_id: uuid.UUID | None = None,
    template_id: uuid.UUID | None = None,
) -> Campaign:
    tenant_id = _require(principal, Permission.MARKETING_WRITE, "You may not create campaigns.")
    created_by = principal.user_id
    if created_by is None:  # _require already refused this; it also narrows the type
        raise ForbiddenError("Campaigns belong to people in an organisation.")
    clean_name, clean_description, clean_channel = _check_values(name, description, channel)
    _check_dates(start_date, end_date)
    if repository.name_taken(session, tenant_id, clean_name):
        raise NameTakenError
    _check_segment(session, tenant_id, segment_id)
    _check_template(session, tenant_id, template_id)
    item = Campaign(
        tenant_id=tenant_id,
        created_by=created_by,
        name=clean_name,
        description=clean_description,
        channel=clean_channel,
        status="draft",
        start_date=start_date,
        end_date=end_date,
        segment_id=segment_id,
        template_id=template_id,
    )
    session.add(item)
    session.flush()
    record_audit(
        session,
        principal,
        action="campaign.created",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={
            "name": clean_name,
            "channel": clean_channel,
            "status": "draft",
            **({"segment_id": segment_id} if segment_id is not None else {}),
            **({"template_id": template_id} if template_id is not None else {}),
        },
    )
    return item


def _check_segment(session: Session, tenant_id: uuid.UUID, segment_id: uuid.UUID | None) -> None:
    if segment_id is not None and not repository.live_segment_exists(
        session, tenant_id, segment_id
    ):
        raise SegmentNotAvailableError


def _check_template(session: Session, tenant_id: uuid.UUID, template_id: uuid.UUID | None) -> None:
    if template_id is not None and not communications_api.active_template_exists(
        session, tenant_id, template_id
    ):
        raise TemplateNotAvailableError


def template_labels(
    session: Session, principal: Principal, items: list[Campaign]
) -> dict[uuid.UUID, tuple[str, bool]]:
    """Names of the templates these campaigns use - only for people who may change campaigns."""
    if _active_only(principal) or principal.tenant_id is None:
        return {}
    ids = {c.template_id for c in items if c.template_id is not None}
    return communications_api.template_labels(session, principal.tenant_id, ids)


def segment_labels(
    session: Session, principal: Principal, items: list[Campaign]
) -> dict[uuid.UUID, tuple[str, bool]]:
    """Names of the segments these campaigns use - only for people who may change campaigns."""
    if _active_only(principal) or principal.tenant_id is None:
        return {}
    ids = {c.segment_id for c in items if c.segment_id is not None}
    return repository.segment_labels(session, principal.tenant_id, ids)


def _next(item: Campaign, field: str, fields: dict[str, Any], clear: list[str]) -> Any:
    if field in clear:
        return None
    sent = fields.get(field)
    return getattr(item, field) if sent is None else sent


def update_campaign(
    session: Session,
    principal: Principal,
    campaign_id: uuid.UUID,
    *,
    version: int,
    fields: dict[str, Any],
    clear: list[str],
) -> Campaign:
    tenant_id = _require(principal, Permission.MARKETING_WRITE, "You may not change campaigns.")
    item = repository.get(session, tenant_id, campaign_id, active_only=False, lock=True)
    if item is None:
        raise CampaignNotFoundError
    if item.status not in EDITABLE_STATES:
        raise NotEditableError(f"A {item.status} campaign cannot be changed.")
    if item.version != version:
        raise VersionConflictError
    if set(clear) - CLEARABLE or any(fields.get(f) is not None for f in clear):
        raise InvalidCampaignError(
            "Only the description, dates, segment and template can be cleared."
        )

    new_name, new_description, new_channel = _check_values(
        _next(item, "name", fields, clear),
        _next(item, "description", fields, clear),
        _next(item, "channel", fields, clear),
    )
    new_start = _next(item, "start_date", fields, clear)
    new_end = _next(item, "end_date", fields, clear)
    new_segment = _next(item, "segment_id", fields, clear)
    new_template = _next(item, "template_id", fields, clear)
    _check_dates(new_start, new_end)
    if new_channel != item.channel and item.status not in CHANNEL_EDITABLE_STATES:
        raise NotEditableError(
            "The channel can only change while a campaign is draft or scheduled."
        )
    if new_segment != item.segment_id:
        if item.status not in CHANNEL_EDITABLE_STATES:
            raise NotEditableError(
                "The segment can only change while a campaign is draft or scheduled."
            )
        # A segment archived after it was attached may stay; a newly chosen one must be live.
        _check_segment(session, tenant_id, new_segment)
    if new_template != item.template_id:
        if item.status not in CHANNEL_EDITABLE_STATES:
            raise NotEditableError(
                "The template can only change while a campaign is draft or scheduled."
            )
        # A template deactivated after it was attached may stay; a newly chosen one must be active.
        _check_template(session, tenant_id, new_template)
    if new_name.lower() != item.name.lower() and repository.name_taken(
        session, tenant_id, new_name, except_id=item.id
    ):
        raise NameTakenError

    pairs = {
        "name": (item.name, new_name),
        "description": (item.description, new_description),
        "channel": (item.channel, new_channel),
        "start_date": (item.start_date, new_start),
        "end_date": (item.end_date, new_end),
        "segment_id": (item.segment_id, new_segment),
        "template_id": (item.template_id, new_template),
    }
    changed = [field for field, (before, after) in pairs.items() if before != after]
    if not changed:
        raise InvalidCampaignError("Nothing was changed.")
    item.name, item.description, item.channel = new_name, new_description, new_channel
    item.start_date, item.end_date = new_start, new_end
    item.segment_id = new_segment
    item.template_id = new_template
    was_scheduled = item.status == "scheduled"
    if was_scheduled:
        # The approval covered what was approved: any change sends the campaign back to draft.
        back_to_draft(item)
    item.version += 1
    session.flush()
    # The description's text is not copied into the audit trail: only which fields changed.
    record_audit(
        session,
        principal,
        action="campaign.updated",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={
            "fields": changed,
            **({"status": {"old": "scheduled", "new": "draft"}} if was_scheduled else {}),
            **{f: {"old": pairs[f][0], "new": pairs[f][1]} for f in changed if f != "description"},
        },
    )
    return item


def change_status(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, version: int, status: str
) -> Campaign:
    tenant_id = _require(principal, Permission.MARKETING_WRITE, "You may not change campaigns.")
    try:
        target = rules.check_status(status)
    except rules.InvalidCampaignError as exc:
        raise InvalidCampaignError(str(exc)) from None
    item = repository.get(session, tenant_id, campaign_id, active_only=False, lock=True)
    if item is None:
        raise CampaignNotFoundError
    current = item.status
    if not rules.can_move(current, target):
        raise InvalidStatusMoveError(f"A {current} campaign cannot become {target}.")
    archiving = target == "archived" or current == "archived"
    if archiving and not principal.has_permission(Permission.MARKETING_ARCHIVE):
        raise ForbiddenError("Only administrators can archive or restore campaigns.")
    if item.version != version:
        raise VersionConflictError
    if target == "pending_approval":
        raise InvalidStatusMoveError("Use 'send for approval' to ask for approval.")
    if current == "archived" and repository.name_taken(
        session, tenant_id, item.name, except_id=item.id
    ):
        raise NameTakenError

    item.status = target
    item.archived_at = datetime.now(UTC) if target == "archived" else None
    if target == "draft":
        back_to_draft(item)
    item.version += 1
    session.flush()
    if target == "archived":
        action = "campaign.archived"
    elif current == "archived":
        action = "campaign.restored"
    else:
        action = "campaign.status_changed"
    record_audit(
        session,
        principal,
        action=action,
        entity_type=ENTITY,
        entity_id=item.id,
        changes={"status": {"old": current, "new": target}},
    )
    return item


def back_to_draft(item: Campaign) -> None:
    """Forget the submission and the approval; the note of the last rejection stays visible."""
    item.status = "draft"
    item.submitted_by = item.submitted_at = None
    item.approved_by = item.approved_at = None
    item.message_subject = item.message_body = None


def _locked(
    session: Session, principal: Principal, campaign_id: uuid.UUID, permission: Permission, msg: str
) -> tuple[uuid.UUID, Campaign]:
    tenant_id = _require(principal, permission, msg)
    item = repository.get(session, tenant_id, campaign_id, active_only=False, lock=True)
    if item is None:
        raise CampaignNotFoundError
    return tenant_id, item


def submit_campaign(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, version: int
) -> Campaign:
    """Ask a different manager to approve the campaign. Only a draft can be sent for approval."""
    tenant_id, item = _locked(
        session, principal, campaign_id, Permission.MARKETING_WRITE, "You may not change campaigns."
    )
    if item.status != "draft":
        raise InvalidStatusMoveError(f"A {item.status} campaign cannot be sent for approval.")
    if item.version != version:
        raise VersionConflictError
    if item.start_date is None:
        raise InvalidCampaignError("Set a start date before sending the campaign for approval.")
    if item.segment_id is None:
        raise InvalidCampaignError("Choose an audience before sending the campaign for approval.")
    _check_segment(session, tenant_id, item.segment_id)
    if item.template_id is None:
        # The words are frozen here, so without a template there is nothing to approve.
        raise InvalidCampaignError(
            "Choose an e-mail template before sending the campaign for approval."
        )
    words = communications_api.template_text(session, tenant_id, item.template_id)
    if words is None:
        raise TemplateNotAvailableError
    item.message_subject, item.message_body = words
    item.status = "pending_approval"
    item.submitted_by, item.submitted_at = principal.user_id, datetime.now(UTC)
    item.approved_by = item.approved_at = None
    item.decision_note = None
    item.version += 1
    session.flush()
    record_audit(
        session,
        principal,
        action="campaign.submitted",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={
            "status": {"old": "draft", "new": "pending_approval"},
            "message_frozen": True,
        },
    )
    return item


def _check_can_decide(item: Campaign, version: int) -> None:
    if item.status != "pending_approval":
        raise InvalidStatusMoveError(f"A {item.status} campaign is not waiting for approval.")
    if item.version != version:
        raise VersionConflictError


def approve_campaign(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, version: int
) -> Campaign:
    """A different manager approves: the campaign becomes scheduled. Nobody approves their own."""
    _, item = _locked(
        session,
        principal,
        campaign_id,
        Permission.MARKETING_APPROVE,
        "Only sales managers can approve campaigns.",
    )
    _check_can_decide(item, version)
    if item.submitted_by == principal.user_id:
        raise ForbiddenError("You cannot approve a campaign you sent for approval yourself.")
    item.status = "scheduled"
    item.approved_by, item.approved_at = principal.user_id, datetime.now(UTC)
    item.decision_note = None
    item.version += 1
    session.flush()
    record_audit(
        session,
        principal,
        action="campaign.approved",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={"status": {"old": "pending_approval", "new": "scheduled"}},
    )
    return item


def reject_campaign(
    session: Session, principal: Principal, campaign_id: uuid.UUID, *, version: int, note: str
) -> Campaign:
    """Send the campaign back to draft with a reason the author can read."""
    _, item = _locked(
        session,
        principal,
        campaign_id,
        Permission.MARKETING_APPROVE,
        "Only sales managers can reject campaigns.",
    )
    _check_can_decide(item, version)
    try:
        reason = rules.clean_decision_note(note)
    except rules.InvalidCampaignError as exc:
        raise InvalidCampaignError(str(exc)) from None
    back_to_draft(item)
    item.decision_note = reason
    item.version += 1
    session.flush()
    # The reason's text stays out of the audit trail, as the description's does.
    record_audit(
        session,
        principal,
        action="campaign.rejected",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={"status": {"old": "pending_approval", "new": "draft"}},
    )
    return item


# A preview must never look like something that was sent, or carry a working unsubscribe link.
PREVIEW_ADDRESS = "[Your organisation's postal address - added when the e-mail is sent]"
PREVIEW_UNSUBSCRIBE = "https://example.invalid/unsubscribe/preview"


def message_preview(
    session: Session, principal: Principal, campaign_id: uuid.UUID, contact_id: uuid.UUID | None
) -> tuple[str, str, list[str], bool]:
    """(subject, body with footer, placeholders without a value, from the frozen copy).

    The copy sent for approval if there is one, otherwise the template as it is now. Sample
    values, or a contact the person may read. Nothing is stored or sent."""
    tenant_id = _require(
        principal, Permission.MARKETING_WRITE, "You may not preview campaign messages."
    )
    item = repository.get(session, tenant_id, campaign_id, active_only=False)
    if item is None:
        raise CampaignNotFoundError
    frozen = item.message_subject is not None and item.message_body is not None
    if frozen:
        words = (str(item.message_subject), str(item.message_body))
    else:
        found = (
            communications_api.any_template_text(session, principal, item.template_id)
            if item.template_id is not None
            else None
        )
        if found is None:
            raise NoMessageError
        words = found

    # "Sender" is whoever sent it for approval, so every reviewer reads the same text.
    sender = principal
    if item.submitted_by is not None:
        sender = identity_api.staff_principal(session, tenant_id, item.submitted_by) or principal
    values: dict[str, str | None] = {
        "sender.name": sender.display_name,
        "sender.email": sender.email,
        "organisation.name": identity_api.tenant_name(session, tenant_id),
    }
    if contact_id is None:
        values |= communications_api.sample_recipient()
    else:
        person = contacts_api.contact_recipient(session, principal, contact_id)
        if person is None:
            raise NotFoundError("There is no such contact.")
        values |= {
            "recipient.first_name": person.first_name,
            "recipient.full_name": person.full_name,
            "recipient.company": (
                accounts_api.account_name(session, tenant_id, person.account_id)
                if person.account_id is not None
                else None
            ),
        }
    subject, body, missing = communications_api.fill_message(*words, values)
    address = settings_service.postal_address(session, tenant_id) or PREVIEW_ADDRESS
    body = sending_rules.with_footer(body, address, PREVIEW_UNSUBSCRIBE)
    return subject, body, missing, frozen
