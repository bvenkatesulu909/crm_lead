"""/api/v1/marketing/suppressions - the suppression list for administrators (ADR 0043, MK1b).

Only administrators (``marketing:archive``) may look at the list or lift an entry. The list shows
the first characters of each address's hash, never an address: to find out whether one address is
suppressed, an administrator types it and the server hashes it.
"""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.db import get_db_session
from app.core.errors import problem_responses
from app.modules.communications import consent_service
from app.modules.communications.models import EmailSuppression
from app.modules.identity.api import require_any_permission

router = APIRouter(prefix="/marketing/suppressions", tags=["marketing"])
Db = Annotated[Session, Depends(get_db_session)]
Admin = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_ARCHIVE))]


class SuppressionRead(BaseModel):
    id: uuid.UUID
    reason: str
    source: str
    hash_prefix: str
    created_at: datetime
    lifted_at: datetime | None
    lift_note: str | None


class SuppressionPage(BaseModel):
    items: list[SuppressionRead]
    total: int


class AddressCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(min_length=3, max_length=320)


class AddressCheckResult(BaseModel):
    suppressed: bool
    entry: SuppressionRead | None = None


class LiftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=200)


def _read(item: EmailSuppression) -> SuppressionRead:
    return SuppressionRead(
        id=item.id,
        reason=item.reason,
        source=item.source,
        hash_prefix=item.address_hash[:8],
        created_at=item.created_at,
        lifted_at=item.lifted_at,
        lift_note=item.lift_note,
    )


@router.get("", summary="List suppressed addresses", responses=problem_responses(400, 403, 422))
def list_entries(
    principal: Admin,
    session: Db,
    state: Annotated[str, Query(max_length=10)] = "active",
    reason: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SuppressionPage:
    rows, total = consent_service.list_suppressions(
        session, principal, state=state, reason=reason, limit=limit, offset=offset
    )
    return SuppressionPage(items=[_read(r) for r in rows], total=total)


@router.post(
    "/check",
    summary="Is this address suppressed?",
    description="The address is hashed on the server; it is not stored or returned.",
    responses=problem_responses(400, 403, 422),
)
def check_address(body: AddressCheck, principal: Admin, session: Db) -> AddressCheckResult:
    entry = consent_service.find_active_suppression(session, principal, body.address)
    return AddressCheckResult(suppressed=entry is not None, entry=_read(entry) if entry else None)


@router.post(
    "/{suppression_id}/lift",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Lift one suppression (the person's own consent is not changed)",
    responses=problem_responses(400, 403, 404, 422),
)
def lift(suppression_id: uuid.UUID, body: LiftRequest, principal: Admin, session: Db) -> Response:
    consent_service.lift_suppression(session, principal, suppression_id, body.note)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
