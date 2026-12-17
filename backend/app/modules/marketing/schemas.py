"""Request and response bodies of /api/v1/marketing. Input bodies accept only the documented
fields: the organisation, the creator and the archive time are never taken from the client; the
``version`` a screen saw is sent back only for the conflict check."""

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    channel: str = Field(default="email", max_length=60)
    start_date: date | None = None
    end_date: date | None = None
    segment_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None


class CampaignUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    channel: str | None = Field(default=None, max_length=60)
    start_date: date | None = None
    end_date: date | None = None
    segment_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    # The description, the dates, the segment and the template may be emptied on purpose.
    clear: list[str] = Field(default_factory=list, max_length=5)


class CampaignStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    status: str = Field(min_length=1, max_length=20)


class CampaignDecision(BaseModel):
    """Approve or reject: only the version the screen saw; a rejection also needs its reason."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    note: str | None = Field(default=None, max_length=1000)


class CampaignRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    channel: str
    status: str
    start_date: date | None
    end_date: date | None
    created_by: uuid.UUID
    archived_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    # Approval: who asked, who approved and the last rejection's reason.
    submitted_by: uuid.UUID | None = None
    submitted_at: datetime | None = None
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    decision_note: str | None = None
    # The audience. Only people who may change campaigns get these three; for everyone else
    # (sales agents) they are always empty, so an agent never learns a segment's name.
    segment_id: uuid.UUID | None = None
    segment_name: str | None = None
    segment_archived: bool = False
    # The message text, shown to the same people and hidden from sales agents in the same way.
    template_id: uuid.UUID | None = None
    template_name: str | None = None
    template_inactive: bool = False


class CampaignPage(BaseModel):
    items: list[CampaignRead]
    total: int
    limit: int
    offset: int


class ChannelRead(BaseModel):
    code: str
    available: bool


class CampaignSummary(BaseModel):
    """Counts for the Marketing dashboard. Agents only ever count active campaigns."""

    total: int
    by_status: dict[str, int]
    channels: list[ChannelRead]


class SegmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    # Checked by the rules: only the documented condition keys are accepted.
    conditions: dict[str, Any] = Field(default_factory=dict)


class SegmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    clear_description: bool = False
    conditions: dict[str, Any] | None = None


class SegmentArchive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class SegmentPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conditions: dict[str, Any] = Field(default_factory=dict)


class AudienceCounts(BaseModel):
    """Numbers only, counted over the contacts the person may read."""

    matching: int
    reachable: int
    no_email: int
    consent_unknown: int
    consent_withdrawn: int
    # The address is on the blocked list (unsubscribed or similar).
    suppressed: int


class SegmentRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    conditions: dict[str, Any]
    summary: list[str]
    created_by: uuid.UUID
    archived_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    audience: AudienceCounts | None = None


class SegmentPage(BaseModel):
    items: list[SegmentRead]
    total: int
    limit: int
    offset: int


class CampaignReportMembers(BaseModel):
    total: int
    by_status: dict[str, int]
    added_via: dict[str, int]
    skip_reasons: dict[str, int]


class CampaignReport(BaseModel):
    """Numbers only. A rate is null while nothing has been sent."""

    campaign_id: uuid.UUID
    name: str
    status: str
    start_date: date | None
    end_date: date | None
    submitted_by: uuid.UUID | None
    submitted_at: datetime | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    members: CampaignReportMembers
    messages: dict[str, int]
    outcomes: dict[str, int]
    rates: dict[str, float | None]
    # Whether this server would e-mail the campaign (the local-test switch), and if not, why.
    sending_available: bool
    sending_note: str | None


class CampaignReportRow(BaseModel):
    campaign_id: uuid.UUID
    name: str
    status: str
    members: int
    sent: int
    delivered: int
    bounced: int
    unsubscribed: int


class CampaignReportPage(BaseModel):
    items: list[CampaignReportRow]
    total: int
    limit: int
    offset: int


class MarketingSettingsRead(BaseModel):
    # None while no administrator has saved an address; version 0 then.
    postal_address: str | None
    version: int


class MarketingSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    postal_address: str = Field(min_length=1, max_length=2000)
    version: int = Field(ge=0)


class CampaignMessagePreview(BaseModel):
    subject: str
    body: str
    missing: list[str]
    # True: these are the words sent for approval. False: the template as it is now.
    frozen: bool


class SegmentPerson(BaseModel):
    """No e-mail address on purpose."""

    contact_id: uuid.UUID
    name: str
    reachable: bool
    reason: str | None


class SegmentPeoplePage(BaseModel):
    items: list[SegmentPerson]
    total: int
    limit: int
    offset: int


class ConsentCheckPerson(BaseModel):
    """No e-mail address on purpose."""

    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    name: str | None
    reachable: bool
    reason: str | None


class ConsentCheck(BaseModel):
    """Who the campaign would reach today. ``reasons`` counts the people left out."""

    total: int
    reachable: int
    reasons: dict[str, int]
    items: list[ConsentCheckPerson]
    limit: int
    offset: int


class MemberAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    lead_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)


class MemberAddResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    added: int
    restored: int
    already_members: int


class MemberRead(BaseModel):
    """No e-mail address on purpose: the contact or lead record holds it."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campaign_id: uuid.UUID
    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    name: str | None = None
    status: str
    added_via: str
    skip_reason: str | None
    created_at: datetime


class MemberPage(BaseModel):
    items: list[MemberRead]
    total: int
    limit: int
    offset: int
