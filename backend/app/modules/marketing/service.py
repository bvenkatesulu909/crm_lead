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
from app.modules.marketing import repository, rules
from app.modules.marketing.models import Campaign

ENTITY = "campaign"
EDITABLE_STATES = frozenset({"draft", "scheduled", "active", "paused"})
CHANNEL_EDITABLE_STATES = frozenset({"draft", "scheduled"})
CLEARABLE = frozenset({"description", "start_date", "end_date", "segment_id"})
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
        },
    )
    return item


def _check_segment(session: Session, tenant_id: uuid.UUID, segment_id: uuid.UUID | None) -> None:
    if segment_id is not None and not repository.live_segment_exists(
        session, tenant_id, segment_id
    ):
        raise SegmentNotAvailableError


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
        raise InvalidCampaignError("Only the description, dates and segment can be cleared.")

    new_name, new_description, new_channel = _check_values(
        _next(item, "name", fields, clear),
        _next(item, "description", fields, clear),
        _next(item, "channel", fields, clear),
    )
    new_start = _next(item, "start_date", fields, clear)
    new_end = _next(item, "end_date", fields, clear)
    new_segment = _next(item, "segment_id", fields, clear)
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
    if item.status == "scheduled" and new_start is None:
        raise InvalidCampaignError("A scheduled campaign needs a start date.")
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
    }
    changed = [field for field, (before, after) in pairs.items() if before != after]
    if not changed:
        raise InvalidCampaignError("Nothing was changed.")
    item.name, item.description, item.channel = new_name, new_description, new_channel
    item.start_date, item.end_date = new_start, new_end
    item.segment_id = new_segment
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
    if target == "scheduled" and item.start_date is None:
        raise InvalidCampaignError("Set a start date before scheduling the campaign.")
    if current == "archived" and repository.name_taken(
        session, tenant_id, item.name, except_id=item.id
    ):
        raise NameTakenError

    item.status = target
    item.archived_at = datetime.now(UTC) if target == "archived" else None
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
