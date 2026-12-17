"""The organisation's marketing settings (Sprint 4): the postal address in every footer.

Read by people who run campaigns; changed only by tenant administrators, with a version check so
two administrators cannot overwrite each other. The audit entry names what changed.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.core.audit import record_audit
from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.errors import ConflictError, DomainError, ForbiddenError
from app.modules.marketing import rules
from app.modules.marketing.models import MarketingSettings

ENTITY = "marketing_settings"


class InvalidSettingsError(DomainError):
    status_code = 422
    code = "invalid_marketing_settings"


class SettingsVersionConflictError(ConflictError):
    code = "version_conflict"

    def __init__(self) -> None:
        super().__init__("The settings were changed by someone else. Reload them.")


def _row(session: Session, tenant_id: uuid.UUID, *, lock: bool = False) -> MarketingSettings | None:
    query = select(MarketingSettings).where(MarketingSettings.tenant_id == tenant_id)
    if lock:
        query = query.with_for_update()
    return session.scalars(query).one_or_none()


def postal_address(session: Session, tenant_id: uuid.UUID) -> str | None:
    """The address for footers, or None when no administrator has set one yet."""
    row = _row(session, tenant_id)
    return row.postal_address if row else None


def get_settings(session: Session, principal: Principal) -> tuple[str | None, int]:
    """(postal address or None, version; 0 while nothing is saved)."""
    if principal.tenant_id is None or not principal.has_permission(Permission.MARKETING_WRITE):
        raise ForbiddenError("You may not see the marketing settings.")
    row = _row(session, principal.tenant_id)
    return (row.postal_address, row.version) if row else (None, 0)


def update_settings(
    session: Session, principal: Principal, *, postal_address: str, version: int
) -> tuple[str | None, int]:
    if (
        principal.tenant_id is None
        or principal.user_id is None
        or not principal.has_permission(Permission.MARKETING_SETTINGS_MANAGE)
    ):
        raise ForbiddenError("Only administrators can change the marketing settings.")
    try:
        text = rules.clean_postal_address(postal_address)
    except rules.InvalidCampaignError as exc:
        raise InvalidSettingsError(str(exc)) from exc
    tenant_id = principal.tenant_id
    row = _row(session, tenant_id, lock=True)
    current = row.version if row else 0
    if version != current:
        raise SettingsVersionConflictError
    if row is None:
        row = MarketingSettings(tenant_id=tenant_id, postal_address=text)
        session.add(row)
    elif row.postal_address == text:
        raise InvalidSettingsError("That is already the saved address.")
    row.postal_address = text
    row.updated_by_user_id = principal.user_id
    try:
        session.flush()
    except StaleDataError as exc:
        raise SettingsVersionConflictError from exc
    session.refresh(row)
    # The address is a business address, not personal data, but the audit trail still records
    # only that it changed, so the log never becomes a second copy of it.
    record_audit(
        session,
        principal,
        action="marketing.settings_changed",
        entity_type=ENTITY,
        entity_id=tenant_id,
        changes={"postal_address": {"changed": True}},
    )
    return row.postal_address, row.version
