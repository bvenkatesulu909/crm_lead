"""Audience segments (Marketing Sprint 2): save a set of conditions over contacts and count who it
reaches.

Who may do what (checked here, not only in the router): ``marketing:write`` (managers,
administrators) creates, changes, previews and archives segments; sales agents have no access to
segments at all. Counts are made as the person asking, so they only include contacts that person may
read, and they are numbers only. A segment never reaches someone without an address and a granted
e-mail consent. The service never commits; the router commits once.
"""

import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ConflictError, DomainError, ForbiddenError, NotFoundError
from app.modules.accounts import api as accounts_api
from app.modules.contacts import api as contacts_api
from app.modules.marketing import rules, segment_repository, segment_rules, send_gate
from app.modules.marketing.models import Segment
from app.modules.marketing.segment_rules import Conditions

ENTITY = "segment"
MAX_PAGE = 100


class SegmentNotFoundError(NotFoundError):
    code = "segment_not_found"

    def __init__(self) -> None:
        # One answer for a missing segment and another organisation's.
        super().__init__("There is no such segment.")


class InvalidSegmentError(DomainError):
    status_code = 422
    code = "invalid_segment"


class SegmentNameTakenError(ConflictError):
    code = "segment_name_taken"

    def __init__(self) -> None:
        super().__init__("A segment with this name already exists.")


class SegmentVersionConflictError(ConflictError):
    code = "version_conflict"

    def __init__(self) -> None:
        super().__init__("The segment was changed by someone else. Reload it and try again.")


class SegmentArchivedError(ConflictError):
    code = "segment_archived"


def _tenant(principal: Principal) -> uuid.UUID:
    if principal.tenant_id is None or principal.user_id is None:
        raise ForbiddenError("Segments belong to people in an organisation.")
    if not principal.has_permission(Permission.MARKETING_WRITE):
        raise ForbiddenError("You may not work with segments.")
    return principal.tenant_id


def _conditions(raw: dict[str, Any] | None) -> Conditions:
    try:
        return segment_rules.parse_conditions(raw)
    except segment_rules.InvalidSegmentError as exc:
        raise InvalidSegmentError(str(exc)) from None


def _name(value: str) -> str:
    try:
        return rules.clean_name(value)
    except rules.InvalidCampaignError as exc:
        raise InvalidSegmentError(str(exc)) from None


def _description(value: str | None) -> str | None:
    try:
        return rules.clean_description(value)
    except rules.InvalidCampaignError as exc:
        raise InvalidSegmentError(str(exc)) from None


def _wanted(principal: Principal, conditions: Conditions) -> dict[str, Any]:
    """The conditions as the contacts module takes them."""
    for value in conditions.account_segments:
        if value not in accounts_api.ACCOUNT_SEGMENTS:
            raise InvalidSegmentError("Unknown customer segment.")
    company = conditions.company
    return {
        "preferred_languages": conditions.preferred_languages,
        "owner_id": conditions.owner_id,
        "primary_only": conditions.primary_only,
        "has_account": conditions.has_account,
        "account_ids": accounts_api.account_ids_matching(principal, **company) if company else None,
    }


def decide(
    session: Session, principal: Principal, people: dict[uuid.UUID, contacts_api.MailState]
) -> dict[uuid.UUID, send_gate.Decision]:
    """Each contact judged by the same rules as the check made just before sending."""
    if principal.tenant_id is None:
        raise ForbiddenError("Segments belong to people in an organisation.")
    return send_gate.check_many(
        session,
        principal.tenant_id,
        contacts={i: (p.email, p.consent) for i, p in people.items()},
        leads={},
    )


def count(session: Session, principal: Principal, conditions: Conditions) -> dict[str, int]:
    """Numbers for these conditions, as the person asking (record-level read rules apply)."""
    people = contacts_api.audience(session, principal, **_wanted(principal, conditions))
    decisions = decide(session, principal, people)
    counted = Counter(d.reason for d in decisions.values())
    return {
        "matching": len(people),
        "reachable": counted[None],
        "no_email": counted["no_email"],
        "consent_unknown": counted["consent_unknown"],
        "consent_withdrawn": counted["consent_withdrawn"],
        "suppressed": counted["suppressed"],
    }


def segment_audience(
    session: Session, principal: Principal, segment_id: uuid.UUID
) -> dict[uuid.UUID, contacts_api.MailState]:
    item = get_segment(session, principal, segment_id)
    return contacts_api.audience(session, principal, **_wanted(principal, conditions_of(item)))


def people(
    session: Session, principal: Principal, segment_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[tuple[uuid.UUID, str, str | None]], int]:
    """One page of who matches a saved segment right now."""
    found = segment_audience(session, principal, segment_id)
    page = {i: found[i] for i in list(found)[offset : offset + limit]}
    decisions = decide(session, principal, page)
    return [(i, p.name, decisions[i].reason) for i, p in page.items()], len(found)


def preview(session: Session, principal: Principal, raw: dict[str, Any] | None) -> dict[str, int]:
    """Count for conditions that are not saved (the form's live preview). Nothing is written."""
    _tenant(principal)
    return count(session, principal, _conditions(raw))


def conditions_of(item: Segment) -> Conditions:
    return _conditions(item.conditions)


def get_segment(session: Session, principal: Principal, segment_id: uuid.UUID) -> Segment:
    tenant_id = _tenant(principal)
    found = segment_repository.get(session, tenant_id, segment_id)
    if found is None:
        raise SegmentNotFoundError
    return found


def list_segments(
    session: Session,
    principal: Principal,
    *,
    include_archived: bool = False,
    archived_only: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Segment], int]:
    tenant_id = _tenant(principal)
    return segment_repository.list_page(
        session,
        tenant_id,
        include_archived=include_archived,
        archived_only=archived_only,
        limit=max(1, min(limit, MAX_PAGE)),
        offset=max(0, offset),
    )


def create_segment(
    session: Session,
    principal: Principal,
    *,
    name: str,
    description: str | None,
    conditions: dict[str, Any] | None,
) -> Segment:
    tenant_id = _tenant(principal)
    created_by = principal.user_id
    if created_by is None:  # _tenant already refused this; it also narrows the type
        raise ForbiddenError("Segments belong to people in an organisation.")
    clean_name = _name(name)
    parsed = _conditions(conditions)
    if segment_repository.name_taken(session, tenant_id, clean_name):
        raise SegmentNameTakenError
    item = Segment(
        tenant_id=tenant_id,
        created_by=created_by,
        name=clean_name,
        description=_description(description),
        conditions=parsed.as_json(),
    )
    session.add(item)
    session.flush()
    record_audit(
        session,
        principal,
        action="segment.created",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={"name": clean_name, "conditions": parsed.as_json()},
    )
    return item


def update_segment(
    session: Session,
    principal: Principal,
    segment_id: uuid.UUID,
    *,
    version: int,
    name: str | None,
    description: str | None,
    clear_description: bool,
    conditions: dict[str, Any] | None,
) -> Segment:
    tenant_id = _tenant(principal)
    item = segment_repository.get(session, tenant_id, segment_id, lock=True)
    if item is None:
        raise SegmentNotFoundError
    if item.archived_at is not None:
        raise SegmentArchivedError("An archived segment cannot be changed.")
    if item.version != version:
        raise SegmentVersionConflictError
    if clear_description and description is not None:
        raise InvalidSegmentError("Either send a description or clear it, not both.")

    new_name = item.name if name is None else _name(name)
    if clear_description:
        new_description = None
    elif description is None:
        new_description = item.description
    else:
        new_description = _description(description)
    new_conditions = _conditions(item.conditions if conditions is None else conditions).as_json()
    if new_name.lower() != item.name.lower() and segment_repository.name_taken(
        session, tenant_id, new_name, except_id=item.id
    ):
        raise SegmentNameTakenError

    pairs = {
        "name": (item.name, new_name),
        "description": (item.description, new_description),
        "conditions": (item.conditions, new_conditions),
    }
    changed = [field for field, (before, after) in pairs.items() if before != after]
    if not changed:
        raise InvalidSegmentError("Nothing was changed.")
    item.name, item.description, item.conditions = new_name, new_description, new_conditions
    item.version += 1
    session.flush()
    # The description's text is not copied into the audit trail: only which fields changed.
    record_audit(
        session,
        principal,
        action="segment.updated",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={
            "fields": changed,
            **{f: {"old": pairs[f][0], "new": pairs[f][1]} for f in changed if f != "description"},
        },
    )
    return item


def archive_segment(
    session: Session, principal: Principal, segment_id: uuid.UUID, *, version: int
) -> Segment:
    tenant_id = _tenant(principal)
    item = segment_repository.get(session, tenant_id, segment_id, lock=True)
    if item is None:
        raise SegmentNotFoundError
    if item.archived_at is not None:
        raise SegmentArchivedError("This segment is already archived.")
    if item.version != version:
        raise SegmentVersionConflictError
    item.archived_at = datetime.now(UTC)
    item.version += 1
    session.flush()
    record_audit(
        session,
        principal,
        action="segment.archived",
        entity_type=ENTITY,
        entity_id=item.id,
        changes={"name": item.name},
    )
    return item
