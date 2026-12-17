"""/api/v1/marketing - campaigns (Marketing Sprint 1).

Thin layer: permission, then the service; write endpoints commit once. The service decides what
each role may do (archiving needs ``marketing:archive``) and which campaigns an agent may see.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.auth.principal import Principal
from app.core.auth.rbac import Permission
from app.core.db import get_db_session
from app.core.errors import problem_responses
from app.modules.identity.api import require_any_permission
from app.modules.marketing import (
    consent_check,
    report_service,
    rules,
    sending_service,
    service,
    settings_service,
)
from app.modules.marketing.models import Campaign
from app.modules.marketing.schemas import (
    CampaignCreate,
    CampaignDecision,
    CampaignMessagePreview,
    CampaignPage,
    CampaignRead,
    CampaignReport,
    CampaignReportMembers,
    CampaignReportPage,
    CampaignReportRow,
    CampaignStatusChange,
    CampaignSummary,
    CampaignUpdate,
    ChannelRead,
    ConsentCheck,
    ConsentCheckPerson,
    MarketingSettingsRead,
    MarketingSettingsUpdate,
)

router = APIRouter(prefix="/marketing", tags=["marketing"])
Db = Annotated[Session, Depends(get_db_session)]
Reader = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_READ))]
Writer = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_WRITE))]
Approver = Annotated[Principal, Depends(require_any_permission(Permission.MARKETING_APPROVE))]
SettingsAdmin = Annotated[
    Principal, Depends(require_any_permission(Permission.MARKETING_SETTINGS_MANAGE))
]


def _read(
    item: Campaign,
    labels: dict[uuid.UUID, tuple[str, bool]],
    template_labels: dict[uuid.UUID, tuple[str, bool]],
    principal: Principal,
) -> CampaignRead:
    """The campaign with its segment's name - only for people who may change campaigns."""
    read = CampaignRead.model_validate(item)
    if not principal.has_permission(Permission.MARKETING_WRITE):
        # Who asked for approval and who approved is for the people who run campaigns.
        read = read.model_copy(
            update={
                "submitted_by": None,
                "submitted_at": None,
                "approved_by": None,
                "approved_at": None,
                "decision_note": None,
            }
        )
    label = labels.get(item.segment_id) if item.segment_id is not None else None
    if label is None:
        # Sales agents (and a segment that cannot be found) get no audience information at all.
        read = read.model_copy(
            update={"segment_id": None, "segment_name": None, "segment_archived": False}
        )
    else:
        read = read.model_copy(
            update={
                "segment_id": item.segment_id,
                "segment_name": label[0],
                "segment_archived": label[1],
            }
        )
    template = template_labels.get(item.template_id) if item.template_id is not None else None
    if template is None:
        # The same for the message text: nothing for sales agents or a template not found.
        return read.model_copy(
            update={"template_id": None, "template_name": None, "template_inactive": False}
        )
    return read.model_copy(
        update={
            "template_id": item.template_id,
            "template_name": template[0],
            "template_inactive": not template[1],
        }
    )


def _one(session: Session, principal: Principal, item: Campaign) -> CampaignRead:
    return _read(
        item,
        service.segment_labels(session, principal, [item]),
        service.template_labels(session, principal, [item]),
        principal,
    )


@router.get("/summary", summary="Campaign counts for the Marketing dashboard")
def get_summary(principal: Reader, session: Db) -> CampaignSummary:
    by_status = service.summary(session, principal)
    return CampaignSummary(
        total=sum(by_status.values()),
        by_status=by_status,
        channels=[
            ChannelRead(code=c, available=c in rules.IMPLEMENTED_CHANNELS)
            for c in rules.KNOWN_CHANNELS
        ],
    )


@router.get("/campaigns", summary="List campaigns", responses=problem_responses(422))
def list_campaigns(
    principal: Reader,
    session: Db,
    status_filter: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    channel: Annotated[str | None, Query(max_length=30)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    include_archived: bool = False,
    segment_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CampaignPage:
    items, total = service.list_campaigns(
        session,
        principal,
        status=status_filter,
        channel=channel,
        text=q,
        include_archived=include_archived,
        segment_id=segment_id,
        limit=limit,
        offset=offset,
    )
    labels = service.segment_labels(session, principal, items)
    templates = service.template_labels(session, principal, items)
    return CampaignPage(
        items=[_read(i, labels, templates, principal) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/campaigns",
    status_code=status.HTTP_201_CREATED,
    summary="Create a campaign (always as a draft)",
    responses=problem_responses(403, 409, 422),
)
def create_campaign(body: CampaignCreate, principal: Writer, session: Db) -> CampaignRead:
    item = service.create_campaign(
        session,
        principal,
        name=body.name,
        description=body.description,
        channel=body.channel,
        start_date=body.start_date,
        end_date=body.end_date,
        segment_id=body.segment_id,
        template_id=body.template_id,
    )
    session.commit()
    return _one(session, principal, item)


@router.get("/campaigns/{campaign_id}", summary="One campaign", responses=problem_responses(404))
def get_campaign(campaign_id: uuid.UUID, principal: Reader, session: Db) -> CampaignRead:
    return _one(session, principal, service.get_campaign(session, principal, campaign_id))


@router.patch(
    "/campaigns/{campaign_id}",
    summary="Change a campaign's details",
    responses=problem_responses(403, 404, 409, 422),
)
def update_campaign(
    campaign_id: uuid.UUID, body: CampaignUpdate, principal: Writer, session: Db
) -> CampaignRead:
    item = service.update_campaign(
        session,
        principal,
        campaign_id,
        version=body.version,
        fields=body.model_dump(exclude={"version", "clear"}, exclude_unset=True),
        clear=body.clear,
    )
    session.commit()
    return _one(session, principal, item)


@router.post(
    "/campaigns/{campaign_id}/status",
    summary="Move a campaign to another status (schedule, start, pause, finish, archive, restore)",
    responses=problem_responses(403, 404, 409, 422),
)
def change_status(
    campaign_id: uuid.UUID,
    body: CampaignStatusChange,
    principal: Writer,
    session: Db,
    request: Request,
) -> CampaignRead:
    item, _started = sending_service.change_status(
        session,
        principal,
        campaign_id,
        version=body.version,
        status=body.status,
        settings=request.app.state.settings,
    )
    session.commit()
    return _one(session, principal, item)


@router.post(
    "/campaigns/{campaign_id}/submit",
    summary="Send a draft campaign for approval by a different manager",
    responses=problem_responses(403, 404, 409, 422),
)
def submit_campaign(
    campaign_id: uuid.UUID, body: CampaignDecision, principal: Writer, session: Db
) -> CampaignRead:
    item = service.submit_campaign(session, principal, campaign_id, version=body.version)
    session.commit()
    return _one(session, principal, item)


@router.post(
    "/campaigns/{campaign_id}/approve",
    summary="Approve a campaign someone else sent for approval (it becomes scheduled)",
    responses=problem_responses(403, 404, 409, 422),
)
def approve_campaign(
    campaign_id: uuid.UUID, body: CampaignDecision, principal: Approver, session: Db
) -> CampaignRead:
    item = service.approve_campaign(session, principal, campaign_id, version=body.version)
    session.commit()
    return _one(session, principal, item)


@router.post(
    "/campaigns/{campaign_id}/reject",
    summary="Send a campaign back to draft with a reason",
    responses=problem_responses(403, 404, 409, 422),
)
def reject_campaign(
    campaign_id: uuid.UUID, body: CampaignDecision, principal: Approver, session: Db
) -> CampaignRead:
    item = service.reject_campaign(
        session, principal, campaign_id, version=body.version, note=body.note or ""
    )
    session.commit()
    return _one(session, principal, item)


@router.get(
    "/campaigns/{campaign_id}/report",
    summary="One campaign's figures (numbers only)",
    responses=problem_responses(403, 404),
)
def campaign_report(
    campaign_id: uuid.UUID, principal: Writer, session: Db, request: Request
) -> CampaignReport:
    item, figures = report_service.campaign_report(session, principal, campaign_id)
    problem = sending_service.sending_problem(request.app.state.settings)
    return CampaignReport(
        campaign_id=item.id,
        name=item.name,
        status=item.status,
        start_date=item.start_date,
        end_date=item.end_date,
        submitted_by=item.submitted_by,
        submitted_at=item.submitted_at,
        approved_by=item.approved_by,
        approved_at=item.approved_at,
        members=CampaignReportMembers(
            total=figures.members,
            by_status=figures.member_status,
            added_via=figures.member_added_via,
            skip_reasons=figures.skip_reasons,
        ),
        messages=figures.message_status,
        outcomes=figures.outcomes,
        rates=figures.rates,
        sending_available=problem is None,
        sending_note=problem,
    )


@router.get("/report", summary="Figures per campaign, newest first (archived ones left out)")
def report_overview(
    principal: Writer,
    session: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CampaignReportPage:
    rows, total = report_service.overview(session, principal, limit=limit, offset=offset)
    return CampaignReportPage(
        items=[
            CampaignReportRow(
                campaign_id=item.id,
                name=item.name,
                status=item.status,
                members=figures.members,
                sent=figures.outcomes["sent"],
                delivered=figures.outcomes["delivered"],
                bounced=figures.outcomes["bounced"],
                unsubscribed=figures.outcomes["unsubscribed"],
            )
            for item, figures in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/campaigns/{campaign_id}/consent-check",
    summary="Who the campaign would reach today, and why others are left out (nothing is sent)",
    responses=problem_responses(403, 404, 422),
)
def check_consent(
    campaign_id: uuid.UUID,
    principal: Writer,
    session: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConsentCheck:
    result = consent_check.run(session, principal, campaign_id, limit=limit, offset=offset)
    return ConsentCheck(
        total=result.total,
        reachable=result.reachable,
        reasons=result.reasons,
        items=[
            ConsentCheckPerson(
                contact_id=p.contact_id,
                lead_id=p.lead_id,
                name=p.name,
                reachable=p.reason is None,
                reason=p.reason,
            )
            for p in result.people
        ],
        limit=limit,
        offset=offset,
    )


@router.get(
    "/campaigns/{campaign_id}/message-preview",
    summary="The campaign's e-mail with sample values or for one contact (nothing is sent)",
    responses=problem_responses(403, 404, 422),
)
def message_preview(
    campaign_id: uuid.UUID,
    principal: Writer,
    session: Db,
    contact_id: uuid.UUID | None = None,
) -> CampaignMessagePreview:
    subject, body, missing, frozen = service.message_preview(
        session, principal, campaign_id, contact_id
    )
    return CampaignMessagePreview(subject=subject, body=body, missing=missing, frozen=frozen)


@router.get(
    "/settings",
    summary="The organisation's marketing settings (postal address)",
    responses=problem_responses(401, 403),
)
def marketing_settings(principal: Writer, session: Db) -> MarketingSettingsRead:
    address, version = settings_service.get_settings(session, principal)
    return MarketingSettingsRead(postal_address=address, version=version)


@router.put(
    "/settings",
    summary="Save the postal address printed in every marketing e-mail (administrators)",
    responses=problem_responses(401, 403, 409, 422),
)
def update_marketing_settings(
    data: MarketingSettingsUpdate, principal: SettingsAdmin, session: Db
) -> MarketingSettingsRead:
    address, version = settings_service.update_settings(
        session, principal, postal_address=data.postal_address, version=data.version
    )
    session.commit()
    return MarketingSettingsRead(postal_address=address, version=version)
